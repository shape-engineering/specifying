"""Quote step evaluation. Only B02 has a specialized admission and count analysis."""

from dataclasses import dataclass, field

if __package__:
    from . import expressions as expr, quote_language as quote, semantics, step_checks
else:
    import expressions as expr
    import quote_language as quote
    import semantics
    import step_checks


def prepare(model, behavior_id="B02"):
    def supported(valid, detail):
        if not valid:
            raise ValueError(f"{behavior_id} undecided: unsupported or missing {detail}")

    spec = model["specification"]
    semantics.require_profile(spec)
    legacy = quote.legacy_quote(spec)
    selected = semantics.quote_versions(spec)
    supported(legacy or selected, "specification")
    language = selected[1] if selected else expr.LANGUAGE
    supported(spec.get("expressionLanguage") == language or
              legacy and spec.get("expressionLanguage") == "FEEL-candidate-profile", "expressionLanguage")
    if legacy and spec["expressionLanguage"] == expr.LANGUAGE:
        supported(spec.get("semanticsVersion") == semantics.VERSION, "semanticsVersion")
    supported(behavior_id == "B02" or behavior_id == "B01" and not legacy, "behavior")
    behavior = next((b for b in model["behaviors"] if b["id"] == behavior_id), None)
    supported(behavior and behavior.get("boundary") == "product", f"{behavior_id} product boundary")
    signature = behavior["signature"]
    if behavior_id == "B02":
        supported(signature["input"] == {"event": "SubmitQuote"}, "SubmitQuote")
    else:
        supported(signature["input"] == {"field": "FieldName", "rawValue": "RawText"}, "edit input")
    supported(signature["context"]["before"] == "QuoteContext" and
              signature["outcome"]["nextContext"] == "after: QuoteContext", "QuoteContext")
    supported(signature["outcome"]["independentResponses"] == "[]", "response")
    if legacy:
        supported(set(behavior.get("bindings", {})) == set(quote.legacy_profile()["bindingTypes"]), "bindings")
    rules = {r["id"]: r for r in model["rules"] if r["id"] in behavior["ruleRefs"]}
    if behavior_id == "B02":
        for key in ("AR05", "AR06", "AR07", "AR08", "AR09", "AR10", "AR11", "AR20", "AR23", "AR-S01"):
            supported(key in rules, key)
    program, invs, gaps = quote.compile_program(model, behavior, rules)
    supported(program.domain.values.get("WeightG", {}).get("unit") == "g", "DD02 WeightG unit")
    for key in ("accepted", "issues"):
        field = program.domain.field(program.domain.views["QuoteContext"][key], key)
        supported(field.unordered, f"QuoteContext.{key} order")
    if not program.definitions or not program.definitions.records:
        supported(len(invs) >= 4, "QuoteContext invariants")
    return rules, program, invs, gaps


def integer_grams(value):
    if value.denominator != 1 or value <= 0:
        raise ValueError("M06 DD02 expected positive whole grams")
    try:
        return int(value)
    except ValueError:
        return semantics.Unknown("evaluation-limit DD02 weightG")


check_context = step_checks.check_context


ADMISSION = ("AR05", "AR08", "AR09")


def required_counts(node, old_count):
    """Prove necessary counts only from direct equalities in a conjunction."""
    if node.op == "and":
        return required_counts(node.args[0], old_count) | required_counts(node.args[1], old_count)
    if node.op != "=" or not expr.count_of(node.args[0], "after.accepted"):
        return set()
    rhs = node.args[1]
    if expr.count_of(rhs, "before.accepted"):
        return {old_count}
    if rhs.op == "+" and expr.count_of(rhs.args[0], "before.accepted") and rhs.args[1].op == "int":
        return {old_count + rhs.args[1].args[0]}
    return set()


@dataclass
class Step:
    before_check: dict | semantics.Unknown | None
    reusable: bool | semantics.Unknown | None
    results: dict
    reasons: dict
    verdict: str
    coverage: str | None
    consistency: str
    conflict: dict
    pending: tuple = ()
    states: dict = field(default_factory=dict)
    applies: dict = field(default_factory=dict)


def comparison_context(context):
    """Normalize the two unordered fields without touching the original evidence."""
    return {**context, "accepted": sorted(context["accepted"], key=lambda s: s["identity"]),
            "issues": sorted(context["issues"])}


