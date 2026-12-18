"""Compile typed domain definitions using only their declarations and a closed primitive registry."""

from fractions import Fraction
from graphlib import CycleError, TopologicalSorter
import re

if __package__:
    from . import expressions as lang, record_invariants, semantics
    from .model_checks import Field, check_declarations, index, require
else:
    import expressions as lang
    import record_invariants
    import semantics
    from model_checks import Field, check_declarations, index, require


BUILTINS = {"count", "contains", "not"}


def identifier(name, location):
    require(re.fullmatch("[a-zA-Z_][a-zA-Z_0-9]*", name)
            and name not in lang.RESERVED | BUILTINS | {"self", "before", "input", "after"},
            f"M03 {location}", f"invalid or reserved name {name}")


def order(graph, location):
    try:
        return tuple(TopologicalSorter(graph).static_order())
    except CycleError as exc:
        raise ValueError(f"M06 {location}: cyclic dependency {' -> '.join(exc.args[1])}") from exc


def paths(tree):
    return (n.args[0] for n in tree.walk() if n.op == "path")


def calls(tree):
    return {n.args[0] for n in tree.walk() if n.op == "call"} - BUILTINS


def field_type(domain, text, location):
    return Field(text) if text == "Decimal" else domain.field(text, location)


class Definitions:
    def __init__(self, model, domain, primitive_types):
        self.domain = domain
        by_id = index(model["domainModel"].get("definitions", []), "M03 definitions")
        check_declarations(domain, by_id, index(model.get("decisions", []), "M03 decisions"))
        self.declarations = {d["name"]: d for d in by_id.values()}
        self.signatures, self.trees, self.fields, self.dependencies = {}, {}, {}, {}
        for name, decl in self.declarations.items():
            key = decl["id"]
            identifier(name, key)
            params = decl["parameters"]
            for p in params:
                identifier(p["name"], key)
            sig = lang.Signature(tuple(field_type(domain, p["type"], key) for p in params),
                                 field_type(domain, decl["resultType"], key))
            self.signatures[name] = sig
            if "primitive" in decl:
                code = decl["primitive"]
                require(code in primitive_types, f"M06 {key}", f"unregistered primitive {code}")
                require(sig == primitive_types[code], f"M03 {key}", f"wrong signature for {code}")

        current = model["specification"].get("metamodelVersion") in ("0.4", "0.5", "0.6", "0.7")
        self.read_mode = "collect" if current else "legacy"
        checker = lang.TypeCheck(domain, self.signatures, read_mode=self.read_mode)
        self.records = record_invariants.RecordInvariants(model, checker) if current else None
        bodies = {}
        for name, decl in self.declarations.items():
            bodies[name] = []
            key, sig = decl["id"], self.signatures[name]
            env = {p["name"]: t for p, t in zip(decl["parameters"], sig.parameters)}
            deps = self.dependencies[name] = set()
            facts = {}

            def compile_site(site, text, expected):
                require(site not in self.trees, "M03 definitions", f"ambiguous location {site}")
                tree = self.trees[site] = lang.parse(text, site)
                checker.check(tree, env, site, facts, expected=expected)
                bodies[name].append(tree)
                deps.update(calls(tree))
                return tree

            if "requires" in decl:
                precondition = compile_site(key + ".requires", decl["requires"], lang.BOOL)
                facts = lang.guarantees(precondition, checker.implications, "requires")
            if "expression" in decl:
                compile_site(key, decl["expression"], sig.result)
            if "fields" in decl:
                env["self"] = sig.result
                graph = {}
                for field, text in decl["fields"].items():
                    loc = key + "." + field
                    target = domain.field(domain.views[sig.result.name][field], loc)
                    tree = compile_site(loc, text, target)
                    require("self" not in paths(tree), f"M06 {loc}", "whole constructor reads itself")
                    graph[field] = {p.split(".")[1].split("[")[0] for p in paths(tree) if p.startswith("self.")}
                self.fields[name] = order(graph, key)
        self.gaps = checker.unsupported
        self.blocked = set()
        if self.records:
            self._link_validation(bodies)
        else:
            order(self.dependencies, "definitions")

    def _link_validation(self, bodies):
        """Edges point to prerequisites, including checks with no explicit function call."""
        graph = {}
        blocked = set()
        sources = {**bodies, **{site: [tree] for site, tree in self.records.sites.items()}}
        for name, trees in sources.items():
            edges = graph[name] = set()
            types = []
            if name in self.signatures:
                sig = self.signatures[name]
                types.extend((*sig.parameters, sig.result))
            for tree in trees:
                edges.update(calls(tree))
                types.extend(n.type for n in tree.walk() if n.op == "record")
                if any(p["status"] == "unproven" for p in lang.read_proofs(tree)):
                    blocked.add(name)
            for typ in types:
                edges.update(node.site for node in self.records.reachable(typ.name))
        for name in order(graph, "definitions and invariants"):
            if graph[name] & blocked:
                blocked.add(name)
        self.blocked = blocked
        self.records.publish(blocked)

    def eligible(self, tree):
        return not (calls(tree) & self.blocked or
                    any(p["status"] == "unproven" for p in lang.read_proofs(tree)))

    def scope(self, ids, location):
        selected = {name for name, d in self.declarations.items() if d["id"] in ids}
        for name in selected:
            missing = self.dependencies[name] - selected
            require(not missing, f"M06 {location}.{name}", f"out-of-scope definitions {sorted(missing)}")
        if self.records:
            for site, tree in self.records.sites.items():
                missing = calls(tree) - selected
                require(not missing, f"M06 {location}.{site}", f"out-of-scope definitions {sorted(missing)}")
        checker = lang.TypeCheck(self.domain, {name: self.signatures[name] for name in selected},
                                 read_mode=self.read_mode)
        checker.unsupported.extend(self.gaps)
        return checker

    def singleton_facts(self, binding, tree):
        if self.records:
            return self.records.implications(binding, tree.type)
        # Compatibility for v0.7, which had no record invariants.
        facts = {}
        if tree.op != "call" or tree.args[0] not in self.fields:
            return facts
        name = tree.args[0]
        for field in self.fields[name]:
            rhs = self.trees[self.declarations[name]["id"] + "." + field]
            if rhs.op != "call" or rhs.args[0] not in self.declarations:
                continue
            callee = self.declarations[rhs.args[0]]
            body = self.trees[callee["id"]] if "expression" in callee else None
            if body and body.op == "if" and body.args[1].op == "list" and len(body.args[1].args) == 1:
                for param, arg in zip(callee["parameters"], rhs.args[1:]):
                    if lang.truth_predicate(body.args[0]).is_path(param["name"]) and arg.op == "path" and arg.args[0].startswith("self."):
                        flag = binding + arg.args[0][4:]
                        facts.setdefault(flag, {})[binding + "." + field] = ({"kind": "legacy-definition", "site": callee["id"]},)
        return facts

    def functions(self, primitives):
        functions = record_invariants.Evaluation(self.records) if self.records else {}

        def implementation(name, decl):
            key = decl["id"]
            params = [p["name"] for p in decl["parameters"]]

            def invoke(*args, proof=None):
                require(len(args) == len(params), f"M03 {key}", "wrong arity")
                env = dict(zip(params, args))
                if self.records:
                    for param, arg, typ in zip(decl["parameters"], args, self.signatures[name].parameters):
                        loc = key + ".parameters." + param["name"]
                        self.check_value(param["type"], arg, loc)
                        self.records.check(typ, arg, loc, functions)

                def read(site):
                    return lang.evaluate(self.trees[site], env, functions)

                if "requires" in decl:
                    allowed = read(key + ".requires")
                    if proof and functions.calls is not None:
                        outcome = ("undecided" if isinstance(allowed, semantics.Unknown)
                                   else "verified" if allowed is True else "refuted")
                        functions.calls.append({**proof, "example": functions.example, "outcome": outcome})
                    if isinstance(allowed, semantics.Unknown):
                        return allowed
                    where = f" at {proof['site']} {proof['span']}" if proof else ""
                    require(allowed is True, f"M06 {key}{where}", "outside declared domain (requires)")
                if "fields" in decl:
                    value = env["self"] = {}
                    for field in self.fields[name]:
                        value[field] = read(key + "." + field)
                elif "primitive" in decl:
                    for arg in args:
                        if isinstance(arg, semantics.Unknown):
                            return arg
                    try:
                        value = primitives[decl["primitive"]](*args)
                    except ValueError as exc:
                        raise ValueError(f"M06 {key} primitive contract: {exc}") from exc
                else:
                    value = read(key)
                # Both declarative forms share one result boundary.
                self.check_value(decl["resultType"], value, key)
                if self.records:
                    self.records.check(self.signatures[name].result, value, key, functions)
                return value
            return lang.Interpreted(invoke)

        for name, decl in self.declarations.items():
            functions[name] = implementation(name, decl)
        return functions

    def check_value(self, text, value, location):
        if isinstance(value, semantics.Unknown):
            return
        if text == "Decimal":
            require(isinstance(value, Fraction), f"M06 {location}", "expected exact Decimal")
            return
        try:
            self.domain.record({"result": text}, {"result": value}, location, unknown=semantics.Unknown)
        except ValueError as exc:
            raise ValueError(f"M06 {location} result outside {text}: {exc}") from exc
