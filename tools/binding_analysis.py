"""Static review of typed behavior expressions. Never execute the expanded display trees."""

from dataclasses import replace
import re

if __package__:
    from . import domain_definitions as dd, expressions as lang
else:
    import domain_definitions as dd
    import expressions as lang


def validate_sources(behavior, program):
    """Compare direct AST calls only, including calls in branches not taken by examples."""
    for name, tree in program.bindings.items():
        source = behavior.get("bindingSources", {}).get(name, {})
        declared = set(source.get("definitionRefs", []))
        actual = {program.definitions.declarations[f]["id"] for f in dd.calls(tree)}
        if declared != actual:
            raise ValueError(f"M06 {behavior['id']}.bindingSources.{name}.definitionRefs: "
                             f"missing {sorted(actual - declared)}, extra {sorted(declared - actual)}")


def expand(tree, bindings):
    """Bindings are in dependency order. Retain named roots for field/index projections."""
    if tree.op == "path":
        return bindings.get(tree.args[0], tree)
    return replace(tree, args=tuple(expand(a, bindings) if isinstance(a, lang.Node) else a
                                    for a in tree.args))


def literal_tests(tree):
    """Surface comparisons for human review, including ordinary field selectors and counts."""
    for node in tree.walk():
        if node.op not in ("=", "!=", "<", ">", "<=", ">="):
            continue
        if not any(a.op in ("int", "text", "bool") for a in node.args):
            continue
        count = any(a.op == "call" and a.args[0] == "count" for a in node.args)
        yield {"site": node.site, "span": [node.start, node.end],
               "kind": "cardinality" if count else "value", "expression": lang.render(node)}


def review(model, program, *, rule=None, binding=None):
    if not program.definitions:
        raise ValueError("binding review requires declared domain definitions")
    scope = program.behavior
    behavior = next(b for b in model["behaviors"] if b["id"] == scope)
    sources = behavior.get("bindingSources", {})
    examples = [e for e in model.get("examples", []) if e["behavior"] == scope]
    declarations = program.definitions.declarations
    rule_specs = {r["id"]: r for r in model["rules"]}
    bindings, rules, expanded = {}, {}, {}

    def dependencies(tree, local=True):
        # The type checker forbids a quantifier from shadowing a visible binding.
        roots = {re.split(r"[.\[]", p, maxsplit=1)[0] for p in dd.paths(tree)} if local else set()
        direct = roots & bindings.keys()
        indirect = set()
        functions = dd.calls(tree)
        definitions = {declarations[f]["id"] for f in functions}
        reachable = set()
        todo = list(functions)
        while todo:
            name = todo.pop()
            if declarations[name]["id"] not in reachable:
                reachable.add(declarations[name]["id"])
                todo.extend(program.definitions.dependencies[name])
        for name in direct:
            refs = bindings[name]["dependencies"]
            indirect.update(refs["bindings"])
            reachable.update(refs["definitions"])
        return {"directBindings": sorted(direct), "bindings": sorted(direct | indirect),
                "directDefinitions": sorted(definitions), "definitions": sorted(reachable)}

    def focused(ids):
        return [e["id"] for e in examples if ids.intersection(e.get("focusRules", []))]

    for name, tree in program.bindings.items():
        expanded[name] = expand(tree, expanded)
        bindings[name] = {"expression": tree.source, "expandedExpression": lang.render(expanded[name]),
                          "source": sources.get(name, {}), "dependencies": dependencies(tree),
                          "literalTests": list(literal_tests(tree)), "affectedRules": {}}

    def add_rule(key, pair, local):
        condition, constraint = pair
        row = rules[key] = {
            "kind": "behavior" if local else "state",
            "decisionRefs": rule_specs[key].get("decisionRefs", []),
            "condition": condition.source, "constraint": constraint.source,
            "expandedCondition": lang.render(expand(condition, expanded) if local else condition),
            "focusExamples": focused({key}), "dependencies": {}}
        for role, tree in zip(("condition", "constraint"), pair):
            refs = row["dependencies"][role] = dependencies(tree, local)
            for name in refs["bindings"]:
                via = [other for other in refs["directBindings"]
                       if name in bindings[other]["dependencies"]["bindings"]]
                impacts = bindings[name]["affectedRules"].setdefault(key, {})
                impacts[role] = {"direct": name in refs["directBindings"], "via": via}

    for key, pair in program.rules.items():
        add_rule(key, pair, True)
    for state in program.state_rules.values():
        for key, pair in state.items():
            add_rule(key, pair, False)

    for name, row in bindings.items():
        ids = set(row["affectedRules"])
        row["focusExamples"] = focused(ids)
        decisions = set(row["source"].get("decisionRefs", []))
        # Decisions are provenance. Lack of overlap is a review signal, never a logical error.
        notes = row["reviewNotes"] = []
        if ids and not decisions:
            notes.append({"kind": "missing-decision"})
        if program.bindings[name].type != lang.BOOL:
            continue
        if ids and any(test["kind"] == "value" for test in row["literalTests"]):
            notes.append({"kind": "review-literal-comparison"})
        for key in sorted(ids):
            if (decisions and rules[key]["decisionRefs"] and row["literalTests"]
                    and decisions.isdisjoint(rules[key]["decisionRefs"])):
                notes.append({"kind": "check-decision-source", "rule": key})

    if binding is not None:
        if binding not in bindings:
            raise ValueError(f"unknown {scope} binding {binding}")
        rules = {k: rules[k] for k in bindings[binding]["affectedRules"]}
    if rule is not None:
        if rule not in rules:
            raise ValueError(f"unknown {scope} rule {rule}")
        rules = {rule: rules[rule]}
    dependencies_used = [refs for row in rules.values() for refs in row["dependencies"].values()]
    if binding is not None or rule is not None:
        used = {name for refs in dependencies_used for name in refs["bindings"]}
        if binding is not None:
            used.update([binding, *bindings[binding]["dependencies"]["bindings"]])
        bindings = {name: row for name, row in bindings.items() if name in used}
    dependencies_used.extend(row["dependencies"] for row in bindings.values())
    defs = {key for refs in dependencies_used for key in refs["definitions"]}
    definitions = {d["id"]: {"name": f, "decisionRefs": d.get("decisionRefs", []),
                             "directDefinitions": sorted(declarations[g]["id"]
                                                         for g in program.definitions.dependencies[f])}
                   for f, d in declarations.items() if d["id"] in defs}
    decisions = {key for row in [*rules.values(), *definitions.values(),
                                 *(b["source"] for b in bindings.values())]
                 for key in row.get("decisionRefs", [])}
    return {"behavior": scope, "candidateExamples": [e["id"] for e in examples],
            "bindings": bindings, "rules": rules, "definitions": definitions,
            "decisions": {d["id"]: d for d in model.get("decisions", []) if d["id"] in decisions}}
