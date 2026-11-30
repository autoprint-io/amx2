"""Every example of the specification is run against the library.

A block marked `examples` holds lines `accept KIND: TEXT` (read with no finding, written back unchanged)
and `reject KIND CODE: TEXT` (gives the error CODE). <TAB> and <LF> stand for a tab and a line break.
"""
import re
import unittest

from helpers import ROOT, amx2lib

SPEC = (ROOT / "spec" / "AMX-2-SPEC.md").read_text(encoding="utf-8")
LINE_RE = re.compile(r"(accept|reject) ([a-z_]+)(?: ([a-z_]+))?: (.*)\Z")


def spec_examples():
    out = []
    for block in re.findall(r"```examples\n(.*?)```", SPEC, re.S):
        for line in block.splitlines():
            m = LINE_RE.match(line)
            if not m:
                raise AssertionError(f"malformed example line: {line!r}")
            verdict, kind, code, text = m.groups()
            out.append((verdict, kind, code, text.replace("<TAB>", "\t").replace("<LF>", "\n"), line))
    return out


def findings(kind, text):
    """(codes found, canonical text or None)."""
    try:
        if kind == "type":
            parsed = amx2lib.parse_type(text)
            written = amx2lib.type_to_amx2(parsed)
            return ([] if written == text else ["non_canonical"]), written
        if kind == "field":
            parsed = amx2lib.parse_field(text)
            written = amx2lib.field_to_amx2(parsed)
            return ([] if written == text else ["non_canonical"]), written
        if kind == "entity":
            entity = amx2lib.parse_entity_line(text)
            codes = [p.code for p in entity.pop("problems")]
            written = amx2lib.entity_to_line(entity)
            if not codes and written != text:
                codes.append("non_canonical")
            return codes, written
    except amx2lib.AmxError as exc:
        return [exc.code], None
    if kind == "structure":
        doc = amx2lib.parse_text(text)
        return [i.code for i in doc.issues], doc.text()
    value, issues = amx2lib.parse_file(kind, text, "example")
    return [i.code for i in issues if i.severity == "error"], amx2lib.write_file(kind, value)


class SpecExamples(unittest.TestCase):
    def test_there_are_examples_for_every_file_kind(self):
        kinds = {kind for _, kind, _, _, _ in spec_examples()}
        for kind in ("type", "field", "entity", "structure", "index", "entity_meaning", "field_meaning", "rules", "decisions", "checks", "basis", "catalog"):
            self.assertIn(kind, kinds)
        self.assertGreater(len(spec_examples()), 100)

    def test_every_example_gives_the_stated_result(self):
        for verdict, kind, code, text, line in spec_examples():
            with self.subTest(example=line):
                codes, written = findings(kind, text)
                if verdict == "accept":
                    self.assertEqual(codes, [], f"{line}: expected no finding")
                    self.assertEqual(written, text, f"{line}: the writer must give the same text")
                else:
                    self.assertIn(code, codes, f"{line}: expected {code}")

    def test_every_error_code_of_the_library_is_in_section_13_and_back(self):
        section = SPEC[SPEC.index("## 13. Validation"):]
        listed = set(re.findall(r"`([a-z_]+)`", section))
        self.assertEqual(listed, set(amx2lib.ERROR_CODES))
        sources = "".join((ROOT / "tools" / name).read_text(encoding="utf-8") for name in ("amx2lib.py", "amx2prose.py", "amx2data.py"))
        used = set(re.findall(r'(?:Issue|AmxError|Finding|fail)\(\s*"([a-z_]+)"', sources))
        used |= set(re.findall(r'(?:code|code_name) = "([a-z_]+)"', sources))
        self.assertEqual(used - set(amx2lib.ERROR_CODES) - {"internal", "unknown_name", "not_exportable", "unsupported_input"}, set())

    def test_the_extended_legends_are_consistent(self):
        extended = (ROOT / "spec" / "legend-amx2-extended.txt").read_text(encoding="utf-8")
        self.assertTrue(extended.startswith((ROOT / "spec" / "legend-amx2.txt").read_text(encoding="utf-8")))
        self.assertIn(extended, SPEC)
        self.assertIn((ROOT / "spec" / "legend-amx2-data.txt").read_text(encoding="utf-8"), SPEC)
        self.assertEqual(len(extended.splitlines()), len(amx2lib.STRUCTURE_LEGEND_FEATURES))
        self.assertEqual(len((ROOT / "spec" / "legend-amx2-data.txt").read_text(encoding="utf-8").splitlines()), len(amx2lib.DATA_LEGEND_FEATURES))


if __name__ == "__main__":
    unittest.main()
