#!/usr/bin/env python3
"""Type-check the proposed rules of a model folder against its entities and fields.

Usage:  python3 tools/check_rules.py [MODEL_FOLDER] [--rules FILE]

A rule passes when its predicate is known, every entity and field it names exists, every dotted
path steps only through references, and the types fit the predicate (for example `positive` needs
int, decimal or quantity). The check does not look at real data.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import amx2lib
from project_paths import MODEL_DIR


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("model_folder", nargs="?", default=str(MODEL_DIR))
    ap.add_argument("--rules", help="rules file; default MODEL_FOLDER/rules.proposal.txt")
    args = ap.parse_args()
    model = amx2lib.load_model(args.model_folder, check_rules=False)
    if model.errors():
        for issue in model.errors():
            print(issue, file=sys.stderr)
        print("FAIL: the model has validation errors", file=sys.stderr)
        return 1
    path = Path(args.rules) if args.rules else Path(args.model_folder) / "rules.proposal.txt"
    if not path.exists():
        print(f"NO RULES FILE: {path} does not exist, so no rule was checked", file=sys.stderr)
        return 2
    meta, rules, issues = amx2lib.parse_rules_amx2(path.read_text(encoding="utf-8"), source=str(path))
    issues += amx2lib.check_rules(meta, rules, model, source=str(path))
    for issue in issues:
        print(issue)
    print(f"{'OK' if not issues else 'FAIL'}: {len(rules)} rules read, {len(issues)} problems")
    return 1 if issues else 0


if __name__ == "__main__":
    sys.exit(main())
