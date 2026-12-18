"""Metamodel 0.5: check value boundaries, acyclic validation and per-read evidence."""

from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
import json
import unittest
from unittest.mock import patch

from tools import baggage_b02 as b02, check_expressions as cli, check_spec, compare_b02 as replay
from tools import expressions as lang, quote_language as quote, semantics


BAD = ("{draft: before.draft, membershipValid: true, weightValid: true, admissible: true,"
       " conditions: [], invalidFields: []}")
COPY = ("{draft: draft, membershipValid: membershipValid, weightValid: weightValid,"
        " admissible: admissible, conditions: conditions, invalidFields: invalidFields}")


def invariant(key, expression):
    return dict(id=key, contextType="DraftInterpretation", expression=expression)


class ProofTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = check_spec.load(replay.ROOT / replay.CASE["readProofs"]["specification"])
        cls.previous = check_spec.load(replay.ROOT / replay.CASE["derivedRecords"]["specification"])

    def setUp(self):
        self.m = deepcopy(self.source)
        self.domain = self.m["domainModel"]
        self.invs = self.domain["invariants"]
        self.inv = next(i for i in self.invs if i["id"] == "INV05")
        self.fields = next(d["fields"] for d in self.domain["definitions"] if d["id"] == "DD08")
        self.behaviors = {b["id"]: b for b in self.m["behaviors"]}
        self.reuse = self.behaviors["B02"]["bindings"]["reusable"]
        self.e = {e["id"]: e for e in self.m["examples"]}

    def helper(self, typ="DraftInterpretation", expression="x.admissible", **kwargs):
        self.domain["definitions"].append(dict(id="DD11", name="readFlag", resultType="Boolean",
                                               parameters=[dict(name="x", type=typ)],
                                               expression=expression, **kwargs))
        for b in self.m["behaviors"]:
            b["domainDefinitions"].append("DD11")

    def compile(self, *, gaps=False):
        check_spec.validate(self.m)
        _, program, invs, issues = b02.prepare(self.m)
        if not gaps:
            self.assertEqual(issues, [])
        return program, invs, issues

    def edit(self):
        edit = self.behaviors["B01"]
        rules = {r["id"]: r for r in self.m["rules"] if r["id"] in edit["ruleRefs"]}
        return quote.compile_program(self.m, edit, rules)

    def run_step(self, eid="E07", *, gaps=False):
        p, invs, _ = self.compile(gaps=gaps)
        trace = []
        return b02.assess(self.e[eid], p, invs, trace=trace), trace

    def report(self, *args, status=0):
        with patch.object(check_spec, "load", return_value=self.m), \
                patch("sys.argv", ["check_expressions", "model", *args]), redirect_stdout(StringIO()) as out:
            self.assertEqual(cli.main(), status)
        return json.loads(out.getvalue())

    def test_business_evidence_and_execution_vectors(self):
        for attr in ("domainModel", "behaviors", "rules", "examples"):
            self.assertEqual(self.m[attr], self.previous[attr])
        with redirect_stdout(StringIO()) as out:
            replay.compare(self.previous, self.m)
            replay.review_proofs(self.m)
        self.assertIn("120 common rule verdicts matched", out.getvalue())
        self.assertIn("E17: 5 executed reads", out.getvalue())

    def test_argument_literal_is_checked_even_when_callee_returns_boolean(self):
        self.helper()
        self.reuse["expression"] = "readFlag(" + BAD + ")"
        with self.assertRaisesRegex(ValueError, r"M06 derived invariant.*B02.bindings.reusable.INV05 false"):
            self.run_step()
        self.reuse["expression"] = "if false then readFlag(" + BAD + ") else readFlag(beforeCheck)"
        self.assertTrue(self.run_step()[0].reusable)

    def test_inline_literal_also_checked_by_standard_function(self):
        self.reuse["expression"] = "contains([beforeCheck], " + BAD + ")"
        with self.assertRaisesRegex(ValueError, r"M06 derived invariant.*B02.bindings.reusable.INV05 false"):
            self.run_step()

    def test_host_argument_validated_before_requires_and_body(self):
        self.helper(requires="false")
        f = self.compile()[0].functions(b02.integer_grams)
        bad = f["interpretDraft"](self.e["E07"]["before"]["draft"])
        bad["conditions"] = []
        with self.assertRaisesRegex(ValueError, r"M06 .*DD11.parameters.x.INV05 false"):
            f["readFlag"](bad)
        bad.pop("admissible")
        with self.assertRaisesRegex(ValueError, "M06 DD11.parameters.x.*missing"):
            f["readFlag"](bad)

    def test_nested_collection_argument_and_input_validated_without_field_access(self):
        self.domain["structuralViews"]["Envelope"] = {"items": "DraftInterpretation[1..1]"}
        self.helper("Envelope", "true")
        f = self.compile()[0].functions(b02.integer_grams)
        bad = f["interpretDraft"](self.e["E07"]["before"]["draft"])
        bad["conditions"] = []
        envelope = {"items": [bad]}
        with self.assertRaisesRegex(ValueError, r"DD11.parameters.x.items\[1\].INV05"):
            f["readFlag"](envelope)
        self.behaviors["B01"]["signature"]["input"]["env"] = "Envelope"
        p, _, gaps = self.edit()
        self.assertEqual(gaps, [])
        e = self.e["E03"]
        with self.assertRaisesRegex(ValueError, r"M03 input.env.items\[1\].INV05"):
            p.bind({"before": e["before"], "input": {**e["input"], "env": envelope}},
                   p.functions(b02.integer_grams))

    def test_inline_reconstruction_cycle_even_in_unselected_branch(self):
        self.helper()
        self.invs.append(invariant("INV06", "if false then readFlag(" + COPY + ") else true"))
        with self.assertRaisesRegex(ValueError, "M06 .*cyclic dependency.*invariants.INV06"):
            self.compile()

    def test_inline_cycle_without_a_domain_function(self):
        self.domain["structuralViews"]["DraftInterpretation"]["parents"] = "DraftInterpretation[0..1]"
        self.fields["parents"] = "[]"
        self.compile()  # A reference in the type alone does not force recursive validation.
        copy = COPY[:-1] + ", parents: []}"
        self.invs.append(invariant("INV06", "contains(parents, " + copy + ")"))
        with self.assertRaisesRegex(ValueError, "M06 .*invariants.INV06 -> invariants.INV06"):
            self.compile()

    def test_nested_argument_cycle_through_requires(self):
        self.domain["structuralViews"]["Envelope"] = {"items": "DraftInterpretation[1..1]"}
        self.helper("Envelope", "true")
        self.domain["definitions"].append(dict(id="DD12", name="indirect", resultType="Boolean",
            parameters=[dict(name="draft", type="QuoteDraft")], expression="true",
            requires="readFlag({items: [" + BAD.replace("before.draft", "draft") + "]})"))
        for b in self.m["behaviors"]:
            b["domainDefinitions"].append("DD12")
        self.invs.append(invariant("INV06", "indirect(draft)"))
        with self.assertRaisesRegex(ValueError, "M06 .*cyclic dependency.*invariants.INV06"):
            self.compile()

    def test_invariant_cannot_supply_its_own_missing_proof(self):
        self.inv["expression"] += " and (if admissible then conditions[1].weightG = conditions[1].weightG else true)"
        p, _, gaps = self.compile(gaps=True)
        for site in ("invariants.INV05", "B02.bindings.reusable", "B02.AR10.constraint"):
            self.assertTrue(any(site + ": unproven read" in g for g in gaps), gaps)
        self.assertFalse(cli.record_guards(p, p.trees["bindings.reusable"]))
        self.inv["expression"] = self.inv["expression"].replace("if admissible", "if count(conditions) = 1")
        self.compile()

    def test_siblings_cannot_prove_each_other_in_either_order(self):
        self.domain["structuralViews"]["DraftInterpretation"]["ready"] = "Boolean"
        self.fields["ready"] = "self.admissible"
        tail = " then conditions[1].membership = conditions[1].membership else true)"
        self.inv["expression"] += " and (if ready" + tail
        self.invs.append(invariant("INV06", "ready = (count(conditions) = 1) and (if admissible" + tail))
        for _ in range(2):
            self.invs.reverse()
            p, _, gaps = self.compile(gaps=True)
            for key in ("INV05", "INV06"):
                self.assertTrue(any("invariants." + key + ": unproven read" in g for g in gaps))
            self.assertFalse(p.definitions.records.guards.get("DraftInterpretation"))

    def test_unproven_helper_also_blocks_publication(self):
        self.helper("QuoteConditions[0..1]", 'x[1].membership = "Gold"')
        self.inv["expression"] += " and readFlag(conditions)"
        p, _, gaps = self.compile(gaps=True)
        self.assertTrue(any("DD11: unproven read" in g for g in gaps))
        self.assertIn("invariants.INV05", p.definitions.blocked)
        self.assertFalse(cli.record_guards(p, p.trees["bindings.reusable"]))

    def test_before_flag_does_not_prove_edited_read(self):
        binding = self.behaviors["B01"]["bindings"]["stillApplicable"]
        binding["expression"] = binding["expression"].replace("editedCheck.admissible", "beforeCheck.admissible")
        p, _, gaps = self.edit()
        self.assertTrue(any("unproven read editedCheck.conditions" in g for g in gaps))
        e = self.e["E03"]
        with self.assertRaisesRegex(ValueError, "M06 undefined index.*editedCheck.*observed count=0"):
            p.bind({"before": e["before"], "input": e["input"]}, p.functions(b02.integer_grams))

    def test_explicit_count_wins_with_or_without_an_equivalent_flag(self):
        original = self.reuse["expression"]
        count, flag = "count(beforeCheck.conditions) = 1", "beforeCheck.admissible"
        for guard in (count, flag + " and " + count, count + " and " + flag):
            with self.subTest(guard=guard):
                self.reuse["expression"] = original.replace(flag, guard)
                report = self.report("--ast", "bindings.reusable", "--example", "E07")
                self.assertEqual(report["recordGuards"], [])
                read = report["executedReads"][1]
                self.assertEqual((read["status"], read["checks"]), ("proven", []))
                self.assertEqual([e["kind"] for e in read["evidence"]], ["branch-condition"])
                self.assertIn("count(beforeCheck.conditions)", read["evidence"][0]["expression"])
                self.assertEqual(self.run_step("E06")[1][1]["checks"][0]["invariant"], "INV05")

    def test_two_occurrences_of_one_path_choose_different_proofs(self):
        self.reuse["expression"] = (
            'if beforeCheck.admissible then beforeCheck.conditions[1].membership = "Regular" '
            'else if count(beforeCheck.conditions) = 1 then beforeCheck.conditions[1].membership = "Gold" '
            'else false')
        report = self.report("--ast", "bindings.reusable", "--example", "E07")
        first, second = report["readProofs"]
        self.assertEqual(first["read"], second["read"])
        self.assertNotEqual(first["span"], second["span"])
        self.assertEqual(first["runtimeObligations"], [{"invariant": "INV05", "subject": "beforeCheck"}])
        self.assertFalse(second["runtimeObligations"])
        self.assertEqual([r["span"] for r in report["executedReads"]], [first["span"]])

    def test_definition_uses_requires_or_declared_cardinality(self):
        self.helper("QuoteConditions[0..1]", 'x[1].membership = "Regular"', requires="count(x) = 1")
        proof, = lang.read_proofs(self.compile()[0].trees["DD11"])
        self.assertEqual([(e["kind"], e["site"]) for e in proof["evidence"]], [("requires", "DD11.requires")])
        self.domain["definitions"][-1]["parameters"][0]["type"] = "QuoteConditions[1..1]"
        proof, = lang.read_proofs(self.compile()[0].trees["DD11"])
        self.assertEqual(proof["evidence"], [{"kind": "declared-cardinality", "path": "x", "minimum": 1}])

    def test_boolean_binding_preserves_the_complete_chain(self):
        rule = next(r for r in self.m["rules"] if r["id"] == "AR08")
        rule["constraint"] = 'beforeCheck.conditions[1].membership = "Regular"'
        report = self.report("--ast", "AR08.constraint", "--example", "E07")
        read, = report["executedReads"]
        self.assertEqual([(e["kind"], e["site"]) for e in read["evidence"]],
                         [("rule-condition", "B02.AR08.condition"), ("binding", "B02.bindings.reusable"),
                          ("invariant", "invariants.INV05")])
        self.assertEqual(read["checks"][0]["instance"], "DraftInterpretation#1")

    def test_cli_distinguishes_occurrences_from_execution(self):
        report = self.report("--proofs", "--example", "E04")
        self.assertEqual(report["specification"]["version"], "0.9")
        self.assertEqual((len(report["readProofs"]), report["executedReads"]), (7, []))
        report = self.report("--ast", "bindings.reusable", "--example", "E07")
        self.assertEqual(len(report["executedReads"]), 3)
        for proof in report["readProofs"]:
            a, b = proof["span"]
            self.assertEqual(report["source"][a:b], proof["read"])
        read = report["executedReads"][1]
        self.assertEqual(read["status"], "conditionally-proven")
        self.assertEqual(read["checks"], [dict(subject="beforeCheck", invariant="INV05",
                         instance="DraftInterpretation#1", checkedAt="DD08", status="verified")])
        self.assertEqual(self.report("--ast", "AR10.constraint", "--example", "E07")["executedReads"], [])

    def test_unverified_invariant_gates_only_reads_using_that_proof(self):
        self.inv["expression"] = ('admissible = (if matches(draft.weightText, "unsupported") '
                                  'then count(conditions) = 1 else false)')
        step, trace = self.run_step()
        self.assertIsInstance(step.reusable, semantics.Unknown)
        self.assertEqual((step.verdict, step.results["AR08"]), ("undecided", "undecided"))
        self.assertEqual((trace[1]["outcome"], trace[1]["observedCount"]), ("undecided", 1))
        self.assertEqual(trace[1]["checks"][0]["status"], "undecided")
        self.reuse["expression"] = self.reuse["expression"].replace("beforeCheck.admissible",
                                                                     "count(beforeCheck.conditions) = 1")
        step, trace = self.run_step()
        self.assertEqual((step.verdict, step.reusable, trace[1]["outcome"]), ("undecided", True, "verified"))
        self.assertTrue(step.pending)

    def test_equal_record_without_its_own_validation_cannot_borrow_evidence(self):
        p, _, _ = self.compile()
        f = p.functions(b02.integer_grams)
        before = self.e["E07"]["before"]
        checked = f["interpretDraft"](before["draft"])
        tree = p.trees["bindings.reusable"]
        self.assertIsInstance(lang.evaluate(tree, {"before": before, "beforeCheck": checked}, dict(f)),
                              semantics.Unknown)
        for record, outcome in ((deepcopy(checked), "undecided"), (checked, "verified")):
            f.trace = []
            result = lang.evaluate(tree, {"before": before, "beforeCheck": record}, f)
            self.assertEqual(f.trace[1]["outcome"], outcome)
            if outcome == "undecided":
                self.assertIsInstance(result, semantics.Unknown)
            else:
                self.assertIs(result, True)

    def test_unproven_read_distinguishes_observation_and_counterexample(self):
        self.invs.remove(self.inv)
        report = self.report("--proofs", "--example", "E07", status=1)
        self.assertTrue(report["gaps"])
        self.assertEqual(report["executedReads"][1]["outcome"], "observed")
        self.reuse["expression"] = 'beforeCheck.conditions[1].membership = "Gold"'
        report = self.report("--proofs", "--example", "E04", status=1)
        self.assertIn("M06 undefined index", report["runtimeError"])
        self.assertEqual(report["executedReads"][0]["outcome"], "refuted")

    def test_independent_evidence_catches_self_consistent_wrong_constructor(self):
        self.fields.update(admissible="count(self.conditions) = 1", conditions="[]")
        step, _ = self.run_step()
        self.assertFalse(step.reusable)
        self.assertEqual((step.verdict, step.results["AR05"]), ("satisfied", "satisfied"))
        self.assertEqual(step.results["AR08"], "not-applicable")
        with redirect_stdout(StringIO()), self.assertRaisesRegex(ValueError, "before_check"):
            replay.compare(self.previous, self.m)
