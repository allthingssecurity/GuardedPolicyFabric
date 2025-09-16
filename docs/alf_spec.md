# Adaptive Logic Fabric (ALF) DSL Specification

Adaptive Logic Fabric (ALF) is a concise domain-specific language for designing temporal decision automation. The language combines declarative rule blocks with executable scenarios so policies, operating procedures, and governance protocols can be modelled, simulated, and tested in a uniform way.

## 1. Lexical Rules

- Character set: ASCII
- Whitespace: space, tab, newline, carriage return
- Comments: `// inline comment`
- Identifiers: `[A-Za-z_][A-Za-z0-9_]*`
- Literals: integers (`123`), reals (`12.3`), booleans (`true` / `false`), strings (`"text"`)

## 2. Program Structure

A `.alf` file declares exactly one module:

```
module <name>
```

Within a module, the following sections can appear in any order:

1. Enumerations: `enum <Name> { VALUE, ... }`
2. Input declarations: `input <name>: <Type>`
3. Output declarations: `output <name>: <Type>`
4. State declarations: `state <name>: <Type>`
4. Rule blocks
5. Scenario blocks

## 3. Types

- Primitive types: `Boolean`, `Integer`, `Real`, `String`
- Enumerations defined with `enum`

## 4. Rules

```
rule <rule_name> priority <level>:
  when <condition> [guard <state_condition>] -> emit <output> = <value>
    [next <state_name>=<value>[, ...]] [log "message"]
  ...
end
```

Priority levels (from highest precedence): `critical`, `high`, `medium`, `low`. Rules are evaluated by priority then by declaration order. The first matching clause emits the specified output and records an execution trace. Multiple clauses can be declared inside the same rule to express fallbacks.

Conditions support boolean logic (`and`, `or`, `not`) and comparisons (`==`, `!=`, `>`, `<`, `>=`, `<=`). Literals, inputs, previous outputs, and enumeration constants can appear in expressions.

- `guard` expressions enforce **guarded-successor** semantics: a clause only fires if the guard holds in the current state.
- `next` assignments describe state transitions applied after the clause fires. Successor values surface in scenario traces and in expectations via the `state.<name>` prefix.

## 5. Scenarios

Scenarios execute rule logic against concrete inputs and validate expected outputs:

```
scenario <name>:
  given <input>=<value>, ...
  expect <output>=<value>, ..., state.<name>=<value>
end
```

Running a scenario yields a pass/fail verdict and an execution trace capturing which rules fired.

## 6. Tooling

The reference interpreter (`alf_runtime.py`) provides:

- Parsing and validation for modules, rules, and scenarios
- Safe expression evaluation with a restricted AST
- Rule execution ordered by priority
- Scenario runner with human-readable trace output

Execute with:

```
python src/alf_runtime.py examples/warehouse.alf
```

## 7. Example Domains

- Industrial safety: halt robotic cells when sensors indicate hazards, coordinate maintenance, and notify supervisors.
- Financial compliance: trigger enhanced due diligence when risk scores exceed thresholds while logging audit evidence.
- Healthcare pathways: revise care plans based on patient vitals and automate escalation to clinical teams.
- Government policy automation: encode statutes (e.g., detention limits, review procedures) and verify proposed amendments.

## 8. LLM Extraction Pipeline

- `src/llm_client.py` ships with both `MockLLM` (offline testing) and `OpenAILLM`, which reads `OPENAI_API_KEY` and calls the OpenAI Chat Completions API (default model `gpt-4o-mini`).
- `src/document_utils.py` converts `.txt` or `.pdf` sources into clean text; install `PyPDF2` if PDF ingestion is required.
- `src/pipeline.py` auto-detects the extractor: if the API key is present the real LLM is used, otherwise the mock logic keeps working.
- Run `python3 src/pipeline.py <document> <output.alf>` to generate a module and execute any scenarios returned by the LLM.

## 9. Extensibility

Future enhancements may include:

- Temporal lookback syntax (`metric@1`) for historical references
- Contract declarations for runtime verification
- Effect annotations to bind outputs to workflow/process connectors
