"""Behavior Specification Expression Language 0.6. See expression-language/README.md."""

from collections.abc import Callable
from dataclasses import asdict, dataclass
import json
import operator
import re

if __package__:
    from . import semantics as sem
    from .model_checks import Field
else:
    import semantics as sem
    from model_checks import Field


VERSION = "0.6"
LANGUAGE = "behavior-expressions/" + VERSION
BOOL, TEXT, COUNT = Field("Boolean"), Field("RawText"), Field("Count")
EMPTY = Field("[]", 0, 0)
TOKEN = re.compile(r'"(?:\\.|[^"\\])*"|[A-Za-z_][A-Za-z_0-9]*|[0-9]+|<=|>=|!=|\S')
PRECEDENCE = {"or": 1, "and": 2, "=": 3, "!=": 3, "<=": 3, ">=": 3, "<": 3, ">": 3,
              "+": 4, "-": 4, "*": 5}
RESERVED = {"if", "then", "else", "every", "some", "filter", "in", "satisfies",
            "and", "or", "true", "false", "null"}


@dataclass
class Node:
    op: str
    args: tuple
    start: int
    end: int
    type: Field | None = None
    requires: tuple = ()
    source: str = ""
    unordered_indices: tuple = ()
    site: str = ""
    proofs: tuple = ()
    precondition: dict | None = None

    def walk(self):
        yield self
        for arg in self.args:
            if isinstance(arg, Node):
                yield from arg.walk()

    def export(self):
        return {"op": self.op, "args": [a.export() if isinstance(a, Node) else a for a in self.args],
                "span": [self.start, self.end], "type": asdict(self.type) if self.type else None,
                "requires": list(self.requires)}

    def is_path(self, name):
        return self.op == "path" and self.args == (name,)


class Parser:
    def __init__(self, text, location):
        self.location = location
        self.text = text
        self.lexemes = list(TOKEN.finditer(text))
        self.length = len(text)
        self.pos = 0

    @property
    def token(self):
        return self.lexemes[self.pos][0] if self.pos < len(self.lexemes) else None

    @property
    def start(self):
        return self.lexemes[self.pos].start() if self.token is not None else self.length

    def error(self, message):
        raise ValueError(f"M03 {self.location} at {self.start}: {message}")

    def take(self, expected=None):
        value = self.token
        if value is None or expected is not None and value != expected:
            self.error(f"expected {expected or 'expression'}, got {value!r}")
        self.pos += 1
        return value

    def name(self):
        if not self.token or not self.token.isidentifier() or self.token in RESERVED:
            self.error("expected identifier")
        return self.take()

    def node(self, start, op, *args):
        return Node(op, args, start, self.lexemes[self.pos - 1].end())

    def sequence(self, end, *, record=False):
        args = []
        if self.token != end:
            while True:
                if record:
                    key = self.name()
                    if key in args[::2]:
                        self.error(f"duplicate field {key}")
                    args.append(key)
                    self.take(":")
                args.append(self.expression())
                if self.token != ",":
                    break
                self.take()
        self.take(end)
        return args

    def reference(self, start):
        name = self.name()
        if self.token == "(":
            self.take()
            return self.node(start, "call", name, *self.sequence(")"))
        while self.token in (".", "["):
            if self.take() == ".":
                name += "." + self.name()
            else:
                if not self.token or not self.token.isdecimal() or int(self.token) < 1:
                    self.error("expected positive index")
                name += "[" + self.take() + "]"
                self.take("]")
                if self.token == "[":
                    self.error("nested collection indexing is outside v0.6")
        return self.node(start, "path", name)

    def expression(self, minimum=0):
        start, token = self.start, self.token
        if token == "if":
            self.take()
            condition = self.expression()
            self.take("then")
            yes = self.expression()
            self.take("else")
            node = self.node(start, "if", condition, yes, self.expression())
        elif token in ("every", "some", "filter"):
            self.take()
            var = self.name()
            self.take("in")
            source = self.expression()
            self.take("satisfies")
            node = self.node(start, token, var, source, self.expression())
        elif token == "(":
            self.take()
            node = self.expression()
            self.take(")")
        elif token in ("[", "{"):
            self.take()
            record = token == "{"
            items = self.sequence("}" if record else "]", record=record)
            node = self.node(start, "record" if record else "list", *items)
        elif token in ("true", "false"):
            node = self.node(start, "bool", self.take() == "true")
        elif token and token.isdecimal():
            node = self.node(start, "int", int(self.take()))
        elif token and token.startswith('"'):
            try:
                value = json.loads(self.take())
            except json.JSONDecodeError:
                self.error("invalid string literal")
            node = self.node(start, "text", value)
        else:
            node = self.reference(start)
        compared = False
        while PRECEDENCE.get(self.token, -1) >= minimum:
            prec = PRECEDENCE[self.token]
            if prec == 3 and compared:
                self.error("chained comparison")
            compared = prec == 3
            op = self.take()
            node = self.node(start, op, node, self.expression(prec + 1))
        return node

    def parse(self):
        tree = self.expression()
        if self.token is not None:
            self.error(f"unexpected {self.token!r}")
        tree.source = self.text
        return tree


