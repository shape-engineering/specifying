"""Replay the published evidence across the v0.6 through v0.11 quote specifications."""

from copy import deepcopy
import json
import re
from pathlib import Path
import sys

import yaml

if __package__:
    from . import baggage_b02 as b02, check_spec, quote_language as quote, semantics
else:
    import baggage_b02 as b02
    import check_spec
    import quote_language as quote
    import semantics


ROOT = Path(__file__).resolve().parents[1] / "semantics"
CASE = json.loads((ROOT / "conformance.json").read_text(encoding="utf-8"))["baggageQuote"]
MIGRATION = CASE["migration"]
SCOPES = CASE["ruleScopes"]
BINDINGS = CASE["bindingReview"]


def same(site, actual, expected):
    if actual != expected:
        raise ValueError(f"{site}: got {actual!r}, expected {expected!r}")


def evidence_value(value):
    return semantics.Unknown(value["unknown"]) if isinstance(value, dict) else value


def compile_pair(old, new):
    pair = []
    for model in (old, new):
        check_spec.validate(model)
        _, program, invs, gaps = b02.prepare(model)
        same("capability gaps", gaps, [])
        pair.append((program, invs))
    previous, current = (set(p.rules) for p, _ in pair)
    moved = set(MIGRATION["moved"]) if quote.legacy_quote(old["specification"]) else set()
    same("removed B02 rules", previous - current, moved)
    same("added B02 rules", current - previous, set())
    return pair


def draft_observations(program, draft):
    """Project actual post-v0.9 bindings to the old evidence format, outside the step evaluator."""
    functions = program.functions(b02.integer_grams)
    before = {"draft": draft, "current": [], "accepted": [], "issues": []}
    env = program.bind({"before": before, "input": {"event": "SubmitQuote"}}, functions)
    conditions = semantics.choose(env["draftOK"], lambda: [functions["interpretConditions"](draft)], lambda: [])
    return {"draft": draft, "membershipValid": env["memberOK"], "weightValid": env["weightOK"],
            "admissible": env["draftOK"], "conditions": conditions, "invalidFields": env["invalidFields"]}


def paired_steps(pair, example):
    """Compare the actual executions separately from the projected draft observations."""
    key, scope = example["id"], example["behavior"]
    steps, observations, traces = [], [], []
    renames = BINDINGS["renames"][scope]
    for program, invariants in pair:
        reads, calls, env = [], [], {}
        steps.append(b02.assess(example, program, invariants, trace=reads, calls=calls, binding_values=env))
        observations.append(env)
        if pair[0][0].state_rules:
            def event(row):
                site = row["site"]
                for old, new in renames.items():
                    if site == scope + ".bindings." + old:
                        site = scope + ".bindings." + new
                return (site, row.get("read", row.get("call")), row["status"], row["outcome"])
            traces.append(([event(r) for r in reads], [event(c) for c in calls]))
    if traces:
        same(key + ".execution", traces[1], traces[0])
        same(key + ".states", steps[1].states, steps[0].states)
        retained = {renames.get(k, k): v for k, v in observations[0].items()
                    if k not in BINDINGS["removed"].get(scope, [])}
        same(key + ".bindings", observations[1], retained)
    if scope == "B02":
        # Disabling AR08 in the gap experiment must not erase the underlying binding.
        same(key + ".matching", observations[1].get("hasMatchingPendingQuote", observations[1].get("reusable")),
             observations[0]["reusable"])
    return steps


def compare_step(pair, example, expected):
    old, new = paired_steps(pair, example)
    key = example["id"]
    drafts = [draft_observations(p, example["before"]["draft"]) if step.before_check is None
              else step.before_check for (p, _), step in zip(pair, (old, new))]
    same(key + ".before_check", drafts[1], drafts[0])
    for attr in ("verdict", "coverage", "consistency", "conflict", "reasons", "pending"):
        same(f"{key}.{attr}", getattr(new, attr), getattr(old, attr))
    for rule, result in old.results.items():
        if rule in MIGRATION["moved"]:
            same(key + ".legacy." + rule, result, "satisfied")
        else:
            same(key + "." + rule + ".condition", new.applies[rule], old.applies[rule])
            same(key + "." + rule, new.results[rule], result)
    same(key + ".step", new.verdict, expected.get("step", expected.get("expected", "satisfied")))
    same(key + ".coverage", new.coverage, expected.get("coverage", "covered"))
    same(key + ".consistency", new.consistency, expected.get("consistency", "witnessed"))
    same(key + ".counts", {str(k): v for k, v in new.conflict.items()}, expected.get("counts", {}))
    same(key + ".violated", {r for r, v in new.results.items() if v == "violated"}, set(expected.get("violated", [])))
    if "reusable" in expected:
        same(key + ".reusable", new.reusable, expected["reusable"])
    for rule in set(expected.get("satisfied", [])) - MIGRATION["moved"].keys():
        same(key + "." + rule, new.results[rule], "satisfied")
    return len(new.results)


