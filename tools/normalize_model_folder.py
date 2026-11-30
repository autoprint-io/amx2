#!/usr/bin/env python3
"""Rewrite every file of a model folder in canonical form, in place.

Usage:  python3 tools/normalize_model_folder.py MODEL_FOLDER
        python3 tools/normalize_model_folder.py MODEL_FOLDER --check

It reads each file that the tools know (index, module files, meaning files, rules, decisions,
named checks, basis, catalogs, provenance, legends), writes it again in canonical form, and lists
every file it changed with the reason. Files it does not know are left alone and listed.
With --check it changes nothing and exits with code 1 when a file is not canonical.

It changes spelling only, never content: the result must still pass tools/validate_model.py.
A second run changes nothing.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import amx2lib


def normalize_folder(folder, check=False):
    """Returns (changed [(path, notes)], skipped [path], errors [(path, messages)])."""
    folder = Path(folder)
    changed, skipped, errors = [], [], []
    for relative, kind in amx2lib.model_files(folder):
        if kind is None:
            skipped.append(relative)
            continue
        path = folder / relative
        text = path.read_text(encoding="utf-8")
        canonical, notes, problems = amx2lib.canonical_file_text(kind, text, str(path))
        if problems:
            errors.append((relative, problems))
            continue
        if canonical != text:
            changed.append((relative, notes))
            if not check:
                path.write_text(canonical, encoding="utf-8")
    return changed, skipped, errors


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("model_folder")
    ap.add_argument("--check", action="store_true", help="change nothing; exit 1 when a file is not canonical")
    args = ap.parse_args()
    changed, skipped, errors = normalize_folder(args.model_folder, args.check)
    for relative, notes in changed:
        print(f"{'NOT CANONICAL' if args.check else 'REWRITTEN'}: {relative}")
        for note in notes:
            print(f"    {note}")
    for relative in skipped:
        print(f"SKIPPED (not a model file): {relative}")
    for relative, problems in errors:
        print(f"FAIL: {relative}")
        for problem in problems:
            print(f"    {problem}")
    print(f"{len(changed)} files {'not canonical' if args.check else 'rewritten'}, {len(skipped)} skipped, {len(errors)} with errors")
    return 1 if errors or (args.check and changed) else 0


if __name__ == "__main__":
    sys.exit(main())
