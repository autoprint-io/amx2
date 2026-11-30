"""Shared helpers of the unit tests."""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
TOOLS = ROOT / "tools"
sys.path.insert(0, str(TOOLS))

import amx2lib  # noqa: E402
import project_paths  # noqa: E402

# The two example models: a registered model in the base notation, and an unregistered one in the extended notation.
MODEL_DIR = ROOT / "examples" / "trade"
SHOP = ROOT / "examples" / "shop"


def copy_model(test):
    """A private copy of the base example model that the test may damage."""
    folder = Path(tempfile.mkdtemp(prefix="amx2-test-"))
    test.addCleanup(shutil.rmtree, folder, True)
    target = folder / "model"
    shutil.copytree(MODEL_DIR, target)
    return target


def replace_in(path, old, new, count=1):
    text = Path(path).read_text(encoding="utf-8")
    if text.count(old) < 1:
        raise AssertionError(f"text to replace not found in {path}: {old!r}")
    Path(path).write_text(text.replace(old, new, count), encoding="utf-8")


def error_codes(folder):
    return [issue.code for issue in amx2lib.load_model(folder).errors()]


def run_tool(name, *args):
    return subprocess.run([sys.executable, str(TOOLS / name), *map(str, args)], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
