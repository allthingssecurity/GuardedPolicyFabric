from __future__ import annotations

import ast
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


class DSLParseError(RuntimeError):
    pass


@dataclass
class EnumType:
    name: str
    values: List[str]


@dataclass
class Symbol:
    name: str
    type_name: str


@dataclass
class RuleClause:
    condition: str
    guard: Optional[str]
    emit_target: str
    emit_value: str
    log_message: Optional[str] = None
    next_assignments: Dict[str, Any] = field(default_factory=dict)


@dataclass
class Rule:
    name: str
    priority: str
    clauses: List[RuleClause] = field(default_factory=list)


@dataclass
class Scenario:
    name: str
    given: Dict[str, Any]
    expectations: Dict[str, Any]


@dataclass
class Module:
    name: str
    enums: Dict[str, EnumType]
    inputs: Dict[str, Symbol]
    outputs: Dict[str, Symbol]
    states: Dict[str, Symbol]
    rules: List[Rule]
    scenarios: List[Scenario]


PRIORITY_ORDER = {
    "critical": 0,
    "high": 1,
    "medium": 2,
    "low": 3,
}


def parse_enum(line_iter: List[str], header: str) -> Tuple[EnumType, int]:
    name = header.split()[1]
    if "{" not in header:
        raise DSLParseError(f"Enum {name} missing '{{'")
    values: List[str] = []
    consumed = 0
    if header.strip().endswith("{"):
        pass
    else:
        brace_index = header.index("{")
        rest = header[brace_index + 1 :].strip()
        if rest.endswith("}"):
            rest = rest[:-1].strip()
            if rest:
                values.extend([v.strip() for v in rest.split(",") if v.strip()])
            return EnumType(name=name, values=values), consumed
        else:
            if rest:
                values.extend([v.strip() for v in rest.split(",") if v.strip()])
    while consumed < len(line_iter):
        line = line_iter[consumed].strip()
        consumed += 1
        if not line:
            continue
        if line.endswith("}"):
            line = line[:-1].strip()
            if line:
                values.extend([v.strip() for v in line.split(",") if v.strip()])
            break
        values.extend([v.strip() for v in line.split(",") if v.strip()])
    else:
        raise DSLParseError("Enum {} missing closing '}'".format(name))
    return EnumType(name=name, values=values), consumed


def parse_rule(lines: List[str], header: str) -> Tuple[Rule, int]:
    parts = header.split()
    if len(parts) < 2:
        raise DSLParseError("rule header requires name")
    name = parts[1]
    priority = "medium"
    if "priority" in parts:
        idx = parts.index("priority")
        if idx + 1 >= len(parts):
            raise DSLParseError(f"rule {name} priority missing level")
        priority = parts[idx + 1].lower()
    clauses: List[RuleClause] = []
    consumed = 0
    while consumed < len(lines):
        raw_line = lines[consumed]
        consumed += 1
        line = raw_line.strip()
        if not line:
            continue
        if line.lower() == "end":
            break
        if not line.startswith("when"):
            raise DSLParseError(f"Unexpected line in rule {name}: {raw_line}")
        clause = line[len("when") :].strip()
        if "->" not in clause:
            raise DSLParseError(f"Rule clause missing '->' in rule {name}")
        condition_part, action_part = clause.split("->", 1)
        condition_part = condition_part.strip()
        guard_expr: Optional[str] = None
        if " guard " in condition_part:
            condition_part, guard_section = condition_part.split(" guard ", 1)
            condition_part = condition_part.strip()
            guard_expr = guard_section.strip()
        action = action_part.strip()
        log_message = None
        if " log " in action:
            action, log_part = action.rsplit(" log ", 1)
            log_message = log_part.strip().strip('"')
        next_assignments: Dict[str, Any] = {}
        if " next " in action:
            action, next_part = action.split(" next ", 1)
            next_assignments = parse_assignments(next_part)
        if not action.lower().startswith("emit"):
            raise DSLParseError(f"Only emit supported in rule {name}")
        emit_expr = action[len("emit") :].strip()
        if "=" not in emit_expr:
            raise DSLParseError(f"Emit statement missing '=' in rule {name}")
        target, value = [p.strip() for p in emit_expr.split("=", 1)]
        clauses.append(
            RuleClause(
                condition=condition_part,
                guard=guard_expr,
                emit_target=target,
                emit_value=value,
                log_message=log_message,
                next_assignments=next_assignments,
            )
        )
    return Rule(name=name, priority=priority, clauses=clauses), consumed