def compare(old, new):
    pair = compile_pair(old, new)
    evidence = {}
    for b in new["behaviors"]:
        key = b["id"]
        previous, current = ({e["id"]: e for e in m["examples"] if e["behavior"] == key} for m in (old, new))
        same(key + ".examples", set(current), set(previous))
        for eid, e in current.items():
            for attr in ("before", "input", "expectedNextContext", "expectedResponse"):
                same(eid + "." + attr, e[attr], previous[eid][attr])
        evidence[key] = current

    examples = evidence["B02"]
    candidate = check_spec.load(ROOT / CASE["candidate"])
    for model in (old, new):
        check_spec.validate({**model, "examples": model["examples"] + [candidate]})
    examples[candidate["id"]] = candidate
    expected = {row["example"]: row for row in CASE["cases"]}
    count = sum(compare_step(pair, e, expected.get(eid, {})) for eid, e in examples.items())
    print(f"Comparing v{old['specification']['version']} -> v{new['specification']['version']}")
    print(f"B02 {len(examples)} steps matched, {count} common rule verdicts matched, "
          "including draft interpretation, reuse, coverage and conflict evidence")
    print("E07 reuses Q1, E17 creates Q3, X-B02-duplicate violates AR08 only")

    total = 0
    for mutation in CASE["mutations"]:
        models = deepcopy((old, new))
        if "rule" in mutation:
            for model in models:
                rule = next(r for r in model["rules"] if r["id"] == mutation["rule"])
                overrides = SCOPES["conditions"] if model["specification"].get("metamodelVersion") in ("0.6", "0.7") else {}
                rule["condition"] = overrides.get(mutation["id"], mutation["condition"])
        mutated = compile_pair(*models)
        for row in mutation["cases"]:
            example = deepcopy(examples[row["example"]])
            for state, identity in mutation.get("appendCopiesOfQ1", {}).items():
                accepted = example[state]["accepted"]
                accepted.append({**accepted[0], "identity": identity})
            if "appendCopiesOfQ1" in mutation:
                example["id"] = "X-B02-history"
                for model in models:
                    check_spec.validate({**model, "examples": model["examples"] + [example]})
            compare_step(mutated, example, row)
            total += 1
    print(f"B02 {total} mutation cases matched (gap, conflict, replace-history)")

    def observer(program):
        if program.state_rules:
            return lambda draft: draft_observations(program, draft)
        return program.functions(b02.integer_grams)["interpretDraft"]

    legacy, current = (observer(p) for p, _ in pair)
    for membership, text, grams, invalid in MIGRATION["drafts"]:
        draft = {"membership": membership, "weightText": text}
        result = current(draft)
        same(str(draft), result, legacy(draft))
        same(str(draft), result, {
            "draft": draft, "membershipValid": "membership" not in invalid,
            "weightValid": "weightText" not in invalid, "admissible": not invalid,
            "conditions": [] if invalid else [{"membership": membership, "weightG": grams}],
            "invalidFields": invalid,
        })
    print(f"{len(MIGRATION['drafts'])} independent draft expectations matched")

    # Partial observations are expression evidence, never complete YAML samples.
    for membership, text, expected_flag in MIGRATION["partialDrafts"]:
        draft = {"membership": evidence_value(membership), "weightText": evidence_value(text)}
        result = current(draft)
        same(str(draft), result, legacy(draft))
        same(str(draft) + ".admissible", result["admissible"], evidence_value(expected_flag))
        if expected_flag is False:
            same(str(draft) + ".conditions", result["conditions"], [])
    print(f"{len(MIGRATION['partialDrafts'])} partial draft interpretations matched")

    if pair[1][0].state_rules:
        compare_edits(old, new, evidence["B01"])
        review_scopes(pair, new, evidence, candidate)
        return

    edit = next(b for b in new["behaviors"] if b["id"] == "B01")
    rules = {r["id"]: r for r in new["rules"] if r["id"] in edit["ruleRefs"]}
    program, _, gaps = quote.compile_program(new, edit, rules)
    same("B01 capability gaps", gaps, [])
    for eid, e in evidence["B01"].items():
        functions = program.functions(b02.integer_grams)
        env = program.bind({"before": e["before"], "input": e["input"]}, functions)
        same(eid + ".beforeCheck", env["beforeCheck"], legacy(e["before"]["draft"]))
        same(eid + ".editedCheck", env["editedCheck"], legacy(e["expectedNextContext"]["draft"]))
    print(f"B01 {2 * len(evidence['B01'])} before/edited interpretations matched")


