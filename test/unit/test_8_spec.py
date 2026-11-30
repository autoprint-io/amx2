"""The specification and the legend files must say the same thing as the tools."""
import re
import unittest

from helpers import MODEL_DIR, ROOT, amx2lib

SPEC = (ROOT / "spec" / "AMX-2-SPEC.md").read_text(encoding="utf-8")


class Spec(unittest.TestCase):
    def test_spec_holds_the_legend_word_for_word(self):
        self.assertIn((ROOT / "spec" / "legend-amx2.txt").read_text(encoding="utf-8"), SPEC)
        self.assertIn((ROOT / "spec" / "legend-amx2-slice-note.txt").read_text(encoding="utf-8"), SPEC)

    def test_legend_shows_the_written_id_and_has_no_rule_for_an_unwritten_one(self):
        legend = (ROOT / "spec" / "legend-amx2.txt").read_text(encoding="utf-8")
        self.assertTrue(legend.startswith("AMX/2. One entity per line: Name: id id, field type, field type, ...\n"))
        self.assertNotIn("unwritten", legend)
        self.assertNotIn("unwritten first field", SPEC)
        pattern_line = amx2lib.parse_entity_line("Name: id id, field text, other text")
        self.assertEqual(pattern_line["problems"], [])

    def test_legend_lists_exactly_the_primitives_of_the_tools(self):
        legend = (ROOT / "spec" / "legend-amx2.txt").read_text(encoding="utf-8")
        listed = re.search(r"primitives: ([a-z_ ]+)\.", legend).group(1).split()
        self.assertEqual(listed, list(amx2lib.PRIMITIVES))

    def test_examples_in_the_spec_are_valid(self):
        model = amx2lib.load_model(MODEL_DIR)
        for name in ("Quote", "QuoteRevision"):
            self.assertIn(amx2lib.entity_to_line(model.entities[name]), SPEC)
        examples = re.findall(r"^(E[0-9]{4}) (\w+)$", SPEC, re.M)
        self.assertEqual(len(examples), 2)
        for uid, name in examples:
            self.assertEqual(model.provenance[uid]["name"], name)
        self.assertIn(f"%last_uid={model.provenance_header['last_uid']}\n", SPEC)
        for example in ("text[][]", "set[a|b][]", "map[text,Quote[]]", "oneof[Quote,text]", "(a|b)[]", "|standard", "set[json|pdf|text]", "map[text,a|b]"):
            self.assertEqual(amx2lib.type_to_amx2(amx2lib.parse_type(example)), example)
        with self.assertRaises(amx2lib.AmxError):
            amx2lib.parse_type("a|b[]")

    def test_every_error_code_in_the_spec_exists_in_the_library(self):
        library = (ROOT / "tools" / "amx2lib.py").read_text(encoding="utf-8")
        section = SPEC[SPEC.index("## 13. Validation"):]
        codes = set(re.findall(r"`([a-z_]+)`", section))
        self.assertGreater(len(codes), 40)
        for code in codes:
            self.assertIn(f'"{code}"', library, code)

    def test_rule_examples_in_the_spec_type_check(self):
        model = amx2lib.load_model(MODEL_DIR)
        block = re.search(r"```\n(AMX/2 rules\n.*?)```", SPEC, re.S).group(1)
        meta, rules, issues = amx2lib.parse_rules_amx2(block)
        self.assertEqual(issues + amx2lib.check_rules(meta, rules, model), [])
        self.assertEqual(len(rules), 4)
        in_model = {r["id"]: (r["predicate"], r["args"]) for r in model.rules["rules"]}
        for rule in rules:   # the examples are rules of the example model
            self.assertEqual(in_model[rule["id"]], (rule["predicate"], rule["args"]))


if __name__ == "__main__":
    unittest.main()
