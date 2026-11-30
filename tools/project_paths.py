"""Default places of the project files. Every tool accepts other paths on its command line."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC_DIR = ROOT / "spec"
EXAMPLES_DIR = ROOT / "examples"
TEST_DIR = ROOT / "test"
GENERATED_DIR = ROOT / "reports"
# A tool run without a model folder works on the current folder.
MODEL_DIR = Path(".")