def compare_edits(old, new, examples):
    pair = []
    for model in (old, new):
        _, program, invs, gaps = b02.prepare(model, "B01")
        same("B01 capability gaps", gaps, [])
        pair.append((program, invs))
    total = 0
    for key, example in examples.items():
        previous, current = paired_steps(pair, example)
        same(key + ".conditions", current.applies, previous.applies)
        same(key + ".rules", current.results, previous.results)
        same(key + ".step", (current.verdict, previous.verdict), ("satisfied", "satisfied"))
        total += len(current.results)
    print(f"B01 {len(examples)} edits matched, {total} common rule verdicts matched")


def review_scopes(pair, model, evidence, candidate):
    migrated = bool(pair[0][0].state_rules)
    vectors = BINDINGS if migrated else SCOPES
    same("rule scopes version", model["specification"]["version"], vectors["version"])
    examples = {**evidence["B01"], **evidence["B02"]}
    for row in SCOPES["calls"]:
        key, reads, calls = row["example"], [], []
        example = examples[key]
        _, p, invs, gaps = b02.prepare(model, example["behavior"])
        same(key + ".gaps", gaps, [])
        step = b02.assess(example, p, invs, trace=reads, calls=calls)
        same(key + ".reads", len(reads), row["reads"])
        sites = row["sites"]
        if migrated:
            for old, new in BINDINGS["renames"][example["behavior"]].items():
                sites = [s.replace(".bindings." + old, ".bindings." + new) for s in sites]
        same(key + ".calls", [c["site"] for c in calls], sites)
        for call in calls:
            same(key + ".requires", (call["definition"], call["status"], call["outcome"]),
                 ("DD02", "proven", "verified"))
        for side in ("before", "expectedNextContext"):
            same(key + "." + side, step.states[side], {r: "satisfied" for r in SCOPES["stateRules"].values()})
        print(f"  {key}: {len(reads)} reads, DD02: {', '.join(sites) or 'not called'}")

    for row in SCOPES["sameOutcome"]:
        example = {**examples[row["before"]], "expectedNextContext": candidate["expectedNextContext"]}
        compare_step(pair, example, row)
        print(f"  same Q2 outcome after {row['before']}: {row['step']}")
    for row in SCOPES["afterEdit"]:
        context = examples["E03"]["expectedNextContext"]
        example = {**examples["E05"], "before": context, "expectedNextContext": {**context, "issues": row["issues"]}}
        compare_step(pair, example, row)
        print(f"  submit after E03 with issues={row['issues']}: {row['step']}")

    old_ids = {v: v if migrated else k for k, v in SCOPES["stateRules"].items()}
    for row in SCOPES["stateMutations"]:
        ex = deepcopy(examples[row["example"]])
        target = ex[row["side"]]
        for part in row["path"][:-1]:
            target = target[part]
        target[row["path"][-1]] = row["value"]
        check_spec.validate({**model, "examples": [ex]})
        for entry, rid in zip(pair, (old_ids[row["rule"]], row["rule"])):
            try:
                b02.assess(ex, *entry)
            except ValueError as exc:
                if any(s not in str(exc) for s in (row["side"], row["error"], rid)):
                    raise
            else:
                raise ValueError(f"{row['id']}: expected {row['error']} {rid}")
        print(f"  {row['id']}: {row['error']} {old_ids[row['rule']]} -> {row['rule']}")


def change_site(original, row):
    model = deepcopy(original)
    domain = model["domainModel"]
    defs = {d["id"]: d for d in domain["definitions"]}
    site, value = row["site"], row["change"]
    if site == "DD08":
        del defs[site]["fields"]
        defs[site]["expression"] = value
    elif site == "DD08.conditions":
        defs["DD08"]["fields"]["conditions"] = value
    elif site == "INV05":
        next(inv for inv in domain["invariants"] if inv["id"] == site)["expression"] = value
    elif site == "QuoteContext":
        domain["invariants"].append(dict(id="INVx", contextType=site, expression=value))
    elif site == "bindings.reusable":
        b = next(b for b in model["behaviors"] if b["id"] == "B02")
        b["bindings"]["reusable"]["expression"] = value
    else:
        defs[site]["expression"] = value
    return model


