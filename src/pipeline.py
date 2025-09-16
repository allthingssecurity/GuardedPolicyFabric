from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List

from llm_client import ExtractionResult, MockLLM, OpenAILLM
from alf_runtime import load_and_run, parse_module
from document_utils import load_document, sanitize_document


@dataclass
class GeneratedModule:
    path: Path
    content: str


MODULE_TEMPLATE = """module {module_name}

enum Action {{ {actions} }}
{input_section}
{output_section}
{rule_section}
{scenario_section}
"""

RULE_TEMPLATE = """rule {name} priority {priority}:
  when {condition} -> emit action = {action} log "{message}"
end
"""

SCENARIO_TEMPLATE = """scenario {name}:
  given {given}
  expect {expect}
end
"""


def generate_module(result: ExtractionResult, output_path: Path) -> GeneratedModule:
    input_lines = [f"input {name}: {result.inputs[name]}" for name in sorted(result.inputs)]
    output_lines: List[str] = []
    for name in sorted(result.outputs):
        if name == "action":
            output_lines.append("output action: Action")
        else:
            output_lines.append(f"output {name}: {result.outputs[name]}")

    rule_strings: List[str] = []
    for rule in result.rules:
        priority = infer_priority(rule.action)
        rule_strings.append(
            RULE_TEMPLATE.format(
                name=rule.name,
                priority=priority,
                condition=rule.condition,
                action=rule.action,
                message=rule.message.replace('"', "'"),
            )
        )
    supported_outputs = set(result.outputs.keys())
    scenario_strings = []
    for scenario in result.scenarios:
        given = ", ".join(f"{k}={format_literal(v)}" for k, v in scenario.given.items())
        filtered_expect = {
            k: v for k, v in scenario.expect.items() if k in supported_outputs
        }
        expect = ", ".join(f"{k}={format_literal(v)}" for k, v in filtered_expect.items())
        scenario_strings.append(
            SCENARIO_TEMPLATE.format(name=scenario.name, given=given, expect=expect)
        )

    content = MODULE_TEMPLATE.format(
        module_name=sanitize_module_name(result.module_name),
        actions=", ".join(sorted(result.actions)),
        input_section="\n".join(input_lines),
        output_section="\n".join(output_lines),
        rule_section="\n".join(rule_strings),
        scenario_section="\n".join(scenario_strings),
    )
    output_path.write_text(content)
    return GeneratedModule(path=output_path, content=content)


def sanitize_module_name(name: str) -> str:
    cleaned = "".join(ch if ch.isalnum() or ch == "_" else "_" for ch in name.strip())
    return cleaned or "policy_generated"


def infer_priority(action: str) -> str:
    mapping = {
        "ESCALATE": "high",
        "HOLD": "high",
        "STOP": "critical",
        "MONITOR": "low",
    }
    return mapping.get(action.upper(), "medium")


def format_literal(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    lower = value.lower()
    if lower in {"true", "false"}:
        return lower
    try:
        float(value)
        return value
    except ValueError:
        return f'"{value}"'


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate ALF DSL from policy document")
    parser.add_argument("document", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--module", type=str, default=None)
    args = parser.parse_args()

    document_text = sanitize_document(load_document(args.document))
    extractor = select_extractor()
    try:
        result = extractor.extract(document_text, module_name=args.module)
    except Exception as exc:
        print(f"[WARN] Primary extractor failed ({exc}); retrying with MockLLM.")
        extractor = MockLLM()
        result = extractor.extract(document_text, module_name=args.module)
    generated = generate_module(result, args.output)

    print(f"Generated module at {generated.path}")
    module = parse_module(generated.content)
    print("Running scenarios to validate extracted rules:\n")
    load_and_run(generated.path)


def select_extractor():
    try:
        return OpenAILLM()
    except Exception as exc:
        print(f"[INFO] Falling back to MockLLM extractor: {exc}")
        return MockLLM()


if __name__ == "__main__":
    main()
