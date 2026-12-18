"""Read the v0.6 surface forms into the language 0.1 AST. No policy evaluation here."""

if __package__:
    from . import expressions as lang
else:
    import expressions as lang


class LegacyParser(lang.Parser):
    def reference(self, start):
        if self.token == "DraftInterpretation":
            self.take()
            self.take("of")
            return self.node(start, "call", "interpretDraft", self.reference(self.start))
        if self.token == "list":
            self.take()
            self.take("contains")
            self.take("(")
            return self.node(start, "call", "contains", *self.sequence(")"))
        # The old unique-identity invariant uses an implicit filter variable.
        if self.token == "accepted" and [t[0] for t in self.lexemes[self.pos+1:self.pos+3]] == ["[", "identity"]:
            self.take()
            source = self.node(start, "path", "accepted")
            self.take("[")
            predicate = self.expression()
            self.take("]")
            for part in predicate.walk():
                if part.is_path("identity"):
                    part.args = ("item.identity",)
            return self.node(start, "filter", "item", source, predicate)
        return super().reference(start)


def parse(text, location="expression"):
    return LegacyParser(text, location).parse()


def normalize_definition(node, key):
    """v0.6 DD02 gives units and the validated membership conversion in prose."""
    if key == "DD02":
        for record in list(node.walk()):
            if record.op != "record":
                continue
            fields = list(record.args)
            for i in range(0, len(fields), 2):
                function = {"membership": "membershipTier", "weightG": "grams"}.get(fields[i])
                value = fields[i+1]
                if function:
                    fields[i+1] = lang.Node("call", (function, value), value.start, value.end)
            record.args = tuple(fields)
    return node


equal = lang.equal
evaluate = lang.evaluate
