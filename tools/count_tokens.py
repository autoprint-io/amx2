#!/usr/bin/env python3
"""Count the o200k_base tokens of one or more files, for example a legend, a slice or a module file.

Usage:  python3 tools/count_tokens.py FILE [FILE ...]          (use - to read standard input)

It uses the Python package tiktoken when it is installed (pip install tiktoken), and otherwise the npm
package js-tiktoken through Node (run `npm install` once in tools/node_o200k). It prints one line per
file: the number of tokens and the file name, then the counter it used.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from token_counter import count_o200k  # noqa: E402


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    texts = {}
    for name in sys.argv[1:]:
        texts[name] = sys.stdin.read() if name == "-" else Path(name).read_text(encoding="utf-8")
    counts, backend, note = count_o200k(texts)
    for name in sys.argv[1:]:
        print(f"{counts[name]:>8}  {name}")
    print(f"counter: {backend}" + (f"; {note}" if note else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
