#!/usr/bin/env python3
"""Rewrite index.txt so that it lists exactly the entities of the module files.

Usage:  python3 tools/rebuild_index.py [MODEL_FOLDER]

Use it after you add, remove or move entity lines by hand. The order of the modules stays as it
is in the current index, and so do its header lines (or their absence, for an unregistered model).
Entities inside a module follow the order of the module file.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import amx2lib
from project_paths import MODEL_DIR


def main():
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else MODEL_DIR
    model = amx2lib.load_model(folder, check_rules=False)
    (folder / "index.txt").write_text(amx2lib.rebuild_index_text(model), encoding="utf-8")
    after = amx2lib.load_model(folder, check_rules=False)
    errors = amx2lib.errors_after_known(after)
    for issue in errors:
        print(issue, file=sys.stderr)
    print(f"index.txt now lists {len(after.index)} entities; {len(errors)} errors remain in the model (known model errors not counted)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
