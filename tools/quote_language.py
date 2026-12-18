"""Bridge from the versioned baggage example to typed expression trees."""

from dataclasses import dataclass, field
from decimal import Decimal
from fractions import Fraction
from functools import lru_cache
import json
from pathlib import Path
import re

if __package__:
    from . import binding_analysis, call_preconditions
    from . import b02_expressions as legacy, domain_definitions as dd, expressions as lang, semantics
    from .model_checks import Domain, Field, context_types, legacy_quote, require, state_rules
else:
    import binding_analysis
    import call_preconditions
    import b02_expressions as legacy
    import domain_definitions as dd
    import expressions as lang
    import semantics
    from model_checks import Domain, Field, context_types, legacy_quote, require, state_rules


ROOT = Path(__file__).resolve().parents[1] / "examples/baggage-quote"


@lru_cache(maxsize=1)
def legacy_profile():
    return json.loads((ROOT / "review/expression-profile.json").read_text(encoding="utf-8"))


def weight_text(text, pattern):
    # Only the finite decimal-format family used by the example. Never run an
    # arbitrary regular expression supplied by a specification.
    match = re.fullmatch(r"\^\[0-9\]\+\(\[\.\]\[0-9\]\{1,([1-9])\}\)\?\$", pattern)
    if not match:
        return semantics.Unknown("unsupported-expression matches pattern")
    return re.fullmatch(r"[0-9]+(?:\.[0-9]{1," + match[1] + "})?", text) is not None


def exact_decimal(text, grouping, separator):
    if (grouping, separator) != (" ", "."):
        return semantics.Unknown("unsupported-expression number separators")
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", text):
        raise ValueError("M06 number requires a decimal text")
    return Fraction(Decimal(text))


def definition_expressions(model, behavior):
    for item in model["domainModel"].get("definitions", []):
        if item["id"] in behavior.get("domainDefinitions", []):
            if "expression" in item:
                yield item["id"], item["expression"]
            if "requires" in item:
                yield item["id"] + ".requires", item["requires"]
            for name, text in item.get("fields", {}).items():
                yield item["id"] + "." + name, text


def source_expressions(model, behavior, *, include_definitions=True):
    """Inventory by use site, including shared rules and context invariants."""
    if include_definitions:
        yield from definition_expressions(model, behavior)
    for name, value in behavior.get("bindings", {}).items():
        yield f"bindings.{name}", value["expression"] if isinstance(value, dict) else value
    states = state_rules(model, behavior)
    for rule in model["rules"]:
        if rule["id"] in behavior["ruleRefs"] or rule["id"] in states:
            for field in ("condition", "constraint"):
                yield f"{rule['id']}.{field}", rule[field]
    yield from invariant_expressions(model)


def invariant_expressions(model):
    for i, text in enumerate(model["domainModel"]["structuralViews"].get("constraints", [])):
        yield f"constraints[{i}]", text
    for item in model["domainModel"].get("invariants", []):
        if item["contextType"] != "QuoteContext" and model["specification"].get("metamodelVersion") not in ("0.4", "0.5", "0.6", "0.7"):
            raise ValueError(f"B02 undecided: unsupported invariant scope {item['contextType']}")
        yield "invariants." + item["id"], item["expression"]


def signatures(domain):
    def field(text):
        return Field(text) if text == "Decimal" else domain.field(text, "function signature")
    result = {}
    for name, decl in legacy_profile()["functions"].items():
        params = decl["parameters"]
        if len({p["name"] for p in params}) != len(params):
            raise ValueError(f"M03 {name}: duplicate parameter")
        if len(decl.keys() & {"primitive", "fields", "definition"}) != 1:
            raise ValueError(f"M03 {name}: expected a unique implementation source")
        result[name] = lang.Signature(tuple(field(p["type"]) for p in params), field(decl["result"]))
    return result


