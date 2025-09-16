# GuardedPolicyFabric

GuardedPolicyFabric is a sandbox for experimenting with **policy-as-code**. It turns policy documents (guidelines, laws, security standards) into small executable programs so you can see, test, and compare how they behave:

1. **Write or ingest natural-language policy** (`documents/*.txt`, `.pdf`).
2. **Extract consistent rules and test cases** with a language model (`src/pipeline.py`).
3. **Compile to the Adaptive Logic Fabric (ALF) DSL** and run scenarios through an interpreter (`src/alf_runtime.py`).
4. **Catch regressions immediately** whenever policy text changes (the DSL records which rule fired and what state changed).

> **Goal:** make policy governance auditable, repeatable, and developer-friendly. Instead of debating prose, we execute it.

---

## Motivation (Plain Language)

Policies drift. A new draft of an access policy may quietly relax a control; a legal amendment may make a detention limit stricter. Humans may miss the change. GuardedPolicyFabric automates the comparison:

- Convert policies into rules and scenarios (examples provided).
- Run the old and new logic side by side.
- Treat the result like unit tests for governance. If a behaviour changes, the trace tells you *why*.

No vendor lock-in; BTP, healthcare, public law, or factory safety all flow through the same pipeline.

---

## How It Works in Three Steps

1. **Write the policy** – type ALF directly or place a natural-language document in `documents/`.
2. **Generate rules** – run `python src/pipeline.py <doc> <output.alf>` to extract rules/scenarios automatically.
3. **Execute scenarios** – run `python src/alf_runtime.py <output.alf>` to see PASS/FAIL results, traces, and state updates.

Change the document and repeat. Differences show up instantly in the scenario outputs.

---

## How the ALF Language Works

ALF is intentionally small. A module declares inputs, outputs, optional state (for state-aware reasoning), and rules:

```alf
module access.control

enum Action { APPROVE, REVIEW, DENY }

input service_plan: String
input user_assurance: String
input region: String
state last_decision: Action
output action: Action

rule premium priority high:
  when service_plan == "premium" guard last_decision != REVIEW ->
    emit action = REVIEW next last_decision = REVIEW log "Manual approval required"

scenario premium_user:
  given service_plan=premium, user_assurance=high, region=europe, last_decision=APPROVE
  expect action=REVIEW, state.last_decision=REVIEW
```

Run it:

```bash
python src/alf_runtime.py examples/warehouse.alf
```

You get a PASS/FAIL summary plus the execution trace for each scenario:

```
Scenario premium_user:: PASS
  Outputs: {'action': 'REVIEW'}
  State updates: {'last_decision': 'REVIEW'}
  Trace:
    - premium:action=REVIEW :: Manual approval required
    -   next last_decision=REVIEW
```

---

## End-to-End Example (SAP BTP Access Policy)

### 1. Baseline Policy (v1)
`documents/btp_access_v1.txt`
```
Rule: If service_plan = premium and user_assurance = high then action APPROVE
Rule: If service_plan = trial then action APPROVE
Rule: If region = restricted then action DENY
```

Generate and run:
```bash
python src/pipeline.py documents/btp_access_v1.txt generated/btp_access_v1.alf
```
Key scenarios pass:
- Premium + high assurance → APPROVE
- Trial → APPROVE (auto)
- Restricted region → DENY

### 2. Updated Policy (v2)
`documents/btp_access_v2.txt`
```
Rule: If service_plan = premium then action REVIEW
Rule: If service_plan = trial then action REVIEW
Rule: If user_assurance = low then action DENY
```

Run the same pipeline:
```bash
python src/pipeline.py documents/btp_access_v2.txt generated/btp_access_v2.alf
```

### 3. Compare Behaviour
```python
from pathlib import Path
from alf_runtime import parse_module, evaluate_module
v1 = parse_module(Path('generated/btp_access_v1.alf').read_text())
v2 = parse_module(Path('generated/btp_access_v2.alf').read_text())
case = {"service_plan": "premium", "user_assurance": "high", "region": "europe"}
print('v1', evaluate_module(v1, case)[0])
print('v2', evaluate_module(v2, case)[0])
```

Output shows the drift instantly:
```
v1 {'action': 'APPROVE'}
v2 {'action': 'REVIEW'}
```
Trials also switch from `APPROVE` → `REVIEW`. A new low-assurance clause appears in v2, denying users v1 accepted. No guesswork—the DSL enforces it.

---

## Quick Start

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install requests PyPDF2
```

- Run interpreter examples: `python src/alf_runtime.py examples/warehouse.alf`
- Generate from policy docs: `python src/pipeline.py <doc> <output.alf>`
- Use the generated `.alf` as repeatable regression tests for future drafts.

Optional: set `OPENAI_API_KEY` to use a real LLM; otherwise the pipeline uses the rule-based `MockLLM` parser.

---

## Repository Layout

- `src/alf_runtime.py` – guard-aware interpreter (reads `.alf`, runs scenarios, prints traces)
- `src/pipeline.py` – policy → ALF translator (calls LLM, writes module, runs tests)
- `documents/` – sample policy texts (Healthcare, SAP Publications, SAP BTP, BNS, etc.)
- `examples/` – hand-crafted `.alf` programs showing guards, state transitions, and priorities
- `generated/` – output modules created by the pipeline (kept for diffing)

---

## Stateful Rules in Practice

- `guard <condition>` keeps a rule clause from firing when the contextual state would make it invalid (e.g., “restart only if the previous action was STOP”).
- `next state = value` records successor state once the clause runs. Scenarios can assert on these updates with `state.<name>=...`.
- Traces list both emitted outputs and state transitions so you always know what the policy did.

---

## Extensibility Ideas

- Teach the LLM extractor to emit priority/guard hints directly (e.g., “unless” clauses → guards).
- Add temporal lookback (`metric@1`) for policies that depend on previous cycles.
- Integrate with CI/CD to block rule deployments if regression scenarios fail.

---

## License

MIT License. Use, adapt, and extend. Contributions and policy experiments welcome!