def parse_scenario(lines: List[str], header: str) -> Tuple[Scenario, int]:
    parts = header.split()
    if len(parts) < 2:
        raise DSLParseError("scenario header requires name")
    name = parts[1]
    given: Dict[str, Any] = {}
    expects: Dict[str, Any] = {}
    consumed = 0
    while consumed < len(lines):
        raw_line = lines[consumed]
        consumed += 1
        line = raw_line.strip()
        if not line:
            continue
        lower = line.lower()
        if lower == "end":
            break
        if lower.startswith("given"):
            assignments = line[len("given") :].strip()
            given.update(parse_assignments(assignments))
        elif lower.startswith("expect"):
            assignments = line[len("expect") :].strip()
            expects.update(parse_assignments(assignments))
        else:
            raise DSLParseError(f"Unknown clause in scenario {name}: {raw_line}")
    return Scenario(name=name, given=given, expectations=expects), consumed


def parse_assignments(text: str) -> Dict[str, Any]:
    result: Dict[str, Any] = {}
    chunks = [chunk.strip() for chunk in text.split(",") if chunk.strip()]
    for chunk in chunks:
        if "=" not in chunk:
            raise DSLParseError(f"Malformed assignment: {chunk}")
        name, value = [p.strip() for p in chunk.split("=", 1)]
        result[name] = parse_literal(value)
    return result


def parse_literal(value: str) -> Any:
    lower = value.lower()
    if lower == "true":
        return True
    if lower == "false":
        return False
    if value.startswith('"') and value.endswith('"'):
        return value[1:-1]
    try:
        if "." in value:
            return float(value)
        return int(value)
    except ValueError:
        return value


def parse_module(text: str) -> Module:
    lines = text.splitlines()
    idx = 0
    module_name: Optional[str] = None
    enums: Dict[str, EnumType] = {}
    inputs: Dict[str, Symbol] = {}
    outputs: Dict[str, Symbol] = {}
    states: Dict[str, Symbol] = {}
    rules: List[Rule] = []
    scenarios: List[Scenario] = []

    while idx < len(lines):
        raw_line = lines[idx]
        idx += 1
        line = raw_line.strip()
        if not line or line.startswith("//"):
            continue
        lower = line.lower()
        if lower.startswith("module"):
            parts = line.split()
            if len(parts) != 2:
                raise DSLParseError("module declaration requires single name")
            module_name = parts[1]
        elif lower.startswith("enum"):
            enum, consumed = parse_enum(lines[idx:], line)
            enums[enum.name] = enum
            idx += consumed
        elif lower.startswith("input"):
            name, sym = parse_symbol(line)
            inputs[name] = sym
        elif lower.startswith("output"):
            name, sym = parse_symbol(line)
            outputs[name] = sym
        elif lower.startswith("state"):
            name, sym = parse_symbol(line)
            states[name] = sym
        elif lower.startswith("rule"):
            rule, consumed = parse_rule(lines[idx:], line)
            rules.append(rule)
            idx += consumed
        elif lower.startswith("scenario"):
            scenario, consumed = parse_scenario(lines[idx:], line)
            scenarios.append(scenario)
            idx += consumed
        else:
            raise DSLParseError(f"Unknown statement: {raw_line}")

    if not module_name:
        raise DSLParseError("Module declaration missing")
    return Module(
        name=module_name,
        enums=enums,
        inputs=inputs,
        outputs=outputs,
        states=states,
        rules=rules,
        scenarios=scenarios,
    )


def parse_symbol(line: str) -> Tuple[str, Symbol]:
    parts = line.split()
    if len(parts) < 2 or ":" not in line:
        raise DSLParseError(f"Malformed symbol declaration: {line}")
    name_type = line.split(None, 1)[1]
    name, type_name = [p.strip() for p in name_type.split(":", 1)]
    type_name = type_name.strip()
    return name, Symbol(name=name.strip(), type_name=type_name)


ALLOWED_AST_NODES = (
    ast.Expression,
    ast.BoolOp,
    ast.UnaryOp,
    ast.BinOp,
    ast.Compare,
    ast.Name,
    ast.Load,
    ast.Constant,
    ast.And,
    ast.Or,
    ast.Not,
    ast.Eq,
    ast.NotEq,
    ast.Gt,
    ast.GtE,
    ast.Lt,
    ast.LtE,
)