def parse(text, location="expression"):
    return Parser(text, location).parse()


def count_of(node, path):
    return node.op == "call" and node.args[0] == "count" and node.args[1].is_path(path)


def truth_predicate(node):
    """p and (p = true) have the same true branch, including under partial evidence."""
    while node.op == "=":
        a, b = node.args
        if b.op == "bool" and b.args[0]:
            node = a
        elif a.op == "bool" and a.args[0]:
            node = b
        else:
            break
    return node


def read_proofs(tree):
    return [proof for node in tree.walk() for proof in node.proofs]


def call_proofs(tree):
    return [node.precondition for node in tree.walk() if node.precondition]


def combine_facts(*sources):
    """Choose one sufficient derivation per collection. Prefer a direct local count."""
    def cost(chain):
        return (any(e["kind"] == "invariant" for e in chain), len(chain))

    result = {}
    for source in sources:
        for path, chain in source.items():
            if path not in result or cost(chain) < cost(result[path]):
                result[path] = chain
    return result


def guarantees(node, implications, origin="branch-condition"):
    """Carry the selected proof, including the source expression, through true branches."""
    if any(p["status"] == "unproven" for p in read_proofs(node)):
        return {}
    evidence = {"kind": origin, "site": node.site, "span": [node.start, node.end],
                "expression": render(node)}
    node = truth_predicate(node)
    if node.op == "and":
        return combine_facts(*(guarantees(a, implications, origin) for a in node.args))
    if node.op == "path":
        return {path: (evidence, *chain)
                for path, chain in implications.get(node.args[0], {}).items()}
    if node.op == "if" and node.args[2].op == "bool" and not node.args[2].args[0]:
        return combine_facts(*(guarantees(a, implications, origin) for a in node.args[:2]))
    if node.op == "=":
        for left, right in (node.args, node.args[::-1]):
            if (left.op == "call" and left.args[0] == "count" and left.args[1].op == "path"
                    and right.op == "int" and right.args[0] == 1):
                return {left.args[1].args[0]: (evidence,)}
    return {}


def describe(t):
    if t.minimum is None:
        return t.name
    maximum = t.maximum if t.maximum is not None else "*"
    return f"{t.name}[{t.minimum}..{maximum}]"


@dataclass(frozen=True)
class Signature:
    parameters: tuple
    result: Field


def fits(actual, expected):
    if actual == expected:
        return True
    return (actual.minimum is not None and expected.minimum is not None
            and actual.name == expected.name and actual.unordered == expected.unordered
            and actual.minimum >= expected.minimum and (expected.maximum is None or
            actual.maximum is not None and actual.maximum <= expected.maximum))