def assess(example, compiled, invariants, *, trace=None, states=None, calls=None, binding_values=None):
    before = comparison_context(example["before"])
    normalized = {**example, "before": before,
                  "expectedNextContext": comparison_context(example["expectedNextContext"])}
    step = step_checks.assess(normalized, compiled, invariants, functions=compiled.functions(integer_grams),
                              trace=trace, states=states, calls=calls)
    if binding_values is not None:
        binding_values.update(step.bindings)
    applies, verdict, env = step.applies, step.verdict, step.bindings
    counts = {}
    submit = compiled.behavior == "B02"
    for key, (condition, constraint) in compiled.rules.items():
        # A condition dependent on y cannot prove a contradiction for all y at x.
        if submit and applies[key] is True and not expr.reads_after(condition):
            for count in required_counts(constraint, len(before["accepted"])):
                counts.setdefault(count, []).append(key)

    coverage = semantics.coverage(applies[key] for key in ADMISSION) if submit else None
    # The structurally valid candidate witnesses a nonempty Ω. A single failed
    # candidate gives no information about other candidates, absent a proof.
    consistency = "witnessed" if verdict in ("satisfied", "no-applicable-rule") else "undecided"
    conflict = {}
    if len(counts) > 1:
        consistency, conflict = "conflict", counts
    # Historical slices exposed a record for migration diagnostics. It is not a step input.
    reuse = applies.get("AR08") if compiled.state_rules else env.get("reusable")
    return Step(env.get("beforeCheck"), reuse, step.results, step.reasons,
                verdict, coverage, consistency, conflict, step.pending, step.states, applies)


def judge(example, rules, invariants=None):
    """Review one example against the published v0.6 bindings with rule overrides."""
    if __package__:
        from .check_spec import load
    else:
        from check_spec import load
    model = load(quote.ROOT / "specification.yaml")
    model["rules"] = list(rules.values())
    _, program, original, _ = prepare(model)
    step = assess(example, program, original if invariants is None else invariants)
    return step.reusable, step.results


def review(model, behavior_id="B02"):
    rules, compiled, invariants, gaps = prepare(model, behavior_id)
    for gap in gaps:
        print(f"{behavior_id} static check undecided: {gap}")
    examples = [e for e in model.get("examples", []) if e["behavior"] == behavior_id]
    if not examples:
        raise ValueError(f"{behavior_id} undecided: no examples")
    failed = bool(gaps)
    for e in examples:
        try:
            step = assess(e, compiled, invariants)
        except ValueError as exc:
            raise ValueError(f"{behavior_id} {e['id']}: {exc}") from exc
        except (KeyError, IndexError, TypeError) as exc:
            raise ValueError(f"{behavior_id} {e['id']} undecided: unsupported record shape ({exc})") from exc
        before, after = e["before"], e["expectedNextContext"]
        old, new = (c["current"][0]["submission"]["identity"] if c["current"] else "none"
                    for c in (before, after))
        hits = [key for key, value in step.results.items() if value == "satisfied"]
        reuse = "unknown" if isinstance(step.reusable, semantics.Unknown) else str(step.reusable).lower()
        reuse_info = f" reusable={reuse}" if behavior_id == "B02" else ""
        admission = f"admission={step.coverage} " if step.coverage else ""
        print(f"{behavior_id} {e['id']} step={step.verdict}{reuse_info} current={old}->{new} "
              f"accepted={len(before['accepted'])}->{len(after['accepted'])} satisfied={','.join(hits)} "
              f"{admission}consistency={step.consistency}")
        for side, outcomes in step.states.items():
            print(f"  state {side}: " + ", ".join(f"{k}={v}" for k, v in outcomes.items()))
        failed |= step.verdict != "satisfied" or step.coverage not in (None, "covered")
        for detail in step.pending:
            print(f"  derived invariant {detail}")
        if step.coverage == "gap":
            print("  adequacy gap: no applicable admission branch (AR05, AR08, AR09)")
        if step.conflict:
            for count, keys in sorted(step.conflict.items()):
                print(f"  conflict: {','.join(keys)} requires count(after.accepted) = {count}")
        for key, verdict in step.results.items():
            if verdict in ("violated", "undecided"):
                rule = rules[key]
                refs = ",".join(rule.get("decisionRefs", []))
                detail = f" ({step.reasons[key]})" if key in step.reasons else ""
                print(f"  {verdict} {key} [{refs}] {rule['condition']} => {rule['constraint']}{detail}")
    return not failed
