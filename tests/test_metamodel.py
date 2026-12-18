import copy
from pathlib import Path
import unittest

import yaml

from tools import check_reference, check_spec


CASE = Path(__file__).resolve().parents[1] / "examples" / "baggage-quote"


class MetamodelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = check_spec.load(CASE / "specification.yaml")

    def setUp(self):
        self.model = copy.deepcopy(self.source)
        self.examples = {e["id"]: e for e in self.model["examples"]}
        self.submit = next(b for b in self.model["behaviors"] if b["id"] == "B02")

    def test_published_case(self):
        check_spec.VALIDATOR.check_schema(check_spec.VALIDATOR.schema)
        check_spec.validate(self.model)
        self.assertEqual(len(self.examples), 34)

    def test_minimum_without_ux_decisions_or_examples(self):
        model = {
            "specification": {"id": "switch", "version": "1", "modelSemantics": {"boundary": "panel"}},
            "domainModel": {
                "valueTypes": {"Flag": {"kind": "boolean"}},
                "structuralViews": {"Panel": {"on": "Flag"}},
            },
            "behaviors": [{
                "id": "toggle", "trigger": {"source": "user"},
                "signature": {"context": {"before": "Panel"}, "input": {"event": "Click"},
                              "outcome": {"nextContext": "after: Panel", "independentResponses": "[]"}},
                "ruleRefs": ["flip"],
            }],
            "rules": [{"id": "flip", "condition": "true", "constraint": "after.on = not(before.on)"}],
        }
        check_spec.validate(model)
        model["examples"] = [{"id": "turnOn", "behavior": "toggle", "before": {"on": False},
                              "input": {"event": "Click"}, "expectedNextContext": {"on": True},
                              "expectedResponse": []}]
        check_spec.validate(model)
        model["examples"][0]["before"]["on"] = 1
        with self.assertRaisesRegex(ValueError, "turnOn.before.on"):
            check_spec.validate(model)

    def test_duplicate_yaml_key(self):
        with self.assertRaisesRegex(ValueError, "duplicate"):
            yaml.load("bindings:\n  x: a\n  x: b", Loader=check_spec.SpecLoader)

    def test_unique_identity_and_known_signature(self):
        self.model["behaviors"].append(self.submit)
        with self.assertRaisesRegex(ValueError, "M01.*B02"):
            check_spec.validate(self.model)
        self.model["behaviors"].pop()
        self.submit["signature"]["context"]["before"] = "Unknown"
        with self.assertRaisesRegex(ValueError, "M01 B02.*Unknown"):
            check_spec.validate(self.model)

    def test_missing_scope_and_decision(self):
        self.submit["ruleRefs"].append("MISSING")
        with self.assertRaisesRegex(ValueError, "M02 B02.*MISSING"):
            check_spec.validate(self.model)
        self.submit["ruleRefs"].pop()
        self.model["rules"][0]["decisionRefs"] = ["D99"]
        with self.assertRaisesRegex(ValueError, "M03.*D99"):
            check_spec.validate(self.model)

    def test_field_reference_in_rule(self):
        rule = next(r for r in self.model["rules"] if r["id"] == "AR08")
        rule["constraint"] = "count(after.unknownField) = 1"
        with self.assertRaisesRegex(ValueError, "M03 B02.AR08.*after.unknownField"):
            check_spec.validate(self.model)

    def test_example_scope_and_input(self):
        self.examples["E07"]["behavior"] = "unknown"
        with self.assertRaisesRegex(ValueError, "M04 E07"):
            check_spec.validate(self.model)
        self.examples["E07"]["behavior"] = "B02"
        self.examples["E07"]["input"]["event"] = "Other"
        with self.assertRaisesRegex(ValueError, "M04 E07.input.event"):
            check_spec.validate(self.model)

    def test_absence_is_not_empty(self):
        del self.examples["E07"]["before"]["issues"]
        with self.assertRaisesRegex(ValueError, "M05 E07.before.*issues"):
            check_spec.validate(self.model)
        self.examples["E07"]["before"]["issues"] = []
        del self.examples["E07"]["expectedResponse"]
        with self.assertRaisesRegex(ValueError, "schema.*expectedResponse"):
            check_spec.validate(self.model)

    def test_types_and_cardinality(self):
        before = self.examples["E07"]["before"]
        before["current"] *= 2
        with self.assertRaisesRegex(ValueError, "M03 E07.before.current"):
            check_spec.validate(self.model)
        before["current"].pop()
        before["accepted"] *= 2
        with self.assertRaisesRegex(ValueError, "M03 E07.before.accepted"):
            check_spec.validate(self.model)
        before["accepted"].pop()
        before["accepted"][0]["conditions"]["weightG"] = True
        with self.assertRaisesRegex(ValueError, "weightG"):
            check_spec.validate(self.model)

    def test_binding_source_requires_in_scope_definition(self):
        self.submit["bindingSources"]["reusable"]["definitionRefs"].append("DD05")
        with self.assertRaisesRegex(ValueError, "M06 B02.*DD05"):
            check_spec.validate(self.model)

    def test_domain_equality_and_real_discontinuity(self):
        accepted = self.examples["E13"]["before"]["accepted"]
        accepted.reverse()
        check_spec.validate(self.model)
        check_reference.check_bindings(self.model, self.examples)
        accepted[1]["identity"] = "other"
        with self.assertRaisesRegex(ValueError, "M07 SC05.4"):
            check_spec.validate(self.model)
        with self.assertRaisesRegex(ValueError, "SC05.4"):
            check_reference.check_bindings(self.model, self.examples)

    def test_order_is_significant_by_default(self):
        views = self.model["domainModel"]["structuralViews"]
        views["QuoteContext"]["accepted"] = "QuoteSubmission[0..*]; unique identity"
        self.examples["E13"]["before"]["accepted"].reverse()
        with self.assertRaisesRegex(ValueError, "M07 SC05.4"):
            check_spec.validate(self.model)