class TypeCheck:
    def __init__(self, domain, signatures=None, *, allow_extensions=False, read_mode="strict"):
        self.domain = domain
        self.signatures = {"not": Signature((BOOL,), BOOL), **(signatures or {})}
        self.implications = {}
        self.unsupported = []
        self.allow_extensions = allow_extensions
        self.read_mode = read_mode

    def check(self, node, env, location, facts=None, expected=BOOL):
        self.location = location
        self.unguarded = []
        result = self.infer(node, env, facts or {}, expected)
        for name, obligation in self.unguarded:
            if self.read_mode == "legacy":
                raise ValueError(f"M06 {location}: unguarded index in {name}")
            gap = f"{location}: unproven read {name}, need {obligation}"
            if self.read_mode != "collect":
                raise ValueError(f"undecided: {gap}")
            self.unsupported.append(gap)
        return result

    def error(self, node, message):
        raise ValueError(f"M03 {self.location}: {message} at [{node.start},{node.end})")

    def path(self, node, env, facts):
        name = node.args[0]
        field, prefix, required, unordered, proofs = None, "", [], [], []
        for depth, part in enumerate(name.split(".")):
            key, _, index = part.partition("[")
            prefix += ("." if prefix else "") + key
            if field is None:
                field = env.get(key)
            else:
                if field.minimum is not None:
                    self.error(node, f"expected scalar record at {prefix}")
                text = self.domain.views.get(field.name, {}).get(key)
                field = self.domain.field(text, self.location) if text else None
            if field is None:
                self.error(node, f"unresolved name {prefix}")
            if index:
                pos = int(index[:-1])
                if field.minimum is None or field.maximum is not None and pos > field.maximum:
                    self.error(node, f"invalid index in {name}")
                if field.unordered:
                    unordered.append(depth)
                if pos <= field.minimum and not field.unordered:
                    requirement = f">= {pos}"
                    evidence = [{"kind": "declared-cardinality", "path": prefix, "minimum": field.minimum}]
                elif pos == 1 and prefix in facts:
                    required.append(prefix)
                    requirement = "= 1"
                    evidence = list(facts[prefix])
                else:
                    requirement = "= 1" if field.unordered or field.maximum == 1 else f">= {pos}"
                    self.unguarded.append((name, f"count({prefix}) {requirement}"))
                    evidence = []
                obligations = [{"subject": e["subject"], "invariant": e["invariant"]}
                               for e in evidence if e["kind"] == "invariant"]
                status = "conditionally-proven" if obligations else "proven" if evidence else "unproven"
                proofs.append({"site": self.location, "span": [node.start, node.end], "read": name,
                               "collection": prefix, "index": pos, "status": status,
                               "required": f"count({prefix}) {requirement}", "evidence": evidence,
                               "runtimeObligations": obligations})
                prefix += "[" + index
                field = Field(field.name)
        node.proofs = tuple(proofs)
        node.requires = tuple(required)
        node.unordered_indices = tuple(unordered)
        return field

    def common(self, left, right):
        a, b = left.type, right.type
        if a is None or b is None:
            return None
        if a == EMPTY or b == EMPTY:
            target = b if a == EMPTY else a
            if target.minimum is not None:
                empty = left if a == EMPTY else right
                empty.type = Field(target.name, 0, 0, unordered=target.unordered)
                return Field(target.name, 0, target.maximum, unordered=target.unordered)
        for node, target in [(left, b), (right, a)]:
            if node.op == "text" and target.minimum is None:
                if self.domain.values.get(target.name, {}).get("kind") == "enum":
                    node.type = self.literal(node, target)
                    return target
        if (a.name, a.minimum is None, a.unordered) != (b.name, b.minimum is None, b.unordered):
            self.error(right, f"incompatible {describe(a)} and {describe(b)}")
        if a.minimum is None:
            return a
        hi = None if None in (a.maximum, b.maximum) else max(a.maximum, b.maximum)
        return Field(a.name, min(a.minimum, b.minimum), hi, unordered=a.unordered)

    def literal(self, node, expected):
        if expected and expected.minimum is None:
            spec = self.domain.values.get(expected.name, {})
            if spec.get("kind") == "enum":
                if node.args[0] not in spec["values"]:
                    self.error(node, f"invalid {expected.name} literal {node.args[0]!r}")
                return expected
        return TEXT

    def infer(self, node, env, facts, expected=None):
        node.site = self.location
        node.type = self._infer(node, env, facts, expected)
        if expected and node.type and not fits(node.type, expected):
            self.error(node, f"expected {describe(expected)}, got {describe(node.type)}")
        return node.type

    def _infer(self, node, env, facts, expected):
        op, args = node.op, node.args
        if op == "path":
            return self.path(node, env, facts)
        if op == "text":
            return self.literal(node, expected)
        if op == "bool":
            return BOOL
        if op == "int":
            return COUNT
        if op == "record":
            fields = self.domain.views.get(expected.name) if expected else None
            if not fields or expected.minimum is not None or set(args[::2]) != set(fields):
                self.error(node, "record requires a matching declared record type and all fields")
            for key, value in zip(args[::2], args[1::2]):
                self.infer(value, env, facts, self.domain.field(fields[key], key))
            return expected
        if op == "list":
            item = Field(expected.name) if expected and expected.minimum is not None else None
            if not args and not item:
                return EMPTY
            for value in args:
                actual = self.infer(value, env, facts, item)
                if actual and actual.minimum is not None:
                    self.error(value, "nested collections are outside v0.6")
                item = item or actual
            return Field(item.name, len(args), len(args)) if item else None
        if op in ("and", "or"):
            for arg in args:
                self.infer(arg, env, facts, BOOL)
            return BOOL
        if op == "if":
            condition, yes, no = args
            self.infer(condition, env, facts, BOOL)
            # Preserve a contextual record/list type, but compare both scalar branches.
            hint = None
            if expected and (expected.minimum is not None or expected.name in self.domain.views
                             or self.domain.values.get(expected.name, {}).get("kind") == "enum"):
                hint = expected
            self.infer(yes, env, combine_facts(guarantees(condition, self.implications), facts), hint)
            self.infer(no, env, facts, hint)
            return self.common(yes, no)
        if op in ("every", "some", "filter"):
            var, source, predicate = args
            items = self.infer(source, env, facts)
            if var in env:
                self.error(node, f"ambiguous name {var}")
            if items is None:
                return None
            if items.minimum is None:
                self.error(source, f"{op} expects a collection")
            self.infer(predicate, {**env, var: Field(items.name)}, facts, BOOL)
            if op == "filter":
                return Field(items.name, 0, items.maximum, unordered=items.unordered)
            return BOOL
        if op == "call":
            name, *params = args
            if name in ("count", "contains"):
                if len(params) != (1 if name == "count" else 2):
                    self.error(node, f"wrong arity for {name}")
                items = self.infer(params[0], env, facts)
                if items and items.minimum is None:
                    self.error(node, f"{name} expects a collection, got {items.name}")
                if name == "count":
                    return COUNT
                self.infer(params[1], env, facts, Field(items.name) if items and items != EMPTY else None)
                return BOOL
            sig = self.signatures.get(name)
            if not sig:
                if not self.allow_extensions:
                    self.error(node, f"undeclared function {name}")
                for arg in params:
                    self.infer(arg, env, facts)
                self.unsupported.append(f"{self.location}: unsupported-expression {name}()")
                return None
            if len(params) != len(sig.parameters):
                self.error(node, f"wrong arity for {name}")
            for param, typ in zip(params, sig.parameters):
                self.infer(param, env, facts, typ)
            return sig.result
        left, right = args
        a = self.infer(left, env, facts)
        b = self.infer(right, env, facts)
        if op in ("*", ">", "<", ">=", "<=") and {a, b} == {COUNT, Field("Decimal")}:
            return Field("Decimal") if op == "*" else BOOL
        common = self.common(left, right)
        if common and op not in ("=", "!="):
            if common not in (COUNT, Field("Decimal")) and (common.minimum is not None or
                    self.domain.values.get(common.name, {}).get("kind") != "integer" or op == "*"):
                self.error(node, f"{op} requires compatible numeric values")
        return common if op in ("+", "-", "*") else BOOL


