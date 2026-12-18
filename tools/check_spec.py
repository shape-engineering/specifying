"""Validate a YAML instance without requiring any generated HTML."""

import argparse
import json
from pathlib import Path
import sys

import yaml
from jsonschema import Draft202012Validator

if __package__:
    from . import baggage_b02, model_checks, semantics, step_checks
else:
    import baggage_b02
    import model_checks
    import semantics
    import step_checks


SCHEMA = Path(__file__).resolve().parents[1] / "metamodel" / "specification.schema.json"
VALIDATOR = Draft202012Validator(json.loads(SCHEMA.read_text(encoding="utf-8")))


class SpecLoader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        seen = set()
        for key, _ in node.value:
            name = self.construct_object(key, deep=True)
            if not isinstance(name, str) or name in seen:
                raise ValueError(f"line {key.start_mark.line + 1}: duplicate or non-string key {name!r}")
            seen.add(name)
        return super().construct_mapping(node, deep=deep)


def load(path):
    with path.open(encoding="utf-8") as stream:
        return yaml.load(stream, Loader=SpecLoader)


def validate(model):
    error = next(VALIDATOR.iter_errors(model), None)
    if error:
        raise ValueError(f"schema {error.json_path}: {error.message}")
    model_checks.check_model(model)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("specification", type=Path)
    parser.add_argument("--run", action="store_true", help="check all single-step examples (metamodel 0.7)")
    parser.add_argument("--b01", action="store_true", help="also review B01 edit outcomes in the quote slices")
    parser.add_argument("--b02", action="store_true", help="also review baggage-quote B02 outcomes")
    parser.add_argument("--candidate", type=Path, help="check one extra example in memory")
    args = parser.parse_args()
    if args.run and (args.b01 or args.b02):
        parser.error("use --run or the quote-specific --b01/--b02 flags")
    if args.candidate and not (args.b02 or args.run):
        parser.error("--candidate requires --run or --b02")
    try:
        model = load(args.specification)
        validate(model)
        spec = model["specification"]
        print(f"Structure OK (metamodel {spec.get('metamodelVersion', '0.7')}): {len(model['behaviors'])} behaviors, {len(model['rules'])} rules, "
              f"{len(model.get('examples', []))} examples, "
              f"{len(model.get('uxBindings', {}).get('scenarios', []))} scenarios")
        if not (args.run or args.b01 or args.b02):
            print("Structure only. Expression and rule evaluation not run.")
        for contract in model.get("temporalContracts", []):
            print(f"Trace {contract['id']} ({contract['status']}): not evaluated")
        if args.candidate:
            candidate = load(args.candidate)
            if args.b02 and (not isinstance(candidate, dict) or candidate.get("behavior") != "B02"):
                raise ValueError("expected a B02 example")
            model.setdefault("examples", []).append(candidate)
            validate(model)
        if args.run:
            return int(not step_checks.run(model))
        for behavior_id, enabled in (("B01", args.b01), ("B02", args.b02)):
            if not enabled:
                continue
            if not baggage_b02.review(model, behavior_id):
                return 1
            print(f"{behavior_id} examples OK (semantics {spec.get('semanticsVersion', semantics.VERSION)}). Q04 remains a product decision. "
                  "Context adequacy not established.")
    except (ValueError, OSError, yaml.YAMLError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
