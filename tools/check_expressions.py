"""Check typed behavior expressions and probe legacy B01/B03 syntax separately."""

import argparse
import json
from pathlib import Path
import sys

import yaml

if __package__:
    from . import baggage_b02, b02_expressions, binding_analysis, check_spec, expressions, quote_language, step_checks
else:
    import baggage_b02
    import b02_expressions
    import binding_analysis
    import check_spec
    import expressions
    import quote_language
    import step_checks


def syntax_probe(model, behavior):
    """A successful parse does not assert that names or types are valid."""
    parser = (b02_expressions if model["specification"]["expressionLanguage"] == "FEEL-candidate-profile"
              else expressions)
    sites = dict(quote_language.source_expressions(model, behavior))
    errors = {}
    for key, text in sites.items():
        try:
            parser.parse(text, key)
        except ValueError as exc:
            errors[key] = str(exc)
    return len(sites), errors


def record_guards(program, tree):
    """Compatibility summary of actual invariant edges selected by the type checker."""
    guards = []
    for proof in expressions.read_proofs(tree):
        for edge in proof["evidence"]:
            if edge["kind"] == "invariant":
                guard = {k: edge[k] for k in ("invariant", "when", "guarantee")}
                if guard not in guards:
                    guards.append(guard)
    return guards


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("specification", type=Path)
    parser.add_argument("--behavior", help="scope for expressions (default first behavior, B02 for quotes)")
    parser.add_argument("--ast", metavar="SITE", help="print one expression, e.g. SR01.constraint")
    parser.add_argument("--proofs", action="store_true", help="emit index and call proofs as JSON")
    parser.add_argument("--example", metavar="ID", help="trace an example in its behavior scope")
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--review", action="store_true", help="show binding impact and expanded conditions")
    selection.add_argument("--rule", metavar="ID", help="review one rule and its sources")
    selection.add_argument("--binding", metavar="NAME", help="review one binding and its affected rules")
    args = parser.parse_args()
    try:
        model = check_spec.load(args.specification)
        check_spec.validate(model)
        example = None
        if args.example:
            example = next((e for e in model.get("examples", []) if e["id"] == args.example
                            and (not args.behavior or e["behavior"] == args.behavior)), None)
            if not example:
                raise ValueError(f"unknown example {args.example} in selected scope")
        quote = model["specification"]["id"] == "baggage-quote"
        evaluator = baggage_b02 if quote else step_checks
        default = "B02" if quote else model["behaviors"][0]["id"]
        scope = example["behavior"] if example else args.behavior or default
        _, program, invariants, gaps = evaluator.prepare(model, scope)
        language = model["specification"]["expressionLanguage"]
        if language == "FEEL-candidate-profile":
            language = expressions.LANGUAGE
        reviewing = args.review or args.rule is not None or args.binding is not None
        if args.ast or args.proofs or args.example or reviewing:
            if args.ast and args.ast not in program.trees:
                raise ValueError(f"unknown {scope} expression {args.ast}")
            trees = [program.trees[args.ast]] if args.ast else program.trees.values()
            proofs = [proof for tree in trees for proof in expressions.read_proofs(tree)]
            spec = model["specification"]
            report = {"specification": {key: spec[key] for key in
                      ("id", "version", "metamodelVersion", "semanticsVersion") if key in spec},
                      "language": language, "behavior": scope, "readProofs": proofs, "gaps": gaps,
                      "callProofs": [p for tree in trees for p in expressions.call_proofs(tree)]}
            if reviewing:
                report["review"] = binding_analysis.review(model, program, rule=args.rule, binding=args.binding)
                if not (args.ast or args.proofs or args.example):
                    del report["readProofs"], report["callProofs"]
            if args.ast:
                tree = program.trees[args.ast]
                report.update(site=args.ast, source=tree.source, recordGuards=record_guards(program, tree),
                              expression=expressions.render(tree), ast=tree.export())
            if args.example:
                if not program.definitions or not program.definitions.records:
                    raise ValueError("runtime evidence requires the record invariant evaluator")
                trace, calls = [], []
                report["example"] = args.example
                report["stateResults"] = {}
                try:
                    step = evaluator.assess(example, program, invariants, trace=trace,
                                              states=report["stateResults"], calls=calls)
                    report.update(verdict=step.verdict, pending=step.pending, behaviorResults=step.results)
                except ValueError as exc:
                    report["runtimeError"] = str(exc)
                report["executedReads"] = [r for r in trace if not args.ast or r["site"] == tree.site]
                report["executedCalls"] = [c for c in calls if not args.ast or c["site"] == tree.site]
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return int(bool(gaps or report.get("runtimeError") or report.get("pending")
                            or report.get("verdict", "satisfied") != "satisfied"))
        if gaps:
            raise ValueError("undecided: " + ", ".join(gaps))
        for b in model["behaviors"]:
            if args.behavior and b["id"] != args.behavior:
                continue
            if b["id"] == "B02" or not quote_language.legacy_quote(model["specification"]):
                if b["id"] == scope:
                    trees = program.trees
                else:
                    _, other, _, gaps = evaluator.prepare(model, b["id"])
                    if gaps:
                        raise ValueError("undecided: " + ", ".join(gaps))
                    trees = other.trees
                for key, tree in trees.items():
                    if any(n.type is None for n in tree.walk()):
                        raise ValueError(f"undecided: incomplete type information at {key}")
                    text = expressions.render(tree)
                    if expressions.render(expressions.parse(text, key)) != text:
                        raise ValueError(f"round-trip mismatch at {key}")
                print(f"{b['id']} {len(trees)} typed expressions, {language} round-trip OK")
            elif b["id"] in ("B01", "B03"):
                total, errors = syntax_probe(model, b)
                print(f"{b['id']} syntax only: {total-len(errors)}/{total} parsed, "
                      f"outside fragment: {', '.join(errors) or 'none'}")
        return 0
    except (ValueError, OSError, yaml.YAMLError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