def safe_eval(expression: str, context: Dict[str, Any], enums: Dict[str, EnumType]) -> Any:
    try:
        tree = ast.parse(expression, mode="eval")
    except SyntaxError as exc:
        raise DSLParseError(f"Invalid expression '{expression}': {exc}")
    for node in ast.walk(tree):
        if not isinstance(node, ALLOWED_AST_NODES):
            raise DSLParseError(f"Unsupported expression element: {ast.dump(node)}")
        if isinstance(node, ast.Name):
            allowed_names = set(context.keys()) | {"true", "false"}
            for enum in enums.values():
                allowed_names.update(enum.values)
            if node.id not in allowed_names:
                context.setdefault(node.id, False)
    runtime_context = {**context, "true": True, "false": False}
    for enum in enums.values():
        for value in enum.values:
            runtime_context.setdefault(value, value)
    try:
        return eval(compile(tree, "<expr>", mode="eval"), {"__builtins__": {}}, runtime_context)
    except TypeError:
        return False


def evaluate_module(module: Module, inputs: Dict[str, Any]) -> Tuple[Dict[str, Any], List[str], Dict[str, Any]]:
    context = inputs.copy()
    outputs: Dict[str, Any] = {}
    trace: List[str] = []
    state_updates: Dict[str, Any] = {}

    sorted_rules = sorted(
        module.rules,
        key=lambda r: (PRIORITY_ORDER.get(r.priority, 99), module.rules.index(r)),
    )
    for rule in sorted_rules:
        for clause in rule.clauses:
            if clause.emit_target in outputs:
                continue
            evaluation_context = context | outputs
            result = safe_eval(clause.condition, evaluation_context, module.enums)
            if result:
                if clause.guard is not None:
                    guard_result = safe_eval(clause.guard, evaluation_context, module.enums)
                    if not guard_result:
                        continue
                value = resolve_value(clause.emit_value, module.enums, context | outputs)
                outputs[clause.emit_target] = value
                log = clause.log_message or f"Rule {rule.name} fired"
                trace.append(f"{rule.name}:{clause.emit_target}={value} :: {log}")
                if clause.next_assignments:
                    for key, assignment in clause.next_assignments.items():
                        state_updates[key] = assignment
                        context[key] = assignment
                        trace.append(f"  next {key}={assignment}")
                break
    return outputs, trace, state_updates


def resolve_value(value: str, enums: Dict[str, EnumType], context: Dict[str, Any]) -> Any:
    if value in context:
        return context[value]
    for enum in enums.values():
        if value in enum.values:
            return value
    return parse_literal(value)


def run_scenarios(module: Module) -> List[Tuple[Scenario, bool, Dict[str, Any], List[str], Dict[str, Any], Dict[str, Any]]]:
    results = []
    for scenario in module.scenarios:
        outputs, trace, state_updates = evaluate_module(module, scenario.given)
        success = True
        failures: Dict[str, Tuple[Any, Any]] = {}
        for name, expected in scenario.expectations.items():
            actual = outputs.get(name)
            if actual is None and name.startswith("state."):
                state_name = name.split(".", 1)[1]
                actual = state_updates.get(state_name)
            if actual != expected:
                success = False
                failures[name] = (expected, actual)
        results.append((scenario, success, outputs, trace, failures, state_updates))
    return results


def load_and_run(path: Path) -> None:
    module = parse_module(path.read_text())
    results = run_scenarios(module)
    for scenario, success, outputs, trace, failures, state_updates in results:
        status = "PASS" if success else "FAIL"
        print(f"Scenario {scenario.name}: {status}")
        print(f"  Given: {scenario.given}")
        print(f"  Outputs: {outputs}")
        if state_updates:
            print(f"  State updates: {state_updates}")
        print("  Trace:")
        for item in trace:
            print(f"    - {item}")
        if not success:
            print("  Failures:")
            for name, (expected, actual) in failures.items():
                print(f"    {name}: expected {expected}, actual {actual}")
        print()


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Run Adaptive Logic Fabric DSL scenarios")
    parser.add_argument("file", type=Path, help="Path to .alf module")
    args = parser.parse_args()
    load_and_run(args.file)


if __name__ == "__main__":
    main()
