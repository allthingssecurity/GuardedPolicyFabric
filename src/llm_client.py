from __future__ import annotations

import re
from dataclasses import dataclass, field
import json
import os
from typing import Dict, List, Optional, Set

import requests


@dataclass
class ExtractedRule:
    name: str
    condition: str
    action: str
    message: str


@dataclass
class ExtractedScenario:
    name: str
    given: Dict[str, str]
    expect: Dict[str, str]


@dataclass
class ExtractionResult:
    module_name: str
    inputs: Dict[str, str]
    outputs: Dict[str, str]
    actions: Set[str]
    rules: List[ExtractedRule]
    scenarios: List[ExtractedScenario]


class MockLLM:
    """Simulated LLM that extracts rule logic from policy documents.

    The implementation uses lightweight pattern matching to keep the repo self-contained
    while modelling the contract an actual LLM integration would expose.
    """

    RULE_PATTERN = re.compile(
        r"Rule:\s*If\s+(.*?)\s+then\s+action\s+(\w+)\s*;\s*message\s*(.+)",
        re.IGNORECASE,
    )
    SCENARIO_PATTERN = re.compile(r"Scenario:\s*(\w+)", re.IGNORECASE)

    def extract(self, document: str, module_name: Optional[str] = None) -> ExtractionResult:
        module = module_name or self._module_name_from_doc(document)
        rules = self._extract_rules(document)
        scenarios = self._extract_scenarios(document)
        actions = {rule.action for rule in rules}
        for scenario in scenarios:
            actions.update(
                value
                for key, value in scenario.expect.items()
                if key == "action"
            )
        inputs = self._infer_inputs(rules, scenarios)
        outputs = {"action": "Action"}
        if any("maintenance_ticket" in rule.message.lower() for rule in rules):
            outputs["maintenance_ticket"] = "String"
        if any("notify" in rule.message.lower() or "log" in rule.message.lower() for rule in rules):
            outputs.setdefault("alert_channel", "String")
        return ExtractionResult(
            module_name=module,
            inputs=inputs,
            outputs=outputs,
            actions=actions,
            rules=rules,
            scenarios=scenarios,
        )

    # ------------------------------------------------------------------
    def _module_name_from_doc(self, document: str) -> str:
        title_match = re.search(r"Document:\s*(.+)", document)
        if title_match:
            raw = title_match.group(1).strip().lower()
            return re.sub(r"[^a-z0-9]+", "_", raw)
        return "policy.generated"

    def _extract_rules(self, document: str) -> List[ExtractedRule]:
        rules: List[ExtractedRule] = []
        for idx, match in enumerate(self.RULE_PATTERN.finditer(document), start=1):
            condition_text, action, message = match.groups()
            condition = self._condition_to_expression(condition_text)
            name = f"rule_{idx}_{action.lower()}"
            rules.append(
                ExtractedRule(
                    name=name,
                    condition=condition,
                    action=action.upper(),
                    message=message.strip(),
                )
            )
        return rules

    def _extract_scenarios(self, document: str) -> List[ExtractedScenario]:
        scenarios: List[ExtractedScenario] = []
        lines = document.splitlines()
        idx = 0
        while idx < len(lines):
            line = lines[idx]
            scen_match = self.SCENARIO_PATTERN.match(line.strip())
            if not scen_match:
                idx += 1
                continue
            name = scen_match.group(1)
            given: Dict[str, str] = {}
            expect: Dict[str, str] = {}
            idx += 1
            while idx < len(lines):
                clause = lines[idx].strip()
                idx += 1
                if not clause:
                    break
                lower = clause.lower()
                if lower.startswith("given"):
                    assignments = clause[len("given") :].strip()
                    given.update(self._parse_assignments(assignments))
                elif lower.startswith("expect"):
                    assignments = clause[len("expect") :].strip()
                    expect.update(self._parse_assignments(assignments))
                else:
                    break
            scenarios.append(ExtractedScenario(name=name, given=given, expect=expect))
        return scenarios

    def _parse_assignments(self, text: str) -> Dict[str, str]:
        result: Dict[str, str] = {}
        for chunk in text.split(","):
            chunk = chunk.strip()
            if not chunk or "=" not in chunk:
                continue
            key, value = [p.strip() for p in chunk.split("=", 1)]
            result[key] = value
        return result

    def _condition_to_expression(self, text: str) -> str:
        tokens = [t.strip() for t in re.split(r"\band\b", text, flags=re.IGNORECASE)]
        expr_parts = [self._transform_single_condition(token) for token in tokens if token]
        return " and ".join(expr_parts)

    def _transform_single_condition(self, token: str) -> str:
        token = token.strip()
        bool_true = re.match(r"(\w+)\s+is\s+true", token, flags=re.IGNORECASE)
        if bool_true:
            return f"{bool_true.group(1).strip()} == true"
        bool_false = re.match(r"(\w+)\s+is\s+false", token, flags=re.IGNORECASE)
        if bool_false:
            return f"{bool_false.group(1).strip()} == false"
        patterns = [
            (r"(\w+)\s+>=\s*([0-9.]+)", "{left} >= {right}"),
            (r"(\w+)\s+>\s*([0-9.]+)", "{left} > {right}"),
            (r"(\w+)\s+<=\s*([0-9.]+)", "{left} <= {right}"),
            (r"(\w+)\s+<\s*([0-9.]+)", "{left} < {right}"),
            (r"(\w+)\s+is\s+(\w+)", "{left} == \"{right}\""),
        ]
        for pattern, template in patterns:
            match = re.match(pattern, token, flags=re.IGNORECASE)
            if match:
                groups = match.groups()
                left = groups[0]
                right = groups[1] if len(groups) > 1 else ""
                return template.format(left=left.strip(), right=right.strip())
        return token

    def _infer_inputs(
        self, rules: List[ExtractedRule], scenarios: List[ExtractedScenario]
    ) -> Dict[str, str]:
        types: Dict[str, str] = {}
        for rule in rules:
            for variable, inferred_type in self._infer_from_condition(rule.condition):
                types.setdefault(variable, inferred_type)
        for scenario in scenarios:
            for key, value in scenario.given.items():
                inferred = self._type_from_literal(value)
                types.setdefault(key, inferred)
        return types

    def _infer_from_condition(self, expression: str) -> List[tuple[str, str]]:
        results: List[tuple[str, str]] = []
        for fragment in re.split(r"\band\b", expression):
            fragment = fragment.strip()
            match = re.match(r"(\w+)\s*(==|>=|<=|>|<)\s*(.+)", fragment)
            if not match:
                continue
            name, _op, literal = match.groups()
            literal = literal.strip().strip('"')
            results.append((name, self._type_from_literal(literal)))
        return results

    def _type_from_literal(self, literal: str) -> str:
        if isinstance(literal, bool):
            return "Boolean"
        if isinstance(literal, (int, float)):
            return "Real"
        lower = literal.lower()
        if lower in {"true", "false"}:
            return "Boolean"
        try:
            float(literal)
            return "Real"
        except ValueError:
            return "String"


