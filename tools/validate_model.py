#!/usr/bin/env python3
"""Validate an AMX/2 model folder, or one AMX/2 text file such as a context slice.

Usage:  python3 tools/validate_model.py [MODEL_FOLDER]
        python3 tools/validate_model.py --text FILE        (use - to read standard input)

A model folder passes when every file follows the grammar of spec/AMX-2-SPEC.md in canonical form
and the files agree with each other: the index, the module files, the entity meanings and (for a
registered model) the provenance file hold exactly the same entities; every reference, unit, named
check, key, unique and derived field resolves; field meanings, rule scopes, decisions and basis
lines name existing entities and fields; every catalog value fits the type, enum, bounds and checks
of its column and every catalog reference finds its record; no identifier is used twice or used
again after it was retired; every predicate rule resolves.
A text file passes when it parses and every reference points to an entity that the same text
defines, in full or as a stub line `Name: ...`.

Known model errors: when a file <folder name>.known-model-errors.tsv sits next to the model folder,
the errors it lists are reported as KNOWN and do not fail the validation. Each line of that file
matches one error; a line that matches no error is itself an error, so the list stays exact.
--no-known-errors ignores the file; --known-errors FILE uses another one.

With --previous FILE the provenance file is also compared with an earlier version of itself (for
example the last committed one): every identifier of the earlier file must still be there, and a
retired identifier must still be retired.

Each finding is printed with its code, its place (file:line:column) and what is expected.
Exit code 0 means no errors. Exit code 1 means at least one error.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import amx2lib
from project_paths import MODEL_DIR


def validate_folder(folder, previous=None, known_errors=None, use_known_errors=True):
    """Returns (issues, summary, known-errors file used or None)."""
    model = amx2lib.load_model(folder)
    issues = model.issues
    if previous:
        issues.extend(amx2lib.check_identifier_history(Path(previous).read_text(encoding="utf-8"), model, source=previous))
    used = None
    path = Path(known_errors) if known_errors else amx2lib.known_errors_file(folder)
    if use_known_errors and path.exists():
        issues = amx2lib.apply_known_errors(issues, folder, amx2lib.read_known_errors(path), source=str(path))
        used = path
    rules = len(model.rules["rules"]) if model.rules else 0
    summary = (f"{len(model.entities)} entities, {model.field_count()} fields, "
               f"{len(model.modules)} modules, {len(model.meaning)} meaning phrases, {rules} rules")
    extra = []
    if model.field_meaning_files:
        extra.append(f"{sum(len(f.rows) for f in model.field_meaning_files.values())} field meanings")
    if model.prose_rule_files:
        extra.append(f"{len(model.prose_rules())} prose rules")
    if model.decisions is not None:
        extra.append(f"{len(model.decisions.rows)} decisions")
    if model.catalog_index is not None:
        extra.append(f"{len(model.catalogs)} catalogs with {sum(len(i.records) for i in model.catalog_index.types.values())} records")
    if extra:
        summary += ", " + ", ".join(extra)
    return issues, summary, used


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("model_folder", nargs="?", default=str(MODEL_DIR))
    ap.add_argument("--text", metavar="FILE", help="validate one AMX/2 text instead of a model folder")
    ap.add_argument("--previous", metavar="FILE", help="an earlier version of provenance.txt to compare the identifiers with")
    ap.add_argument("--known-errors", metavar="FILE", help="a known-errors file other than <folder>.known-model-errors.tsv")
    ap.add_argument("--no-known-errors", action="store_true", help="report every error, also the known model errors")
    ap.add_argument("--json", action="store_true", help="print the findings as JSON")
    args = ap.parse_args()
    used = None
    if args.text:
        text = sys.stdin.read() if args.text == "-" else Path(args.text).read_text(encoding="utf-8")
        doc = amx2lib.parse_text(text, source=args.text, canonical=True, allow_stubs=True)
        issues = doc.issues
        full = len(doc.full_entities())
        summary = f"{full} entities in full, {len(doc.entities) - full} stub lines, {len(doc.modules)} modules"
    else:
        issues, summary, used = validate_folder(args.model_folder, args.previous, args.known_errors, not args.no_known_errors)
    errors = [i for i in issues if i.severity == "error"]
    warnings = [i for i in issues if i.severity == "warning"]
    known = [i for i in issues if i.severity == "known"]
    if args.json:
        print(json.dumps({"ok": not errors, "summary": summary, "known_errors_file": str(used) if used else None,
                          "issues": [i.as_dict() for i in issues]}, indent=2))
    else:
        if used:
            print(f"known model errors: {used} ({len(known)} matched)")
        for issue in issues:
            print(issue)
        print(f"{'OK' if not errors else 'FAIL'}: {summary}; {len(errors)} errors, {len(warnings)} warnings"
              + (f", {len(known)} known model errors" if used else ""))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