def review_records(model):
    vectors = CASE["derivedRecords"]
    examples = {e["id"]: e for e in model["examples"] if e["behavior"] == "B02"}
    candidate = check_spec.load(ROOT / CASE["candidate"])
    examples[candidate["id"]] = candidate
    for row in vectors["mutations"]:
        mutant = change_site(model, row)
        check_spec.validate(mutant)
        _, p, invs, gaps = b02.prepare(mutant)
        label = row["id"]
        if "static" in row:
            same(label, any(row["static"] in gap for gap in gaps), True)
        else:
            same(label + ".gaps", gaps, [])
        try:
            step = b02.assess(examples[row["example"]], p, invs)
        except ValueError as exc:
            if "error" not in row or row["error"] not in str(exc) or not re.search(row["detail"], str(exc)):
                raise
            print(f"  {label}: {exc}")
        else:
            same(label, step.verdict, row.get("step"))
            print(f"  {label}: {gaps[0]} (sample {step.verdict})")

    inputs = [{"membership": evidence_value(m), "weightText": evidence_value(t)}
              for m, t, *_ in MIGRATION["drafts"] + MIGRATION["partialDrafts"]]
    for row in vectors["equivalent"]:
        pair = compile_pair(model, change_site(model, row))
        for key, e in examples.items():
            a, b = (b02.assess(e, p, invs) for p, invs in pair)
            same(row["id"] + "." + key, b, a)
        for draft in inputs:
            a, b = (p.functions(b02.integer_grams)["interpretDraft"](draft) for p, _ in pair)
            same(row["id"] + "." + str(draft), b, a)
        print(f"  {row['id']}: {len(examples)} steps and {len(inputs) + len(examples)} draft interpretations matched")


def review_proofs(model):
    vectors = CASE["readProofs"]
    same("proof specification", model["specification"]["version"], vectors["version"])
    _, program, invs, gaps = b02.prepare(model)
    same("proof gaps", gaps, [])
    examples = {e["id"]: e for e in model["examples"]}
    for row in vectors["cases"]:
        key, trace = row["example"], []
        step = b02.assess(examples[key], program, invs, trace=trace)
        same(key + ".step", step.verdict, "satisfied")
        same(key + ".reads", len(trace), row["reads"])
        actual = []
        for read in trace:
            same(key + ".outcome", read["outcome"], "verified")
            for check in read["checks"]:
                same(key + ".subject", check["subject"], "beforeCheck")
                same(key + ".read", read["read"], "beforeCheck.conditions[1]")
                actual.append([read["site"], read["evidence"][0]["kind"],
                               check["invariant"], check["checkedAt"]])
        same(key + ".conditional", actual, row["conditional"])
        print(f"  {key}: {len(trace)} executed reads, {len(actual)} invariant checks used")


def discriminate(example, case):
    """Keep the accepted history, displayed submission and draft mutually consistent."""
    e = deepcopy(example)
    e["id"] += "-" + case.get("phase", case.get("membership", ""))
    for key in ("before", "expectedNextContext"):
        state = e[key]
        if "phase" in case:
            state["current"][0].update(phase=case["phase"], feeFen=[])
        if "membership" in case:
            state["draft"]["membership"] = case["membership"]
            for s in state["accepted"] + [q["submission"] for q in state["current"]]:
                s["conditions"]["membership"] = case["membership"]
    return e


