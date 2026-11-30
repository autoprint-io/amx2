#!/usr/bin/env python3
"""Print the smallest self-contained slice of a model for some entities or modules.

Usage:  python3 tools/extract_context.py Quote --model examples/trade
        python3 tools/extract_context.py Quote Invoice --depth 2 --model examples/trade
        python3 tools/extract_context.py --module inventory --depth 0 --model examples/shop
        python3 tools/extract_context.py Material --referrers 1 --meaning --legend --model examples/shop
        python3 tools/extract_context.py StockUnit --rules --catalogs --legend --model examples/shop

Without --model the tool reads the model folder that is the current folder.

The slice holds, in full: the entities you name, the entities they reference up to --depth steps
(default 1, `all` follows references to the end), with --referrers N the entities that reference
the named ones up to N steps, and every value entity that a full line embeds. Every other entity
that a full line refers to is printed as a stub line `Name: ...`, so that every name in the slice
is defined in the slice. The structure part passes `validate_model.py --text`.

Options that add text after the structure, for the entities in full:
  --meaning    entity meanings and field meanings
  --rules      prose rules whose scope names one of them, and predicate rules that name one of them
  --decisions  decisions whose scope names one of them
  --catalogs   the catalog tables of those entities (data and text files)
  --legend     the legend lines that this slice needs, first: only the lines for the marks the
               slice uses, the stub note when it has stub lines, and the data legend lines when
               it has catalog tables
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import amx2lib
from project_paths import MODEL_DIR, SPEC_DIR


def legend_texts():
    read = lambda name: (SPEC_DIR / name).read_text(encoding="utf-8")
    return read("legend-amx2-extended.txt"), read("legend-amx2-slice-note.txt"), read("legend-amx2-data.txt")


def make_slice(model, names, modules, depth, referrers, meaning=False, rules=False, decisions=False, catalogs=False, legend=False):
    """Returns (output text, full names, stub names)."""
    text, full, stubs = amx2lib.extract_slice(model, names, modules, depth, referrers)
    extras, data_features = amx2lib.slice_extras(model, full, meaning, rules, decisions, catalogs)
    out = ""
    if legend:
        entities = [model.entities[n] for n in full] + [{"name": n, "fields": [], "stub": True} for n in stubs]
        out += amx2lib.slice_legend(*legend_texts(), entities, data_features) + "\n"
    out += text
    if extras:
        out += "\n" + extras
    return out, full, stubs


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("names", nargs="*", help="entity names")
    ap.add_argument("--module", action="append", default=[], help="a whole module; can be repeated")
    ap.add_argument("--depth", default="1", help="how many reference steps to follow: 0, 1, 2, ... or all")
    ap.add_argument("--referrers", type=int, default=0, help="also include the entities that reference the named ones, this many steps back")
    ap.add_argument("--meaning", action="store_true", help="add the entity and field meanings of each entity printed in full")
    ap.add_argument("--rules", action="store_true", help="add the rules whose scope names an entity printed in full")
    ap.add_argument("--decisions", action="store_true", help="add the decisions whose scope names an entity printed in full")
    ap.add_argument("--catalogs", action="store_true", help="add the catalog tables of the entities printed in full")
    ap.add_argument("--legend", action="store_true", help="print first the legend lines that this slice needs")
    ap.add_argument("--model", default=str(MODEL_DIR), help="model folder")
    args = ap.parse_args()
    if not args.names and not args.module:
        ap.error("name at least one entity or one --module")
    model = amx2lib.load_model(args.model, check_rules=args.rules)
    errors = amx2lib.errors_after_known(model)
    if errors:
        for issue in errors:
            print(issue, file=sys.stderr)
        print("FAIL: the model has validation errors; no slice was made", file=sys.stderr)
        return 1
    try:
        depth = None if args.depth == "all" else int(args.depth)
        text, full, stubs = make_slice(model, args.names, args.module, depth, args.referrers, args.meaning, args.rules,
                                       args.decisions, args.catalogs, args.legend)
    except (amx2lib.AmxError, ValueError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    sys.stdout.write(text)
    print(f"slice: {len(full)} entities in full, {len(stubs)} stub lines", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
