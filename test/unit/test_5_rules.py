"""Predicate rules (rules.proposal.txt): grammar, type check against the model, and the validator."""
import unittest

from helpers import MODEL_DIR, amx2lib, copy_model, run_tool

HEADER = "AMX/2 rules\n%status=proposal\n%for=example.trade@1.0\n"


class Rules(unittest.TestCase):
    def setUp(self):
        self.model = amx2lib.load_model(MODEL_DIR)

    def check(self, rule_line):
        """Type-check one rule line; returns the error code or None."""
        meta, rules, issues = amx2lib.parse_rules_amx2(HEADER + rule_line + "\n")
        if issues:
            return issues[0].code
        issues = amx2lib.check_rules(meta, rules, self.model)
        return issues[0].code if issues else None

    def test_the_example_rules_type_check(self):
        self.assertEqual(self.model.errors(), [])
        self.assertEqual(len(self.model.rules["rules"]), 6)
        self.assertEqual(run_tool("check_rules.py", MODEL_DIR).returncode, 0)

    def test_rules_file_round_trips(self):
        text = (MODEL_DIR / "rules.proposal.txt").read_text(encoding="utf-8")
        meta, rules, issues = amx2lib.parse_rules_amx2(text)
        self.assertEqual(issues, [])
        self.assertEqual(amx2lib.rules_to_amx2_text(meta, rules), text)

    def test_accepted_and_rejected_rules(self):
        cases = [
            ("R1: unique(Quote, customer, status)", None),
            ("R1: unique(Quote, id)", None),
            ("R1: same(Quote.current_revision.quote.id, Quote.id)", None),
            ("R1: positive(QuoteLine.quantity)", None),
            ("R1: nonnegative(Material.width)", None),
            ("R1: not_before(Invoice.issued_at, Invoice.order.ordered_at)", None),
            ("R1: unique(Quote)", "rule_unknown_entity"),
            ("R1: unique(Ghost, id)", "rule_unknown_entity"),
            ("R1: unique(Quote, customer, customer)", "rule_bad_arguments"),
            ("R1: unique(Quote, client)", "rule_unknown_field"),
            ("R1: positive(Quote.status)", "rule_type_mismatch"),
            ("R1: positive(QuoteLine.quantity, QuoteLine.unit_price)", "rule_bad_arguments"),
            ("R1: positive(Quote.status.code)", "rule_bad_path"),
            ("R1: same(Quote.customer, Invoice.order)", "rule_bad_arguments"),
            ("R1: same(SalesOrder.customer, SalesOrder.number)", "rule_type_mismatch"),
            ("R1: not_before(QuoteRevision.revision, QuoteRevision.revision)", "rule_type_mismatch"),
            ("R1: sorted(Quote.customer)", "rule_unknown_predicate"),
            ("this is not a rule", "rule_syntax"),
        ]
        for line, code in cases:
            with self.subTest(rule=line):
                self.assertEqual(self.check(line), code)

    def test_broken_rules_file_is_rejected_by_the_validator(self):
        folder = copy_model(self)
        path = folder / "rules.proposal.txt"
        good = path.read_text(encoding="utf-8")
        cases = {
            "rule_unknown_field": good.replace("unique(QuoteRevision, quote, revision)", "unique(QuoteRevision, quote, version)"),
            "rule_type_mismatch": good.replace("positive(QuoteLine.quantity)", "positive(QuoteLine.options)"),
            "duplicate_rule": good + "R001: unique(Material, name)\n",
            "rule_syntax": good + "this is not a rule\n",
            "rule_bad_header": good.replace("%for=example.trade@1.0", "%for=example.trade@0.9"),
            "rule_unknown_predicate": good + "R099: sorted(Quote.customer)\n",
        }
        for code, text in cases.items():
            with self.subTest(code=code):
                self.assertNotEqual(text, good)
                path.write_text(text, encoding="utf-8")
                self.assertIn(code, [i.code for i in amx2lib.load_model(folder).errors()])
                self.assertEqual(run_tool("check_rules.py", folder).returncode, 1)
                self.assertEqual(run_tool("validate_model.py", folder).returncode, 1)

    def test_optional_carried_from_header(self):
        folder = copy_model(self)
        path = folder / "rules.proposal.txt"
        path.write_text(path.read_text(encoding="utf-8").replace("%for=example.trade@1.0\n", "%for=example.trade@1.0\n%carried_from=example.trade@0.9\n"), encoding="utf-8")
        self.assertEqual(amx2lib.load_model(folder).errors(), [])

    def test_rule_that_breaks_after_a_model_change_is_caught(self):
        folder = copy_model(self)
        path = folder / "modules" / "commercial.amx2"
        path.write_text(path.read_text(encoding="utf-8").replace("revision int,", "version int,"), encoding="utf-8")
        self.assertIn("rule_unknown_field", [i.code for i in amx2lib.load_model(folder).errors()])

    def test_missing_rules_file_is_reported_not_passed(self):
        folder = copy_model(self)
        (folder / "rules.proposal.txt").unlink(missing_ok=True)
        self.assertEqual(run_tool("check_rules.py", folder).returncode, 2)

    def test_each_rule_fails_when_its_first_field_is_removed_from_the_model(self):
        """The type check is real: damage the model under each rule and the rule must be reported."""
        for rule in self.model.rules["rules"]:
            with self.subTest(rule=rule["id"]):
                entity_name = rule["args"][0].split(".")[0]
                field_name = rule["args"][1] if rule["predicate"] == "unique" else rule["args"][0].split(".")[1]
                entities = {name: dict(e, fields=[f for f in e["fields"] if not (name == entity_name and f["name"] == field_name)])
                            for name, e in self.model.entities.items()}
                with self.assertRaises(amx2lib.AmxError):
                    amx2lib.check_rule(rule, entities)


if __name__ == "__main__":
    unittest.main()
