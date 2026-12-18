"""Conservative evidence for calls of partial definitions. Always recheck at execution."""

from dataclasses import replace
import re

if __package__:
    from . import expressions as lang
else:
    import expressions as lang


def source(kind, node):
    return {"kind": kind, "site": node.site, "span": [node.start, node.end],
            "expression": lang.render(node)}


def substitute(node, arguments):
    """Instantiate formal paths once. Decline substitutions that could capture names."""
    if node.op in ("some", "every", "filter"):
        return None
    if node.op == "path":
        path = node.args[0]
        root = re.split(r"[.\[]", path, maxsplit=1)[0]
        if root not in arguments:
            return node
        arg = arguments[root]
        if root == path:
            return arg
        if arg.op != "path":
            return None
        return replace(node, args=(arg.args[0] + path[len(root):],))
    args = tuple(substitute(a, arguments) if isinstance(a, lang.Node) else a for a in node.args)
    return None if any(a is None for a in args) else replace(node, args=args)


def expand(node, bindings, evidence):
    """Unfold Boolean aliases only. A record argument retains its identity and projections."""
    if node.op == "path" and node.type == lang.BOOL and node.args[0] in bindings:
        target = bindings[node.args[0]]
        edge = source("binding", target)
        if edge not in evidence:
            evidence.append(edge)
        return expand(target, bindings, evidence)
    return replace(node, args=tuple(expand(a, bindings, evidence) if isinstance(a, lang.Node) else a
                                    for a in node.args))


def guards(node, kind):
    if any(p["status"] == "unproven" for p in lang.read_proofs(node)):
        return
    yield node, kind
    predicate = lang.truth_predicate(node)
    if predicate.op == "and":
        for part in predicate.args:
            yield from guards(part, kind)


def prove(program, gaps):
    definitions = program.definitions
    # Indexed by the actual AST, not by rule-id spelling or a shared path name.
    initial = {}
    local = set(map(id, program.bindings.values()))
    for rules in (program.rules, *program.state_rules.values()):
        for condition, constraint in rules.values():
            initial[id(constraint)] = list(guards(condition, "rule-condition"))
            if rules is program.rules:
                local.update((id(condition), id(constraint)))
    for declaration in definitions.declarations.values():
        if "requires" in declaration:
            key = declaration["id"]
            sites = [key] if "expression" in declaration else [key + "." + k for k in declaration.get("fields", {})]
            for site in sites:
                initial[id(definitions.trees[site])] = list(guards(definitions.trees[key + ".requires"], "requires"))

    def visit(node, facts, bindings):
        if node.op == "if":
            condition, yes, no = node.args
            visit(condition, facts, bindings)
            visit(yes, [*guards(condition, "branch-condition"), *facts], bindings)
            visit(no, facts, bindings)
            return
        for arg in node.args:
            if isinstance(arg, lang.Node):
                visit(arg, facts, bindings)
        if node.op != "call":
            return
        decl = definitions.declarations.get(node.args[0], {})
        if "requires" not in decl:
            return
        params = {p["name"]: a for p, a in zip(decl["parameters"], node.args[1:])}
        pre = definitions.trees[decl["id"] + ".requires"]
        instantiated = substitute(pre, params)
        required = lang.render(instantiated or pre)
        evidence = []
        if instantiated is not None:
            target = lang.render(lang.truth_predicate(instantiated))
            if target == "true":
                evidence = [source("literal", pre)]
            for guard, kind in facts:
                chain = [source(kind, guard)]
                if lang.render(lang.truth_predicate(expand(guard, bindings, chain))) == target:
                    evidence = chain
                    break
        node.precondition = {"site": node.site, "span": [node.start, node.end], "call": lang.render(node),
                             "definition": decl["id"], "required": required, "evidence": evidence,
                             "status": "proven" if evidence else "unproven"}
        if not evidence:
            gaps.append(f"{node.site}: unproven call {lang.render(node)}, need {required}")

    for tree in program.trees.values():
        visit(tree, initial.get(id(tree), []), program.bindings if id(tree) in local else {})
