#!/usr/bin/env python3
"""Rewrite one AMX/2 file in canonical form. Use it on text that a model or a person wrote.

Usage:  python3 tools/normalize_amx2_text.py FILE                 (use - to read standard input)
        python3 tools/normalize_amx2_text.py FILE --kind catalog

The kind of the file comes from its name (modules/x.amx2, meaning.tsv, catalogs/x.text.amx2, ...)
or from --kind. Standard input and unknown names are read as structure text (entity lines).

Structure text: it repairs only slips that cannot change the meaning: extra spaces, needless
parentheses, a colon after a field name (`name: text`), marks after a type in another order, a
number such as 1.50, and an `id id` field that is missing or not in first place.
Every other kind of file is read and written again in canonical form (for example a catalog value
in double quotes that needs no quotes, or a space at the end of a cell of a TSV file).

The canonical text goes to standard output. Each repair is listed on standard error. When the text
cannot be understood, the script prints the reason with the line and column and exits with code 1;
then nothing is written to standard output. Running it on its own output changes nothing.

The result still has to pass tools/validate_model.py: this script does not check references.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import amx2lib

KINDS = ("structure", "index", "provenance", "predicate_rules", "entity_meaning", "field_meaning", "rules",
         "decisions", "checks", "basis", "catalog", "catalog_text", "legend")


def normalize_text(text):
    """Structure text only. Returns (canonical text, notes, errors)."""
    return amx2lib.normalize_structure_text(text)


def kind_of(name):
    path = Path(name)
    for depth in (2, 1):
        if len(path.parts) >= depth:
            kind = amx2lib.file_kind(Path(*path.parts[-depth:]))
            if kind:
                return kind
    return "structure"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file", help="the file, or - for standard input")
    ap.add_argument("--kind", choices=KINDS, help="the kind of the file, when its name does not say it")
    args = ap.parse_args()
    text = sys.stdin.read() if args.file == "-" else Path(args.file).read_text(encoding="utf-8")
    kind = args.kind or ("structure" if args.file == "-" else kind_of(args.file))
    canonical, notes, errors = amx2lib.canonical_file_text(kind, text, args.file)
    for note in notes:
        print("REPAIRED:", note, file=sys.stderr)
    for error in errors:
        print("FAIL:", error, file=sys.stderr)
    if errors:
        return 1
    sys.stdout.write(canonical)
    return 0


if __name__ == "__main__":
    sys.exit(main())