@dataclass
class Program:
    trees: dict
    rules: dict
    bindings: dict
    derivations: dict
    domain: Domain
    definitions: dd.Definitions | None = None
    binding_types: dict | None = None
    state_rules: dict = field(default_factory=dict)
    contexts: tuple = ("QuoteContext", "QuoteContext")
    behavior: str = "B02"

    def bind(self, env, functions):
        if self.definitions and self.definitions.records and "input" in env:
            # An external input can itself contain records even if no binding reads them.
            path = (functions.example + "." if functions.example else "") + "input"
            self.domain.scalar("StepInput", env["input"], path, unknown=semantics.Unknown)
            results = self.definitions.records.results(Field("StepInput"), env["input"], path, functions)
            for location, result in results:
                require(result is not False, "M03 " + location, "invalid precondition invariant")
                if isinstance(result, semantics.Unknown):
                    functions.pending.append(f"{location} undecided {result.reason}")
        for key, binding in self.bindings.items():
            env[key] = lang.evaluate(binding, env, functions)
            if self.definitions and self.definitions.records:
                location = "bindings." + key
                self.definitions.check_value(self.binding_types[key], env[key], location)
                # A direct call was already checked on return. Literal and conditional
                # bindings must meet the same obligations before a later binding reads them.
                if binding.op != "call":
                    self.definitions.records.check(binding.type, env[key], location, functions)
        return env

    def functions(self, grams):
        def tier(value):
            return self.domain.scalar("MembershipTier", value, "DD02 membership")

        impl = {"weightTextPattern": weight_text, "exactDecimal": exact_decimal,
                "checkedTier": tier, "positiveIntegerGrams": grams}
        if self.definitions is not None:
            return self.definitions.functions(impl)

        legacy_functions = legacy_profile()["functions"]
        primitives = {name: impl[decl["primitive"]] for name, decl in legacy_functions.items() if "primitive" in decl}

        def interpret(draft):
            check = {"draft": draft}
            for field, (var, rhs) in self.derivations.items():
                check[field] = lang.evaluate(rhs, {var: check}, primitives)
            return check

        def equivalent(a, b):
            decl = legacy_functions["equivalentConditions"]
            env = {p["name"]: value for p, value in zip(decl["parameters"], (a, b))}
            return lang.evaluate(self.trees[decl["definition"]], env, primitives)

        return {**primitives, "interpretDraft": interpret, "equivalentConditions": equivalent}


def derive_fields(trees, checker, types):
    """Only directed, unique field equations authorize construction. No general equation solving."""
    fields = legacy_profile()["functions"]["interpretDraft"]["fields"]
    derived = {}
    available = {"draft"}
    for entry in fields:
        field, ref = entry["name"], entry["source"]
        if field in available:
            raise ValueError(f"M06 duplicate definition for {field}")
        if entry["kind"] == "definition":
            require(ref in trees, f"M06 {field}", f"missing definition {ref}")
            eq, var = trees[ref], "check"
            scope = {var: types["beforeCheck"]}
        else:
            require(entry["kind"] == "rule", f"M06 {field}", "untyped legacy source")
            condition = trees.get(ref + ".condition")
            predicate = trees.get(ref + ".constraint")
            if (not condition or condition.op != "bool" or not condition.args[0] or not predicate
                    or predicate.op != "every" or not predicate.args[1].is_path("checks")):
                raise ValueError(f"M06 {ref} requires an unconditional equation for every check")
            var, _, eq = predicate.args
            scope = {var: types["beforeCheck"]}
        if eq.op != "=" or not eq.args[0].is_path(var + "." + field):
            raise ValueError(f"M06 {ref}: expected defining equation for {field}")
        lhs, rhs = eq.args
        for part in rhs.walk():
            if part.op == "path":
                root, _, path = part.args[0].partition(".")
                if root != var or path.split(".")[0].split("[")[0] not in available:
                    raise ValueError(f"M06 {ref}: cyclic or unavailable dependency {part.args[0]}")
            if part.op == "call" and part.args[0] in ("interpretDraft", "equivalentConditions"):
                raise ValueError(f"M06 {ref}: recursive or unavailable function")
        if entry["kind"] == "definition":
            # Use the declared type of the destination to type record/list literals.
            typ = checker.check(lhs, scope, ref, expected=None)
            checker.check(rhs, scope, ref, expected=typ)
            eq.type = lang.BOOL
        derived[field] = (var, rhs)
        available.add(field)
    if available != checker.domain.views[types["beforeCheck"].name].keys():
        raise ValueError("M06 incomplete DraftInterpretation constructor")
    return derived


