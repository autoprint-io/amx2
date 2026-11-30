"""Count o200k_base tokens.

First choice: the Python package `tiktoken` from the project virtual environment (.venv).
`tiktoken` downloads its o200k_base table from openaipublic.blob.core.windows.net the first time.
When that download is not possible, the counter uses the npm package `js-tiktoken`, which ships
the same o200k_base table, through Node (tools/node_o200k; run `npm install` there once).
"""
import json
import subprocess
from pathlib import Path

NODE_DIR = Path(__file__).resolve().parent / "node_o200k"


def _count_with_python_tiktoken(texts):
    import tiktoken  # noqa: imported here so that the Node path works without it
    encoding = tiktoken.get_encoding("o200k_base")
    return {label: len(encoding.encode(text)) for label, text in texts.items()}


def _count_with_node(texts):
    result = subprocess.run(["node", "count_o200k.mjs"], cwd=str(NODE_DIR), input=json.dumps(texts).encode("utf-8"),
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    if result.returncode != 0:
        raise RuntimeError("node js-tiktoken counter failed: " + result.stderr.decode("utf-8", "replace")[:400])
    return json.loads(result.stdout.decode("utf-8"))


def cross_check(texts):
    """Counts with both counters when both are usable. Returns (both usable, counts equal)."""
    try:
        first = _count_with_python_tiktoken(texts)
        second = _count_with_node(texts)
    except Exception:
        return False, None
    return True, first == second


def count_o200k(texts):
    """Returns (counts, backend, note). `texts` is {label: text}."""
    try:
        return _count_with_python_tiktoken(texts), "python tiktoken (o200k_base)", ""
    except Exception as exc:  # no package, or no network access to the encoding table
        reason = f"{type(exc).__name__}: {str(exc)[:160]}"
    counts = _count_with_node(texts)
    return counts, "npm js-tiktoken 1.0.21 (o200k_base) through Node", f"Python tiktoken was not usable here ({reason})"