class OpenAILLM:
    """Real LLM client that calls the OpenAI Chat Completions endpoint.

    The model returns structured JSON describing rules and scenarios. The
    response format mirrors the ExtractionResult dataclass so downstream
    code can remain unchanged. Errors fall back to descriptive exceptions so
    the caller can decide whether to retry or switch to the mock extractor.
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: str = "gpt-4o-mini",
        endpoint: str = "https://api.openai.com/v1/chat/completions",
    ) -> None:
        self.api_key = api_key or os.environ.get("OPENAI_API_KEY")
        if not self.api_key:
            raise RuntimeError(
                "OPENAI_API_KEY not set. Export the key before using OpenAILLM."
            )
        self.model = model
        self.endpoint = endpoint

    def extract(self, document: str, module_name: Optional[str] = None) -> ExtractionResult:
        payload = {
            "model": self.model,
            "temperature": 0,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "You are an expert in decision governance and policy automation. "
                        "Extract deterministic rules and validation scenarios from the provided document. "
                        "Respond ONLY with valid JSON matching this schema: "
                        "{\n"
                        "  \"module_name\": string,\n"
                        "  \"rules\": [ {\n"
                        "      \"name\": string,\n"
                        "      \"condition\": string,\n"
                        "      \"action\": string,\n"
                        "      \"message\": string\n"
                        "  } ],\n"
                        "  \"scenarios\": [ {\n"
                        "      \"name\": string,\n"
                        "      \"given\": object mapping to strings,\n"
                        "      \"expect\": object mapping to strings\n"
                        "  } ]\n"
                        "}\n"
                        "Conditions should use comparison operators (==, >=, <=, >, <) and logical 'and'."
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        "Document:\n" + document + "\n\nReturn JSON now."
                    ),
                },
            ],
        }

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        response = requests.post(self.endpoint, headers=headers, json=payload, timeout=60)
        response.raise_for_status()
        data = response.json()
        content = data["choices"][0]["message"]["content"].strip()
        if content.startswith("```"):
            content = content.strip("`")
            if content.startswith("json"):
                content = content[len("json") :].strip()
        try:
            parsed = json.loads(content)
        except json.JSONDecodeError as exc:
            snippet = content[:400]
            raise RuntimeError(
                "OpenAI response was not valid JSON. Snippet:\n" + snippet
            ) from exc

        module = module_name or parsed.get("module_name") or "policy.generated"
        rules = [
            ExtractedRule(
                name=item["name"],
                condition=item["condition"],
                action=item["action"],
                message=item.get("message", ""),
            )
            for item in parsed.get("rules", [])
        ]
        scenarios = [
            ExtractedScenario(
                name=item["name"],
                given=dict(item.get("given", {})),
                expect=dict(item.get("expect", {})),
            )
            for item in parsed.get("scenarios", [])
        ]

        actions = {rule.action for rule in rules}
        for scenario in scenarios:
            action_literal = scenario.expect.get("action")
            if action_literal:
                actions.add(action_literal)

        inputs = MockLLM()._infer_inputs(rules, scenarios)
        outputs = {"action": "Action"}
        return ExtractionResult(
            module_name=module,
            inputs=inputs,
            outputs=outputs,
            actions=actions,
            rules=rules,
            scenarios=scenarios,
        )


__all__ = [
    "MockLLM",
    "OpenAILLM",
    "ExtractedRule",
    "ExtractedScenario",
    "ExtractionResult",
]
