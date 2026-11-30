#!/usr/bin/env python3
"""Mark the identifier of a deleted entity as retired in provenance.txt.

Usage:  python3 tools/retire_entity.py EntityName [EntityName ...] [--model MODEL_FOLDER]

First delete the entity from its module file, from the index (tools/rebuild_index.py does that) and
from the meaning layer. Then run this script. The provenance line stays in the file as
`E0123 - retired:EntityName`, so that the identifier is never given to another entity.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import amx2lib
from project_paths import MODEL_DIR


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("names", nargs="+")
    ap.add_argument("--model", default=str(MODEL_DIR))
    args = ap.parse_args()
    folder = Path(args.model)
    model = amx2lib.load_model(folder, check_rules=False)
    if not model.has_provenance:
        print(f"FAIL: {folder} is not a registered model: it has no provenance.txt and no index header, so its entities have no "
              "permanent identifiers yet. A model is registered by giving its index the header lines and adding provenance.txt (section 3 of the specification).", file=sys.stderr)
        return 1
    by_name = {row["name"]: row for row in model.provenance.values() if row["name"]}
    for name in args.names:
        if name in model.entities:
            print(f"FAIL: {name} is still defined in the model; delete it from its module file first", file=sys.stderr)
            return 1
        if name not in by_name:
            print(f"FAIL: provenance.txt has no active line for {name}", file=sys.stderr)
            return 1
    for name in args.names:
        row = by_name[name]
        row["retired_name"], row["name"] = name, None
        print(f"retired: {row['uid']} (was {name})")
    (folder / "provenance.txt").write_text(amx2lib.provenance_text(model.provenance_header, list(model.provenance.values())), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