def compile_legacy(model, behavior, rules):
    domain = Domain(model["domainModel"])
    old = model["specification"]["expressionLanguage"] == "FEEL-candidate-profile"
    checker = lang.TypeCheck(domain, signatures(domain), allow_extensions=old, read_mode="legacy")
    types = {k: domain.field(v, k) for k, v in legacy_profile()["bindingTypes"].items()}
    if sorted(legacy_profile()["bindingOrder"]) != sorted(types):
        raise ValueError("M06 invalid binding order")
    trees = {}
    for key, text in source_expressions(model, behavior):
        if key in trees:
            raise ValueError(f"M03 ambiguous expression location {key}")
        tree = (legacy.parse if old else lang.parse)(text, "B02." + key)
        trees[key] = legacy.normalize_definition(tree, key) if old else tree
    for key in ("DD01", "DD02", "DD03", "DD04"):
        if key not in trees:
            raise ValueError(f"M06 B02 missing {key}")
    derivations = derive_fields(trees, checker, types)
    dd04 = trees[legacy_profile()["functions"]["equivalentConditions"]["definition"]]
    if any(n.op == "call" and n.args[0] in ("equivalentConditions", "interpretDraft") for n in dd04.walk()):
        raise ValueError("M06 DD04 recursive or unavailable function")
    params = legacy_profile()["functions"]["equivalentConditions"]["parameters"]
    checker.check(dd04, {p["name"]: domain.field(p["type"], "DD04") for p in params}, "DD04")

    domain.values = dict(domain.values)
    domain.values["SubmitEvent"] = {"kind": "enum", "values": [behavior["signature"]["input"]["event"]]}
    domain.views["SubmitInput"] = {"event": "SubmitEvent"}
    domain.types.update(("SubmitInput", "SubmitEvent"))
    env = {"before": Field("QuoteContext"), "after": Field("QuoteContext"), "input": Field("SubmitInput")}
    bindings = {}
    for key in legacy_profile()["bindingOrder"]:
        typ = types[key]
        loc = "bindings." + key
        node = trees[loc]
        decl = behavior["bindings"][key]
        if isinstance(decl, dict) and domain.field(decl["resultType"], loc) != typ:
            raise ValueError(f"M03 B02.{loc}.resultType: expected {lang.describe(typ)}, got {decl['resultType']}")
        if lang.reads_after(node):
            raise ValueError(f"M06 {loc}: outcome-dependent submit binding")
        checker.check(node, env, "B02." + loc, expected=typ)
        if old and key == "reusable":
            # In this legacy binding only, DD04 defines the comparison of conditions.
            for part in node.walk():
                if part.op == "=" and all(a.type == Field("QuoteConditions") for a in part.args):
                    part.op, part.args = "call", ("equivalentConditions", *part.args)
            checker.check(node, env, "B02." + loc, expected=typ)
        if key == "beforeCheck":
            # Trace the proof to the actual constructor and DD02, not just a field name.
            checks = bindings["checks"]
            singleton = checks.op == "list" and len(checks.args) == 1
            from_draft = (singleton and checks.args[0].op == "call"
                          and checks.args[0].args[0] == "interpretDraft" and node.is_path("checks[1]"))
            _, conditions = derivations["conditions"]
            if (from_draft and conditions.op == "if" and conditions.args[0].is_path("check.admissible")
                    and conditions.args[1].op == "list" and len(conditions.args[1].args) == 1):
                checker.implications["beforeCheck.admissible"] = {
                    "beforeCheck.conditions": ({"kind": "legacy-definition", "site": "DD02"},)}
        env[key] = typ
        bindings[key] = node
        checker.implications[key] = lang.guarantees(node, checker.implications, "binding")

    return finish(model, behavior, rules, trees, checker, env, bindings, derivations)


