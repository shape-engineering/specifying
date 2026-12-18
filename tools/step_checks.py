"""Run complete, typed single-step examples without product-specific admission assumptions."""

from dataclasses import dataclass

if __package__:
    from . import binding_analysis, expressions as expr, quote_language, semantics
else:
    import binding_analysis
    import expressions as expr
    import quote_language
    import semantics


def prepare(model, behavior_id):
    spec = model["specification"]
    semantics.require_profile(spec)
    if spec.get("metamodelVersion") != "0.7" or spec.get("expressionLanguage") != expr.LANGUAGE:
        raise ValueError(f"expected metamodel 0.7 and {expr.LANGUAGE}")
    behavior = next((b for b in model["behaviors"] if b["id"] == behavior_id), None)
    if behavior is None:
        raise ValueError(f"unknown behavior {behavior_id}")
    if behavior["signature"]["outcome"]["independentResponses"] != "[]" or model.get("temporalContracts"):
        raise ValueError("single-step checks require empty independent responses and no temporal contracts")
    domain = model["domainModel"]
    if any("primitive" in d for d in domain.get("definitions", [])):
        raise ValueError("single-step checks do not supply product-specific primitives")
    if {"StepInput", "SubmitEvent"} & (domain["valueTypes"].keys() | domain["structuralViews"].keys()):
        raise ValueError("reserved input type StepInput or SubmitEvent")
    for name, kind in (("Boolean", "boolean"), ("RawText", "string"), ("Count", "integer")):
        if name in domain["valueTypes"] and domain["valueTypes"][name]["kind"] != kind:
            raise ValueError(f"M03 {name} must have kind {kind}")
    rules = {r["id"]: r for r in model["rules"] if r["id"] in behavior["ruleRefs"]}
    program, invariants, gaps = quote_language.compile_program(model, behavior, rules)
    # Whole-record equality also compares nested collections, even without a projection.
    fields = (text for view in program.domain.views.values() for text in view.values())
    if any("order immaterial" in text.split("; ")[1:] for text in fields) or any(
            node.type and node.type.unordered for tree in program.trees.values() for node in tree.walk()):
        raise ValueError("single-step checks require ordered collections")
    return rules, program, invariants, gaps


@dataclass
class Step:
    results: dict
    reasons: dict
    applies: dict
    verdict: str
    pending: tuple
    states: dict
    bindings: dict


def check_context(context, location, invariants, failure, functions=None, *, record_type="QuoteContext"):
    nodes = {k: expr.parse(v) if isinstance(v, str) else v for k, v in invariants.items()}
    values = {k: expr.evaluate(node, context, functions) for k, node in nodes.items()}
    records = getattr(functions, "records", None)
    if records:
        # Root predicates already have state-specific verdicts above.
        values.update(records.results(expr.Field(record_type), context, location, functions, include_root=False))
    result = semantics.combine(values.values(), every=True)
    if result is True:
        return
    problems = []
    for key, value in values.items():
        if value is False:
            problems.append(f"false {key} {nodes[key].source}" if key in nodes else f"false {key}")
        elif isinstance(value, semantics.Unknown):
            problems.append(f"{key} undecided {value.reason}")
    verdict = failure if result is False else "undecided"
    prefix = "M03 " if verdict == "invalid precondition" else ""
    raise ValueError(f"{prefix}{location}: {verdict} invariant " + ", ".join(sorted(problems)))


def evaluate_rules(rules, env, functions):
    results, reasons, applies = {}, {}, {}
    for key, (condition, constraint) in rules.items():
        def read(node, role):
            value = expr.evaluate(node, env, functions)
            if isinstance(value, semantics.Unknown):
                reasons[key] = f"{role}: {value.reason}"
            return value

        applies[key] = read(condition, "condition")
        results[key] = semantics.rule_verdict(applies[key], lambda: read(constraint, "constraint"))
    return results, reasons, applies


def assess(example, compiled, invariants, *, functions=None, trace=None, states=None, calls=None):
    before, after = example["before"], example["expectedNextContext"]
    if functions is None:
        functions = compiled.definitions.functions({})
    if compiled.definitions and compiled.definitions.records:
        functions.example, functions.trace, functions.calls = example["id"], trace, calls
    states = {} if states is None else states
    for side, context, typ, failure in (
            ("before", before, compiled.contexts[0], "invalid precondition"),
            ("expectedNextContext", after, compiled.contexts[1], "violated")):
        location = example["id"] + "." + side
        check_context(context, location, invariants, failure, functions, record_type=typ)
        rules = compiled.state_rules.get(typ, {})
        if not rules:
            continue
        outcomes, reasons, _ = evaluate_rules(rules, context, functions)
        states[side] = outcomes
        status = semantics.aggregate(outcomes.values())
        if status in ("violated", "undecided"):
            problem = failure if status == "violated" else status
            details = [f"{rid} {v} {reasons.get(rid, '')}".rstrip() for rid, v in outcomes.items()
                       if v in ("violated", "undecided")]
            raise ValueError(f"{location}: {problem} state rule " + ", ".join(sorted(details)))
    env = {"before": before, "after": after, "input": example["input"]}
    compiled.bind(env, functions)
    results, reasons, applies = evaluate_rules(compiled.rules, env, functions)
    pending = tuple(dict.fromkeys(getattr(functions, "pending", ())))
    verdict = semantics.aggregate(results.values())
    if pending and verdict != "violated":
        verdict = "undecided"
    return Step(results, reasons, applies, verdict, pending, states, {k: env[k] for k in compiled.bindings})


def run(model):
    ok = True
    for behavior in model["behaviors"]:
        scope = behavior["id"]
        rules, program, invs, gaps = prepare(model, scope)
        examples = [e for e in model.get("examples", []) if e["behavior"] == scope]
        if not examples:
            raise ValueError(f"{scope} undecided: no examples")
        for gap in gaps:
            print(f"{scope} undecided: {gap}")
            ok = False
        for e in examples:
            try:
                step = assess(e, program, invs)
            except ValueError as exc:
                print(f"{scope} {e['id']} ERROR: {exc}")
                ok = False
                continue
            active = [k for k, v in step.results.items() if v != "not-applicable"]
            print(f"{scope} {e['id']} step={step.verdict} rules={','.join(active) or 'none'}")
            if step.verdict != "satisfied":
                ok = False
                for detail in step.pending:
                    print(f"  undecided {detail}")
                for k in active:
                    if step.results[k] in ("violated", "undecided"):
                        row = binding_analysis.review(model, program, rule=k)["rules"][k]
                        label = " ".join(filter(None, (k, rules[k].get("name"))))
                        print(f"  {step.results[k]} {label} "
                              f"[{','.join(row['decisionRefs'])}] {row['expandedCondition']} "
                              f"=> {row['constraint']} {step.reasons.get(k, '')}".rstrip())
    return ok