def review_bindings(old, model):
    examples = {e["id"]: e for e in model["examples"]}
    candidate = check_spec.load(ROOT / CASE["candidate"])
    examples[candidate["id"]] = candidate

    def compile_scope(m, scope):
        check_spec.validate(m)
        _, p, invs, gaps = b02.prepare(m, scope)
        same(scope + ".gaps", gaps, [])
        return p, invs

    def behavior(m, scope):
        return next(b for b in m["behaviors"] if b["id"] == scope)

    for row in BINDINGS["mutations"]:
        scope, name = row["behavior"], row["binding"]
        mutant = deepcopy(model)
        local = behavior(mutant, scope)["bindings"][name]
        local["expression"] = local["expression"].replace("then ", "then " + row["insert"] + " and ", 1)
        previous, original, changed = (compile_scope(m, scope) for m in (old, model, mutant))
        for e in examples.values():
            if e["behavior"] == scope:
                a, b = (b02.assess(e, *p) for p in (original, changed))
                same(e["id"] + ".baseline", (a.applies, a.results), (b.applies, b.results))
        for case in row["cases"]:
            e = discriminate(examples[case["example"]], case)
            check_spec.validate({**model, "examples": [e]})
            prior, baseline = paired_steps((previous, original), e)
            same(e["id"] + ".old results", prior.results, baseline.results)
            same(e["id"] + ".old conditions", prior.applies, baseline.applies)
            for label, step in (("baseline", baseline), ("mutant", b02.assess(e, *changed))):
                same(e["id"] + "." + label, [k for k, v in step.results.items() if v == "violated"], case[label])
                same(e["id"] + ".step", step.verdict, "violated" if case[label] else "satisfied")
                if scope == "B02":
                    same(e["id"] + ".coverage", step.coverage, "covered")
            print(f"  {row['id']} {e['id']}: {case['baseline'] or 'satisfied'} -> {case['mutant'] or 'satisfied'}")

    mutant = deepcopy(model)
    b = behavior(mutant, "B02")
    name = "hasMatchingPendingQuote"
    guard = b["bindings"][name]
    guard["expression"] = guard["expression"].replace('before.current[1].phase = "Pending" and ', '')
    relaxed = compile_scope(mutant, "B02")
    drift = [e["id"] for e in model["examples"] if e["behavior"] == "B02"
             and b02.assess(e, *relaxed).results["AR08"] == "violated"]
    same("removed Pending", drift, BINDINGS["removePending"]["changed"])
    print(f"  removed Pending violates AR08: {', '.join(drift)}")

    # Factoring this condition changes both eager evaluation and three-valued logic.
    for group in ("bindings", "bindingSources"):
        b[group]["sameConditions"] = b[group].pop(name)
    b["bindings"]["currentPending"] = dict(resultType="Boolean", expression=(
        'if count(before.current) = 1 then before.current[1].phase = "Pending" else false'))
    b["bindingSources"]["currentPending"] = {"decisionRefs": ["D04"]}
    for rule in mutant["rules"]:
        if rule["id"] in b["ruleRefs"]:
            rule["condition"] = rule["condition"].replace(name, "(currentPending and sameConditions)")
    row = BINDINGS["hoist"]
    e = examples[row["example"]]
    partial = deepcopy(e)
    for side in ("before", "expectedNextContext"):
        partial[side]["draft"]["weightText"] = evidence_value(row["partialWeight"])
    for label, m in (("previous", old), ("baseline", model), ("mutant", mutant)):
        expected = "baseline" if label == "previous" else label
        entry = compile_scope(m, "B02")
        calls = []
        same(label + ".full", b02.assess(e, *entry, calls=calls).verdict, "satisfied")
        same(label + ".calls", len(calls), row[expected + "Calls"])
        partial_step = b02.assess(partial, *entry)
        same(label + ".partial", partial_step.verdict, "undecided")
        same(label + ".AR08", partial_step.results["AR08"], row[expected + "AR08"])
    print("  hoist E17: DD02 1 -> 2 calls, partial AR08 undecided -> not-applicable")

    row = BINDINGS["wrongDraft"]
    mutant = deepcopy(model)
    behavior(mutant, "B01")["bindings"]["draftOK"]["expression"] = "isDraftAdmissible(before.draft)"
    _, p, invs, gaps = b02.prepare(mutant, "B01")
    same("wrong draft", len(gaps), 1)
    if "unproven call" not in gaps[0] or row["requires"] not in gaps[0]:
        raise ValueError(gaps[0])
    calls = []
    try:
        b02.assess(examples[row["example"]], p, invs, calls=calls)
    except ValueError as exc:
        if "M06 DD02" not in str(exc) or "requires" not in str(exc):
            raise
        same("wrong draft proof", [c["outcome"] for c in calls], ["refuted"])
        print(f"  wrong draft {row['example']}: unproven, DD02.requires refuted")
    else:
        raise ValueError("wrong draft should refute DD02.requires")


def main():
    try:
        models = [check_spec.load(ROOT / ref["specification"])
                  for ref in (CASE, MIGRATION, CASE["derivedRecords"], CASE["readProofs"], SCOPES, BINDINGS)]
        for previous, current in zip(models, models[1:]):
            compare(previous, current)
        review_records(models[3])
        review_proofs(models[3])
        review_bindings(models[-2], models[-1])
    except (ValueError, OSError, yaml.YAMLError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