def finish(model, behavior, rules, trees, checker, env, bindings, derivations, definitions=None):
    domain = checker.domain
    scope = behavior["id"]
    def compile_rule(key, types, location, typer):
        condition, constraint = (trees[f"{key}.{field}"] for field in ("condition", "constraint"))
        typer.check(condition, types, f"{location}.{key}.condition")
        facts = lang.guarantees(condition, typer.implications, "rule-condition")
        typer.check(constraint, types, f"{location}.{key}.constraint", facts)
        return condition, constraint

    compiled = {key: compile_rule(key, env, scope, checker) for key in rules}
    states = {}
    for key, rule in state_rules(model, behavior).items():
        name = rule["contextType"]
        # A state predicate sees just its own fields and global pure definitions.
        # No step-local names or facts from a binding or another rule.
        local = lang.TypeCheck(domain, definitions.signatures, read_mode=definitions.read_mode)
        types = {k: domain.field(v, k) for k, v in domain.views[name].items()}
        states.setdefault(name, {})[key] = compile_rule(key, types, name, local)
        checker.unsupported.extend(local.unsupported)
    invs = {}
    before, after = context_types(behavior)
    context = {k: domain.field(v, k) for k, v in domain.views[before].items()}
    for key, _ in invariant_expressions(model):
        name = key.removeprefix("invariants.")
        typed = definitions and definitions.records and key in definitions.records.sites
        if typed and name not in definitions.records.by_type.get(before, {}):
            continue
        if name in invs:
            raise ValueError(f"M03 duplicate invariant {name}")
        if not typed:
            checker.check(trees[key], context, f"QuoteContext.{name}")
        invs[name] = trees[key]
    for key, tree in trees.items():
        if tree.type is None and key in behavior.get("domainDefinitions", []):
            checker.unsupported.append(f"{key}: unsupported definition")
    types = {k: behavior["bindings"][k]["resultType"] for k in bindings} if definitions else None
    program = Program(trees, compiled, bindings, derivations, domain, definitions, types,
                      states, (before, after), scope)
    if model["specification"].get("metamodelVersion") == "0.7":
        binding_analysis.validate_sources(behavior, program)
    if model["specification"].get("metamodelVersion") in ("0.6", "0.7"):
        call_preconditions.prove(program, checker.unsupported)
    return program, invs, checker.unsupported


# Signatures of the four host implementations. Their public names come from the model.
PRIMITIVE_TYPES = {
    "weightTextPattern": lang.Signature((lang.TEXT, lang.TEXT), lang.BOOL),
    "exactDecimal": lang.Signature((lang.TEXT, lang.TEXT, lang.TEXT), Field("Decimal")),
    "checkedTier": lang.Signature((lang.TEXT,), Field("MembershipTier")),
    "positiveIntegerGrams": lang.Signature((Field("Decimal"),), Field("WeightG")),
}


def compile_program(model, behavior, rules):
    if legacy_quote(model["specification"]):
        return compile_legacy(model, behavior, rules)
    domain = Domain(model["domainModel"])
    definitions = dd.Definitions(model, domain, PRIMITIVE_TYPES)
    scope = behavior["id"]
    checker = definitions.scope(behavior.get("domainDefinitions", []), scope)
    trees = {key: definitions.trees[key] for key, _ in definition_expressions(model, behavior)}
    for key, text in source_expressions(model, behavior, include_definitions=False):
        require(key not in trees, "M03", f"ambiguous expression location {key}")
        if definitions.records and key in definitions.records.sites:
            trees[key] = definitions.records.sites[key]
        else:
            trees[key] = lang.parse(text, scope + "." + key)

    inputs = dict(behavior["signature"]["input"])
    if "event" in inputs and inputs["event"] not in domain.types:
        domain.values = {**domain.values, "SubmitEvent": {"kind": "enum", "values": [inputs["event"]]}}
        inputs["event"] = "SubmitEvent"
        domain.types.add("SubmitEvent")
    domain.views["StepInput"] = inputs
    domain.types.add("StepInput")
    before, after = context_types(behavior)
    env = {"before": Field(before), "after": Field(after), "input": Field("StepInput")}
    decls = behavior.get("bindings", {})
    graph = {}
    for key, decl in decls.items():
        dd.identifier(key, scope)
        require(isinstance(decl, dict), f"M03 {scope}.{key}", "expected typed binding")
        node = trees["bindings." + key]
        roots = {p.split(".")[0].split("[")[0] for p in dd.paths(node)}
        graph[key] = roots & decls.keys()
    bindings, blocked = {}, set()
    for key in dd.order(graph, scope + ".bindings"):
        loc = "bindings." + key
        node = trees[loc]
        typ = domain.field(decls[key]["resultType"], loc)
        require(not lang.reads_after(node), f"M06 {scope}.{loc}", "outcome-dependent binding")
        checker.check(node, env, scope + "." + loc, expected=typ)
        if graph[key] & blocked or not definitions.eligible(node):
            blocked.add(key)
        else:
            checker.implications.update(definitions.singleton_facts(key, node))
            checker.implications[key] = lang.guarantees(node, checker.implications, "binding")
        env[key] = typ
        bindings[key] = node
    return finish(model, behavior, rules, trees, checker, env, bindings, {}, definitions)
