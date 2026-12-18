"""Run language-independent verdict vectors and the v1.2 review regressions."""

import copy
from contextlib import redirect_stdout
import io
from itertools import product
import json
from pathlib import Path
import unittest

from tools import b02_expressions, baggage_b02, check_spec, semantics


SPEC = Path(__file__).resolve().parents[1] / "semantics"
VECTORS = json.loads((SPEC / "conformance.json").read_text(encoding="utf-8"))
QUOTE = VECTORS["baggageQuote"]


def decode(value):
    if isinstance(value, dict):
        return semantics.Unknown(value["unknown"])
    if isinstance(value, list):
        return [decode(x) for x in value]
    return value


class ConformanceTests(unittest.TestCase):
    def test_rule_cases_and_guarded_evaluation(self):
        self.assertEqual(VECTORS["semanticsVersion"], semantics.PROFILE["semanticsVersion"])
        for row in VECTORS["ruleCases"]:
            with self.subTest(row=row):
                calls = []

                def constraint():
                    calls.append(True)
                    return decode(row["constraint"])

                self.assertEqual(semantics.rule_verdict(decode(row["condition"]), constraint), row["expected"])
                self.assertEqual(len(calls), int(row["readConstraint"]))

    def test_truth_quantifiers_and_coverage(self):
        for row in VECTORS["truthCases"]:
            for order in (row["values"], row["values"][::-1]):
                for op in ("and", "or"):
                    self.assertEqual(semantics.combine(decode(order), every=op == "and"), decode(row[op]))
        for row in VECTORS["quantifierCases"]:
            for op in ("every", "some"):
                self.assertEqual(semantics.combine(decode(row["values"]), every=op == "every"), decode(row[op]))
        for row in VECTORS["coverageCases"]:
            self.assertEqual(semantics.coverage(decode(row["conditions"])), row["expected"])

    def test_unknown_is_neither_null_nor_a_domain_value(self):
        unknown = semantics.Unknown("missing-evidence")
        self.assertEqual(semantics.negate(unknown), unknown)
        self.assertEqual(semantics.choose(unknown, self.fail, self.fail), unknown)
        self.assertEqual(semantics.choose(False, self.fail, lambda: 0), 0)
        for value in (None, [], 1, "false"):
            with self.assertRaisesRegex(ValueError, "expected Boolean"):
                semantics.rule_verdict(value, self.fail)
            with self.assertRaisesRegex(ValueError, "expected Boolean"):
                semantics.rule_verdict(True, lambda: value)
        with self.assertRaises(TypeError):
            bool(unknown)

    def test_step_cases_are_independent_of_order(self):
        for row in VECTORS["aggregateCases"]:
            with self.subTest(row=row):
                self.assertEqual(semantics.aggregate(row["rules"]), row["expected"])
                self.assertEqual(semantics.aggregate(reversed(row["rules"])), row["expected"])

    def test_all_340_short_verdict_sequences(self):
        for size in range(1, 5):
            for vs in product(("satisfied", "undecided", "violated", "not-applicable"), repeat=size):
                expected = next((v for v in ("violated", "undecided", "satisfied") if v in vs),
                                "no-applicable-rule")
                self.assertEqual(semantics.aggregate(vs), expected)
        for vs in ([], ["satisfied", "not-decided"], ["unsupported"]):
            with self.assertRaises(ValueError):
                semantics.aggregate(vs)

    def test_b02_verdicts(self):
        model = check_spec.load(SPEC / QUOTE["specification"])
        self.assertEqual(model["specification"]["version"], QUOTE["version"])
        model["examples"].append(check_spec.load(SPEC / QUOTE["candidate"]))
        check_spec.validate(model)
        b = next(item for item in model["behaviors"] if item["id"] == QUOTE["behavior"])
        _, compiled, invariants, gaps = baggage_b02.prepare(model)
        self.assertEqual(gaps, [])
        for row in QUOTE["cases"]:
            with self.subTest(example=row["example"]):
                example = next(e for e in model["examples"] if e["id"] == row["example"])
                self.assertEqual(example["behavior"], QUOTE["behavior"])
                step = baggage_b02.assess(example, compiled, invariants)
                self.assertEqual(step.reusable, row["reusable"])
                self.assertEqual(step.verdict, row["expected"])
                self.assertEqual(step.coverage, row["coverage"])
                self.assertEqual(step.consistency, row["consistency"])
                expected = dict.fromkeys(b["ruleRefs"], "not-applicable")
                for key in ("satisfied", "violated"):
                    expected.update(dict.fromkeys(row[key], key))
                self.assertEqual(step.results, expected)


