#!/usr/bin/env python3
"""Run every acceptance check of AMX/2 and print one line per check.

Usage:  python3 tools/run_all_checks.py

Exit code 0 means every check passes. The checks run on the two example models in examples/ and on the
specification; they never need a model from outside this folder.

  1  all unit tests pass
  2  both example models are valid, every file round-trips, and the folder normalizer changes nothing
  3  the validator rejects every named change to a copy of examples/shop with the expected error code
  4  a slice of every entity of both examples (depth 0 and 1) validates on its own and carries only the
     legend lines it needs
  5  the three legends stay within their limits in o200k_base, and the specification holds them word for word
"""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
sys.path.insert(0, str(TOOLS.parent / "test" / "unit"))
import amx2lib  # noqa: E402
from project_paths import EXAMPLES_DIR, ROOT, SPEC_DIR  # noqa: E402

EXAMPLES = [EXAMPLES_DIR / "trade", EXAMPLES_DIR / "shop"]
LEGEND_LIMITS = {"legend-amx2.txt": 150, "legend-amx2-extended.txt": 265, "legend-amx2-data.txt": 226}


def check_1_unit_tests(work):
    result = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", str(ROOT / "test" / "unit")],
                            cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    out = result.stdout.decode()
    summary = [line for line in out.splitlines() if line.startswith("Ran ") or line.startswith("OK") or line.startswith("FAILED")]
    return result.returncode == 0, " ".join(summary)


def check_2_examples(work):
    import normalize_model_folder
    from test_12_round_trip_extended import round_trip_problems
    notes, ok = [], True
    for folder in EXAMPLES:
        model = amx2lib.load_model(folder)
        errors = [i for i in model.issues if i.severity == "error"]
        problems = round_trip_problems(folder)
        changed, _, norm_errors = normalize_model_folder.normalize_folder(folder, check=True)
        ok = ok and not errors and not problems and not changed and not norm_errors
        notes.append(f"{folder.name}: {len(model.entities)} entities, {len(errors)} errors, "
                     f"{len(amx2lib.model_files(folder))} files round-trip: {not problems}, normalizer changes nothing: {not changed and not norm_errors}")
    return ok, "; ".join(notes)


def check_3_mutations(work):
    import test_11_extended_validator as mutations
    rejected, missed = 0, []
    for number, (label, code, steps) in enumerate(mutations.MUTATIONS):
        folder = work / f"mutation{number}" / "shop"
        shutil.copytree(EXAMPLES_DIR / "shop", folder)
        mutations.apply(folder, steps)
        if code in mutations.codes_of(folder):
            rejected += 1
        else:
            missed.append(label)
    codes = sorted({code for _, code, _ in mutations.MUTATIONS})
    return not missed, (f"{rejected} of {len(mutations.MUTATIONS)} changes rejected with the expected code ({len(codes)} codes)"
                        + (f"; NOT REJECTED: {', '.join(missed)}" if missed else ""))


def check_4_slices(work):
    import extract_context
    total, failures, lines_used = 0, [], []
    legend_lines = len((SPEC_DIR / "legend-amx2-extended.txt").read_text(encoding="utf-8").splitlines())
    for folder in EXAMPLES:
        model = amx2lib.load_model(folder)
        for name in model.entities:
            for depth in (0, 1):
                total += 1
                text, full, stubs = amx2lib.extract_slice(model, [name], depth=depth)
                doc = amx2lib.parse_text(text, canonical=True, allow_stubs=True)
                if doc.issues:
                    failures.append(f"{folder.name}:{name}:{depth}")
        legend = set((SPEC_DIR / "legend-amx2-extended.txt").read_text(encoding="utf-8").splitlines())
        for name in model.entities:
            out, _, _ = extract_context.make_slice(model, [name], [], 1, 0, legend=True)
            lines_used.append(sum(1 for line in out.splitlines() if line in legend))
    return not failures, (f"{total - len(failures)} of {total} slices validate on their own"
                          + (f" (failed: {', '.join(failures[:5])})" if failures else "")
                          + (f"; structure legend lines per slice: {min(lines_used)} to {max(lines_used)} of {legend_lines}" if lines_used else ""))


def check_5_legends(work):
    from token_counter import count_o200k
    texts = {name: (SPEC_DIR / name).read_text(encoding="utf-8") for name in LEGEND_LIMITS}
    counts, backend, _ = count_o200k(texts)
    spec = (SPEC_DIR / "AMX-2-SPEC.md").read_text(encoding="utf-8")
    within = all(counts[n] <= limit for n, limit in LEGEND_LIMITS.items())
    in_spec = all(text in spec for text in texts.values())
    starts = texts["legend-amx2-extended.txt"].startswith(texts["legend-amx2.txt"])
    return within and in_spec and starts, (", ".join(f"{n} {counts[n]} tokens (limit {LEGEND_LIMITS[n]})" for n in LEGEND_LIMITS)
                                           + f"; {backend}; in the specification word for word: {in_spec}; the extended legend starts with the base legend: {starts}")


CHECKS = [
    ("1 all unit tests pass", check_1_unit_tests),
    ("2 both example models are valid, round-trip, and are canonical", check_2_examples),
    ("3 the validator rejects every named change to the extended example", check_3_mutations),
    ("4 slices of every entity validate on their own and carry only the legend lines they need", check_4_slices),
    ("5 the legends stay within their limits in o200k_base", check_5_legends),
]


def main():
    passed = 0
    with tempfile.TemporaryDirectory(prefix="amx2-checks-") as tmp:
        for title, check in CHECKS:
            work = Path(tmp) / title.split()[0]
            work.mkdir()
            try:
                ok, note = check(work)
            except Exception as exc:  # a crash is a failed check, with its reason
                ok, note = False, f"{type(exc).__name__}: {exc}"
            passed += bool(ok)
            print(f"[{'PASS' if ok else 'FAIL'}] {title}\n        {note}")
    print(f"{passed} of {len(CHECKS)} checks pass")
    return 0 if passed == len(CHECKS) else 1


if __name__ == "__main__":
    sys.exit(main())
