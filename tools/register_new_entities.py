#!/usr/bin/env python3
"""Give a permanent identifier to every entity that has no line in provenance.txt yet.

Usage:  python3 tools/register_new_entities.py [MODEL_FOLDER]

Use it after you add entities to the module files. Each new entity gets the next free number after
%last_uid, in the order of the model, and %last_uid moves up. A number is never given twice: the
identifiers of retired entities stay in the file.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import amx2lib
from project_paths import MODEL_DIR


def main():
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else MODEL_DIR
    model = amx2lib.load_model(folder, check_rules=False)
    if not model.has_provenance:
        print(f"FAIL: {folder} is not a registered model: it has no provenance.txt and no index header, so its entities have no "
              "permanent identifiers yet. A model is registered by giving its index the header lines and adding provenance.txt (section 3 of the specification).", file=sys.stderr)
        return 1
    blocking = [i for i in model.errors() if i.where.startswith(str(folder / "provenance.txt")) and i.code != "provenance_missing_entity"]
    if blocking:
        for issue in blocking:
            print(issue, file=sys.stderr)
        print("FAIL: provenance.txt has errors; repair them before you register new entities", file=sys.stderr)
        return 1
    last = amx2lib.uid_number(model.provenance_header["last_uid"])
    registered = {row["name"] for row in model.provenance.values() if row["name"]}
    rows = list(model.provenance.values())
    added = []
    for name in model.entities:
        if name not in registered:
            last += 1
            rows.append({"uid": amx2lib.format_uid(last), "name": name, "retired_name": None})
            added.append(f"{amx2lib.format_uid(last)} {name}")
    if added:
        header = dict(model.provenance_header, last_uid=amx2lib.format_uid(last))
        (folder / "provenance.txt").write_text(amx2lib.provenance_text(header, rows), encoding="utf-8")
    for line in added:
        print("registered:", line)
    print(f"{len(added)} entities registered; %last_uid is {amx2lib.format_uid(last)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