class ReviewRegressions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = check_spec.load(SPEC / QUOTE["specification"])

    def setUp(self):
        self.model = copy.deepcopy(self.source)
        self.spec = self.model["specification"]
        self.domain = self.model["domainModel"]
        self.b02 = next(b for b in self.model["behaviors"] if b["id"] == "B02")
        self.rule = next(r for r in self.model["rules"] if r["id"] == "AR08")

    def review(self):
        check_spec.validate(self.model)
        self.report = io.StringIO()
        with redirect_stdout(self.report):
            return baggage_b02.review(self.model)

    def test_scope_refers_to_real_sections(self):
        self.model.pop("contextAdequacy")
        with self.assertRaisesRegex(ValueError, "normativeScope.*contextAdequacy"):
            check_spec.validate(self.model)

    def test_evidence_cannot_be_promoted_to_product_obligations(self):
        self.spec["nonNormativeViews"].remove("examples")
        self.spec["normativeScope"].append("examples")
        with self.assertRaisesRegex(ValueError, "M09.*examples"):
            check_spec.validate(self.model)

    def test_version_language_and_composition_are_checked(self):
        self.spec["semanticsVersion"] = semantics.VERSION
        self.assertTrue(self.review())
        for key, value in (("semanticsVersion", "0.1"), ("semanticsVersion", "0.9"), ("expressionLanguage", "other")):
            with self.subTest(key=key):
                previous = self.spec[key]
                self.spec[key] = value
                with self.assertRaisesRegex(ValueError, f"undecided.*{key}"):
                    self.review()
                self.spec[key] = previous
        self.spec["ruleSemantics"]["defaultComposition"] = "disjunction"
        with self.assertRaisesRegex(ValueError, "undecided.*defaultComposition"):
            self.review()
        del self.spec["ruleSemantics"]
        with self.assertRaisesRegex(ValueError, "undecided.*ruleSemantics"):
            self.review()

    def test_changed_legacy_invariant_is_not_ignored(self):
        self.domain["structuralViews"]["constraints"].append("count(current) = 0")
        with self.assertRaisesRegex(ValueError, r"violated invariant.*count\(current\) = 0"):
            self.review()

    def test_named_invariant_resolves_scope_and_rejects_unsupported_syntax(self):
        inv = {"id": "maxOne", "contextType": "QuoteContext", "expression": "count(current) <= 1"}
        self.domain["invariants"] = [inv]
        self.assertTrue(self.review())
        inv["expression"] = "externalDecision()"
        with self.assertRaisesRegex(ValueError, "undecided invariant maxOne"):
            self.review()
        inv["contextType"] = "unknownContext"
        with self.assertRaisesRegex(ValueError, "M03 maxOne.contextType"):
            self.review()

    def test_typed_binding(self):
        bindings = self.b02["bindings"]
        bindings["reusable"] = {"expression": bindings["reusable"], "resultType": "Boolean"}
        self.assertTrue(self.review())
        bindings["reusable"]["resultType"] = "RawText"
        with self.assertRaisesRegex(ValueError, "M03 B02.bindings.reusable.resultType.*Boolean.*RawText"):
            self.review()
        bindings["reusable"]["resultType"] = "Missing"
        with self.assertRaisesRegex(ValueError, "M03 B02.bindings.reusable"):
            check_spec.validate(self.model)

    def test_whitespace_is_ignored_outside_literals_only(self):
        self.rule["constraint"] = "after.current  = before.current and\ncount ( after.accepted )=count(before.accepted)"
        self.assertTrue(self.review())
        bindings = self.b02["bindings"]
        bindings["reusable"] = bindings["reusable"].replace('"Pending"', '"Pending "')
        with self.assertRaisesRegex(ValueError, "M03 B02.bindings.reusable.*invalid QuotePhase"):
            self.review()

    def test_focus_and_decision_text_do_not_override_the_rule(self):
        self.model["decisions"][3]["choice"] = "Allow a new quote"
        candidate = check_spec.load(SPEC / QUOTE["candidate"])
        candidate["focusRules"] = ["AR06"]
        self.model["examples"].append(candidate)
        self.assertFalse(self.review())
        self.assertIn("violated AR08", self.report.getvalue())

    def test_disabled_branch_is_a_quality_gap_not_a_rule_violation(self):
        self.rule["condition"] = "false"
        self.model["examples"].append(check_spec.load(SPEC / QUOTE["candidate"]))
        self.assertFalse(self.review())
        self.assertIn("adequacy gap", self.report.getvalue())
        self.assertNotIn("violated AR08", self.report.getvalue())

    def test_conflicting_rule_and_unknown_rule_keep_both_diagnostics(self):
        self.rule["constraint"] += " + 1"
        next(r for r in self.model["rules"] if r["id"] == "AR20")["constraint"] = "someUnknown()"
        self.assertFalse(self.review())
        report = self.report.getvalue()
        self.assertIn("E07 step=violated", report)
        self.assertIn("violated AR08", report)
        self.assertIn("undecided AR20", report)

    def test_time_contract_is_scoped_and_never_decides_a_single_step(self):
        contract = self.model["temporalContracts"][0]
        contract["start"]["rule"] = "AR14"
        with self.assertRaisesRegex(ValueError, "M02 TC01"):
            check_spec.validate(self.model)
        contract["start"]["rule"] = "AR09"
        contract["status"] = "ratified"
        with self.assertRaisesRegex(ValueError, "constraint"):
            check_spec.validate(self.model)
        contract["constraint"] = "false"
        with self.assertRaisesRegex(ValueError, "M09 TC01"):
            check_spec.validate(self.model)
        self.spec["candidateExtensions"].remove("temporalContracts")
        self.spec["normativeScope"].append("temporalContracts")
        self.assertTrue(self.review())

    def test_static_cases_without_sampling(self):
        for row in QUOTE["staticCases"]:
            with self.subTest(row=row):
                model = copy.deepcopy(self.source)
                model.pop("examples")
                model.pop("uxBindings")
                for name in ("examples", "uxBindings"):
                    model["specification"]["nonNormativeViews"].remove(name)
                rule = next(r for r in model["rules"] if r["id"] == row["rule"])
                rule[row["field"]] = row["expression"]
                check_spec.validate(model)
                if "error" in row:
                    with self.assertRaises(ValueError) as caught:
                        baggage_b02.prepare(model)
                    self.assertIn(row["error"], str(caught.exception))
                    self.assertIn(row["detail"], str(caught.exception))
                else:
                    self.assertEqual(row["expected"], "well-typed")
                    self.assertEqual(baggage_b02.prepare(model)[3], [])

    def test_b02_mutation_cases(self):
        for mutation in QUOTE["mutations"]:
            for row in mutation["cases"]:
                with self.subTest(mutation=mutation["id"], example=row["example"]):
                    model = copy.deepcopy(self.source)
                    model["examples"].append(check_spec.load(SPEC / QUOTE["candidate"]))
                    e = next(e for e in model["examples"] if e["id"] == row["example"])
                    if "rule" in mutation:
                        rule = next(r for r in model["rules"] if r["id"] == mutation["rule"])
                        rule["condition"] = mutation["condition"]
                    if "appendCopiesOfQ1" in mutation:
                        e = copy.deepcopy(e)
                        e["id"] = "X-B02-history"
                        for state, identity in mutation["appendCopiesOfQ1"].items():
                            accepted = e[state]["accepted"]
                            accepted.append({**accepted[0], "identity": identity})
                        model["examples"].append(e)
                    check_spec.validate(model)
                    _, compiled, invs, gaps = baggage_b02.prepare(model)
                    self.assertEqual(gaps, [])
                    step = baggage_b02.assess(e, compiled, invs)
                    self.assertEqual(step.verdict, row["step"])
                    self.assertEqual(step.coverage, row["coverage"])
                    self.assertEqual(step.consistency, row["consistency"])
                    self.assertEqual({str(k): v for k, v in step.conflict.items()}, row.get("counts", {}))
                    self.assertEqual([k for k, v in step.results.items() if v == "violated"], row["violated"])
                    for rid in row.get("satisfied", []):
                        self.assertEqual(step.results[rid], "satisfied")
                    if "appendCopiesOfQ1" in mutation:
                        del compiled.rules["AR-S01"]
                        self.assertEqual(baggage_b02.assess(e, compiled, invs).verdict, "satisfied")

    def test_invariant_order_and_all_diagnostics(self):
        for row in QUOTE["invariantCases"]:
            e = next(e for e in self.model["examples"] if e["id"] == row["example"])
            failure = "invalid precondition" if row["state"] == "before" else "violated"
            invs = dict(enumerate(row["extra"]))
            messages = []
            for ordering in (invs, dict(reversed(invs.items()))):
                with self.assertRaises(ValueError) as caught:
                    baggage_b02.check_context(e[row["state"]], row["state"], ordering, failure)
                message = str(caught.exception)
                self.assertIn(f'{row["state"]}: {row["expected"]} invariant', message)
                self.assertIn("externalDecision()", message)
                if row["expected"] != "undecided":
                    self.assertIn("count(current) = 0", message)
                messages.append(message)
            self.assertEqual(messages[0], messages[1])

    def test_b02_unknown_evidence_and_guarded_reads(self):
        unknown = semantics.Unknown("missing-evidence")
        binding = b02_expressions.parse(self.b02["bindings"]["reusable"])
        before = next(e["before"] for e in self.model["examples"] if e["id"] == "E07")
        check = {"admissible": True, "conditions": [before["accepted"][0]["conditions"]]}
        env = {"before": before, "beforeCheck": check}
        before["current"][0]["phase"] = unknown
        self.assertEqual(b02_expressions.evaluate(binding, env), unknown)
        check["admissible"] = False
        before["current"] = unknown
        self.assertIs(b02_expressions.evaluate(binding, env), False)
        check["admissible"] = True
        before["current"] = []
        self.assertIs(b02_expressions.evaluate(binding, env), False)
        with self.assertRaisesRegex(ValueError, "M06"):
            b02_expressions.evaluate(b02_expressions.parse("before.current[1].phase"), env)

    def test_unknown_condition_cannot_be_disguised_as_gap_or_pass(self):
        self.rule["condition"] = "externalDecision()"
        self.rule["constraint"] = "true"
        self.assertFalse(self.review())
        report = self.report.getvalue()
        self.assertRegex(report, "E07 step=undecided.*admission=undecided")
        self.assertIn("unsupported-expression externalDecision()", report)
        self.assertNotIn("adequacy gap", report)

    def test_after_dependent_condition_cannot_prove_global_conflict(self):
        new = next(r for r in self.model["rules"] if r["id"] == "AR09")
        new["condition"] = "count(after.accepted) = 1"
        self.assertFalse(self.review())
        self.assertRegex(self.report.getvalue(), "E07 step=violated.*consistency=undecided")

    def test_scope_of_version_migration(self):
        semantics.require_profile(self.spec)
        self.spec["id"] = "another-example"
        with self.assertRaisesRegex(ValueError, "semanticsVersion"):
            semantics.require_profile(self.spec)
        self.spec["semanticsVersion"] = semantics.VERSION
        with self.assertRaisesRegex(ValueError, "unknownOrEvaluationError"):
            semantics.require_profile(self.spec)
        self.spec["ruleSemantics"]["unknownOrEvaluationError"] = "undecided"
        semantics.require_profile(self.spec)

    def test_unknown_nested_fields_do_not_compare_equal(self):
        unknown = semantics.Unknown("missing-evidence")
        left = [{"identity": "Q1", "value": unknown}]
        self.assertEqual(b02_expressions.equal(left, left), unknown)
        self.assertIs(b02_expressions.equal(left, [{"identity": "Q2", "value": unknown}]), False)
        self.assertIs(b02_expressions.equal([], [0]), False)
        selected = b02_expressions.parse("before.current[1].phase")
        self.assertEqual(b02_expressions.evaluate(selected, {"before": {"current": [unknown]}}), unknown)

    def test_unordered_accepted_equality_does_not_reorder_evidence(self):
        self.rule["constraint"] = "after.accepted = before.accepted"
        _, compiled, invs, gaps = baggage_b02.prepare(self.model)
        self.assertFalse(gaps)
        example = next(e for e in self.model["examples"] if e["id"] == "E07")
        before, after = example["before"]["accepted"], example["expectedNextContext"]["accepted"]
        extra = {**before[0], "identity": "Q0"}
        before.append(extra)
        after.insert(0, extra)
        original = copy.deepcopy(example)
        step = baggage_b02.assess(example, compiled, invs)
        self.assertEqual(step.verdict, "satisfied")
        self.assertEqual(example, original)

    def test_conversion_limit_does_not_reclassify_a_valid_draft(self):
        from unittest.mock import patch
        _, compiled, invs, _ = baggage_b02.prepare(self.model)
        example = next(e for e in self.model["examples"] if e["id"] == "E07")
        with patch.object(baggage_b02, "int", side_effect=ValueError, create=True):
            step = baggage_b02.assess(example, compiled, invs)
        self.assertEqual(step.verdict, "undecided")
        self.assertEqual(step.coverage, "undecided")
        self.assertEqual(step.results["AR05"], "not-applicable")
        self.assertEqual(step.results["AR-V02"], "satisfied")
        self.assertIn("evaluation-limit DD02", step.reasons["AR08"])

    def test_static_capability_gap_is_reported_even_when_never_read(self):
        self.rule["constraint"] = "if true then true else externalDecision()"
        self.assertFalse(self.review())
        output = self.report.getvalue()
        self.assertIn("static check undecided: B02.AR08.constraint", output)
        self.assertIn("E07 step=satisfied", output)
        self.assertNotIn("undecided AR08", output)