def equal(left, right):
    """An unknown field is not equal to itself. A proven difference is decisive."""
    if isinstance(left, sem.Unknown):
        return left
    if isinstance(right, sem.Unknown):
        return right
    if isinstance(left, dict):
        return left.keys() == right.keys() and sem.combine(
            (equal(v, right[k]) for k, v in left.items()), every=True)
    if isinstance(left, list):
        return len(left) == len(right) and sem.combine(
            (equal(a, b) for a, b in zip(left, right)), every=True)
    return left == right


OPERATIONS = {"=": equal, "!=": lambda a, b: sem.negate(equal(a, b)), "+": operator.add,
              "-": operator.sub, "*": operator.mul, "<=": operator.le, ">=": operator.ge,
              "<": operator.lt, ">": operator.gt}


@dataclass(frozen=True)
class Interpreted:
    """An expression body can use partial evidence. Host primitives require known arguments."""
    body: Callable

    def __call__(self, *args):
        return self.body(*args)


def evaluate(node, env, functions=None):
    """Only supplied pure functions are callable. No host-language name resolution."""
    op, args = node.op, node.args

    def read(part, scope=env):
        return evaluate(part, scope, functions)

    if op == "path":
        value = env
        proofs = iter(node.proofs)
        for depth, part in enumerate(args[0].split(".")):
            key, _, index = part.partition("[")
            value = value[key]
            if index and node.proofs:
                proof = next(proofs)
                if hasattr(functions, "read"):
                    missing = functions.read(proof, env, value, depth in node.unordered_indices)
                    if missing is not None:
                        return missing
                elif proof["runtimeObligations"]:
                    return sem.Unknown(f"{proof['site']}: no validation evidence for {proof['read']}")
            if isinstance(value, sem.Unknown):
                return value
            if index:
                pos = int(index[:-1])
                if not 1 <= pos <= len(value) or depth in node.unordered_indices and len(value) != 1:
                    raise ValueError(f"M06 undefined index in {args[0]} (observed count={len(value)})")
                value = value[pos - 1]
                if isinstance(value, sem.Unknown):
                    return value
        return value
    if op in ("bool", "int", "text"):
        return args[0]
    if op == "list":
        return [read(a) for a in args]
    if op == "record":
        value = {key: read(part) for key, part in zip(args[::2], args[1::2])}
        if node.type and hasattr(functions, "literal"):
            functions.literal(node, value)
        return value
    if op in ("and", "or"):
        return sem.combine((read(a) for a in args), every=op == "and")
    if op == "if":
        return sem.choose(read(args[0]), lambda: read(args[1]), lambda: read(args[2]))
    if op in ("every", "some", "filter"):
        name, source, predicate = args
        values = read(source)
        if isinstance(values, sem.Unknown):
            return values
        results = (read(predicate, {**env, name: x}) for x in values)
        if op != "filter":
            return sem.combine(results, every=op == "every")
        selected = []
        for item, keep in zip(values, results):
            if isinstance(sem.truth(keep), sem.Unknown):
                return keep
            if keep:
                selected.append(item)
        return selected
    values = [read(arg) for arg in (args[1:] if op == "call" else args)]
    if op == "call" and functions and isinstance(functions.get(args[0]), Interpreted):
        if node.precondition:
            return functions[args[0]].body(*values, proof=node.precondition)
        return functions[args[0]](*values)
    for value in values:
        if isinstance(value, sem.Unknown):
            return value
    if op == "call":
        name = args[0]
        if name == "not":
            return sem.negate(values[0])
        if name == "count":
            return len(values[0])
        if name == "contains":
            return sem.combine((equal(item, values[1]) for item in values[0]), every=False)
        if functions and name in functions:
            return functions[name](*values)
        return sem.Unknown(f"unsupported-expression {name}()")
    return OPERATIONS[op](*values)


def reads_after(node):
    return any(n.op == "path" and n.args[0].split(".")[0] == "after" for n in node.walk())


def render(node):
    """Canonical, fully grouped syntax for transferring an expression, without annotations."""
    op, args = node.op, node.args
    if op == "path":
        return args[0]
    if op in ("text", "bool", "int"):
        return json.dumps(args[0], ensure_ascii=False)
    if op == "call":
        return args[0] + "(" + ", ".join(render(a) for a in args[1:]) + ")"
    if op == "list":
        return "[" + ", ".join(render(a) for a in args) + "]"
    if op == "record":
        return "{" + ", ".join(k + ": " + render(v) for k, v in zip(args[::2], args[1::2])) + "}"
    if op in ("every", "some", "filter"):
        return f"({op} {args[0]} in {render(args[1])} satisfies {render(args[2])})"
    if op == "if":
        return f"(if {render(args[0])} then {render(args[1])} else {render(args[2])})"
    return f"({render(args[0])} {op} {render(args[1])})"
