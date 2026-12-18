"""Record-local predicates checked at typed value boundaries (metamodel 0.5 and later)."""

if __package__:
    from . import expressions as lang, semantics
    from .model_checks import Field, require
else:
    import expressions as lang
    import semantics
    from model_checks import Field, require


class Evaluation(dict):
    """A function environment and diagnostics for a single evaluation, never shared across steps."""

    def __init__(self, records):
        super().__init__()
        self.records = records
        self.pending = []
        self.example = None
        self.trace = None
        self.calls = None
        self.instances = {}

    def remember(self, record, name, key, result, path):
        # Retain the actual object, so two equal records and recycled ids never share evidence.
        token = (id(record), name)
        if token not in self.instances:
            self.instances[token] = (record, len(self.instances) + 1, {})
        self.instances[token][2][key] = (result, path)

    def literal(self, node, value):
        try:
            self.records.domain.scalar(node.type.name, value, node.site, unknown=semantics.Unknown)
        except ValueError as exc:
            raise ValueError(f"M06 record {node.site} [{node.start},{node.end}): {exc}") from exc
        try:
            self.records.check(node.type, value, node.site, self)
        except ValueError as exc:
            raise ValueError(f"{exc} at [{node.start},{node.end})") from exc

    def read(self, proof, env, collection, unordered):
        """Discharge exactly the obligations selected for this occurrence, on this step."""
        checks = []
        missing = None
        for obligation in proof["runtimeObligations"]:
            key = obligation["invariant"]
            subject = env[obligation["subject"]]
            name = self.records.types[key]
            entry = self.instances.get((id(subject), name))
            result, source = entry[2].get(key, (None, None)) if entry else (None, None)
            check = {**obligation, "instance": f"{name}#{entry[1]}" if entry else None,
                     "checkedAt": source, "status": "verified" if result is True else "undecided"}
            if result is not True:
                reason = result.reason if isinstance(result, semantics.Unknown) else "no validation evidence"
                missing = semantics.Unknown(f"{obligation['subject']}.{key}: {reason}")
                check["reason"] = reason
            checks.append(check)
        size = None if isinstance(collection, semantics.Unknown) else len(collection)
        if missing is not None or size is None:
            status = "undecided"
        elif proof["index"] > size or unordered and size != 1:
            status = "refuted"
        else:
            status = "observed" if proof["status"] == "unproven" else "verified"
        if self.trace is not None:
            self.trace.append({**proof, "example": self.example, "observedCount": size,
                               "outcome": status, "checks": checks})
        return missing


class RecordInvariants:
    def __init__(self, model, checker):
        self.domain = checker.domain
        self.by_type = {}
        self.types = {}
        self.sites = {}
        self.guards = {}
        for item in model["domainModel"].get("invariants", []):
            name, key = item["contextType"], item["id"]
            site = "invariants." + key
            env = {k: self.domain.field(t, site) for k, t in self.domain.views[name].items()}
            node = lang.parse(item["expression"], site)
            # No binding or assumption from the invariant being checked is available here.
            checker.check(node, env, site)
            self.sites[site] = node
            self.types[key] = name
            self.by_type.setdefault(name, {})[key] = node

    def publish(self, blocked):
        """Invariant bodies never consume their own or a sibling's conditional facts."""
        for name, items in self.by_type.items():
            for key, node in sorted(items.items()):
                if node.site not in blocked:
                    self._guards(name, key, node)

    def _guards(self, name, key, node):
        """A checked equivalence lets a true flag justify a singleton read on that record."""
        if node.op == "and":
            for arg in node.args:
                self._guards(name, key, arg)
        if node.op != "=":
            return
        for flag, predicate in (node.args, node.args[::-1]):
            flag = lang.truth_predicate(flag)
            if flag.op == "path" and flag.type == lang.BOOL:
                for path in lang.guarantees(predicate, {}):
                    self.guards.setdefault(name, []).append((flag.args[0], path, key, node))

    def implications(self, binding, typ):
        facts = {}
        if typ.minimum is None:
            for flag, path, key, node in self.guards.get(typ.name, []):
                when, target = binding + "." + flag, binding + "." + path
                source = {"kind": "invariant", "invariant": key, "subject": binding, "when": when,
                          "site": node.site, "span": [node.start, node.end], "expression": lang.render(node),
                          "guarantee": f"count({target}) = 1"}
                facts.setdefault(when, {}).setdefault(target, (source,))
        return facts

    def reachable(self, name):
        """Include nested record/list results when checking for implicit invariant recursion."""
        todo, seen = [name], set()
        while todo:
            current = todo.pop()
            if current in seen or current not in self.domain.views:
                continue
            seen.add(current)
            yield from self.by_type.get(current, {}).values()
            for text in self.domain.views[current].values():
                todo.append(self.domain.field(text.split(" when ")[0], current).name)

    def results(self, typ, value, path, functions, *, include_root=True):
        if typ.name not in self.domain.views:
            return
        if isinstance(value, semantics.Unknown):
            if any(self.reachable(typ.name)):
                yield path, value
            return
        if typ.minimum is not None:
            for i, item in enumerate(value, 1):
                yield from self.results(Field(typ.name), item, f"{path}[{i}]", functions)
            return
        for field, text in self.domain.views[typ.name].items():
            child = self.domain.field(text.split(" when ")[0], path)
            yield from self.results(child, value[field], f"{path}.{field}", functions)
        if include_root:
            for key, tree in self.by_type.get(typ.name, {}).items():
                result = lang.evaluate(tree, value, functions)
                functions.remember(value, typ.name, key, result, path)
                yield f"{path}.{key}", result

    def check(self, typ, value, location, functions):
        failures, pending = [], []
        for key, result in self.results(typ, value, location, functions):
            if isinstance(result, semantics.Unknown):
                pending.append(f"{key} undecided {result.reason}")
            elif result is False:
                failures.append(f"{key} false")
        require(not failures, "M06 derived invariant", ", ".join(failures + pending))
        functions.pending.extend(pending)
