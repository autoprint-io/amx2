"""Every rule of the grammars of spec/AMX-2-SPEC.md has at least one input that must be accepted and one
that must be rejected, with the expected error code. The test also checks that this table names every
rule that the specification defines, so that a new grammar rule cannot be added without tests."""
import re
import shutil
import tempfile
import unittest
from pathlib import Path

from helpers import ROOT, amx2lib

SPEC = (ROOT / "spec" / "AMX-2-SPEC.md").read_text(encoding="utf-8")
SMALL_MODEL = "$m\nA: id id, b int, c A, d instant, e instant\n"
PROVENANCE = "AMX/2 provenance\n%last_uid=E0002\n"
INDEX_HEADER = "AMX/2 index\n%catalog=c\n%version=1\n%status=proposal\n"
RULES_HEADER = "AMX/2 rules\n%status=proposal\n%for=c@1\n"


def run(kind, text):
    """Codes of the errors that the library gives for `text` read as `kind`, plus non_canonical when the
    writer does not give the same text back."""
    try:
        if kind == "type":
            return [] if amx2lib.type_to_amx2(amx2lib.parse_type(text)) == text else ["non_canonical"]
        if kind == "field":
            return [] if amx2lib.field_to_amx2(amx2lib.parse_field(text)) == text else ["non_canonical"]
        if kind == "entity":
            entity = amx2lib.parse_entity_line(text)
            codes = [p.code for p in entity.pop("problems")]
            return codes or ([] if amx2lib.entity_to_line(entity) == text else ["non_canonical"])
    except amx2lib.AmxError as exc:
        return [exc.code]
    if kind in ("structure", "module"):
        doc = amx2lib.parse_text(text, allow_stubs=(kind == "structure"))
        return [i.code for i in doc.issues] or ([] if doc.text() == text else ["non_canonical"])
    if kind == "rule_check":
        meta, rules, issues = amx2lib.parse_rules_amx2(RULES_HEADER + text)
        model = amx2lib.parse_text(SMALL_MODEL)
        codes = [i.code for i in issues]
        for rule in rules:
            try:
                amx2lib.check_rule(rule, model.entities)
            except amx2lib.AmxError as exc:
                codes.append(exc.code)
        return codes
    if kind == "catalog_model":
        return catalog_model_codes(text)
    value, issues = amx2lib.parse_file(kind, text, "x")
    codes = [i.code for i in issues if i.severity == "error"]
    return codes or ([] if amx2lib.write_file(kind, value) == text else ["non_canonical"])


def catalog_model_codes(catalog_text):
    """Codes of the errors of a small model folder with one entity E and the given catalog file."""
    folder = Path(tempfile.mkdtemp(prefix="amx2-grammar-"))
    try:
        (folder / "modules").mkdir()
        (folder / "catalogs").mkdir()
        (folder / "index.txt").write_text("E m\n", encoding="utf-8")
        (folder / "modules" / "m.amx2").write_text("$m\nE: id id readable, name text\n", encoding="utf-8")
        (folder / "meaning.tsv").write_text("E\tAn example.\tunreviewed\n", encoding="utf-8")
        (folder / "catalogs" / "c.amx2").write_text(catalog_text, encoding="utf-8")
        return [i.code for i in amx2lib.load_model(folder).errors()]
    finally:
        shutil.rmtree(folder, ignore_errors=True)


# rule -> (kind, [accepted inputs], [(rejected input, expected error code)])
RULES = {
    # structure (section 4.1)
    "module-file": ("module", ["$m\nA: id id\n"], [("$m\n\nA: id id\n", "non_canonical"), ("$m\nA: ...\n", "stub_not_allowed")]),
    "text": ("structure", ["$m\nA: id id, b B\n$n\nB: ...\n"], [("A: id id\n", "entity_outside_module")]),
    "module-line": ("structure", ["$sales_2\nA: id id\n"], [("$Sales Order\nA: id id\n", "syntax_error")]),
    "stub-line": ("structure", ["$m\nA: id id, b B\nB: ...\n"], [("$m\nA: id id, b B\nB: ..\n", "syntax_error")]),
    "entity-line": ("entity", ["Party: id id, name text"], [("Party id id", "syntax_error"), ("Party: id id,  name text", "non_canonical")]),
    "identity": ("entity", ["C: key(a), a text", "S: value, a text", "P: id id"], [("C: keys(a), a text", "syntax_error"), ("C: a text", "missing_id_field")]),
    "id-field": ("entity", ["P: id id readable"], [("P: id id?", "bad_id_field"), ("P: id id nonempty", "bad_id_field")]),
    "key": ("entity", ["C: key(a,b), a text, b int"], [("C: key(a,b,), a text, b int", "syntax_error"), ("C: key(a), a text[]", "bad_key")]),
    "unique-group": ("entity", ["R: id id, a text, b text, unique(a,b)"], [("R: id id, a text, unique(a)", "bad_unique")]),
    "field": ("field", ["x int? in mm >= 0 <= 10 = 1", "/x Material?"], [("x", "syntax_error"), ("x: text", "syntax_error")]),
    "bounds": ("field", ["x int >= 0 <= 10", "x int < 10"], [("x int <= 10 <= 20", "bad_bound"), ("x int > 10 < 3", "bad_bound")]),
    "lower": ("field", ["x int > -5", "x decimal >= 0.25"], [("x int => 5", "syntax_error")]),
    "upper": ("field", ["x decimal < 2.5", "x int <= 0"], [("x decimal << 2", "syntax_error")]),
    "type": ("type", ["Quote[][]", "set[a|b][]"], [("Quote[", "malformed_collection"), ("[Quote]", "malformed_collection")]),
    "element": ("type", ["oneof[Quote,text]", "map[text,Quote[]]"], [("oneof[Quote]", "malformed_collection"), ("set[text,int]", "malformed_collection")]),
    "enum": ("type", ["a|b|c", "GET|POST"], [("a|b|a", "duplicate_enum_option"), ("a||b", "syntax_error")]),
    "one-value-enum": ("type", ["(half_up)", "|text", "|GET"], [("half_up", "unknown_primitive"), ("(text)", "non_canonical")]),
    "default": ("field", ['x text = "a, b"', "x a|b = b", "x int = -3"], [("x text = abc", "bad_default"), ("x a|b = c", "bad_default")]),
    "number": ("field", ["x decimal >= -0.5", "x decimal = 12"], [("x decimal >= 1e3", "bad_bound"), ("x decimal >= 1.50", "non_canonical")]),
    "unit": ("field", ["x decimal in g/m2", "x int in currency_minor_unit"], [("x decimal in 2m", "bad_unit"), ("x decimal in mm in m", "bad_unit")]),
    "unit-start": ("field", ["x decimal in °C", "x decimal in %"], [("x decimal in /h", "bad_unit")]),
    "unit-char": ("field", ["x decimal in workload_unit/h"], [("x decimal in m-2", "bad_unit")]),
    "check-name": ("field", ["x text iso_3166_1", "x text bcp_47 nonempty"], [("x text Nonempty", "syntax_error"), ("x text in", "bad_unit")]),
    "primitive": ("type", ["local_date", "type_ref"], [("date", "unknown_primitive")]),
    "entity-name": ("entity", ["Party_2: id id"], [("party: id id", "bad_entity_name")]),
    "name": ("structure", ["$sales_2\nA: id id\n"], [("$2sales\nA: id id\n", "syntax_error")]),
    "field-name": ("field", ["_x text"], [("2x text", "syntax_error")]),
    "value": ("type", ["draft|sent"], [("draft|2sent", "syntax_error")]),
    "quoted-string": ("field", ['x text = "a \\"b\\""'], [('x text = "abc', "syntax_error")]),
    # index (section 5)
    "index-file": ("index", ["Party partners\n", INDEX_HEADER + "Party partners\n"], [("Party\n", "syntax_error")]),
    "index-header": ("index", [INDEX_HEADER + "A m\n"], [("AMX/2 index\n%catalog=c\n%version=1\nA m\n", "bad_header")]),
    "module-name": ("index", ["Party sales_2\n"], [("Party sales-2\n", "syntax_error")]),
    "word": ("index", ["AMX/2 index\n%catalog=c\n%version=0.17.0\n%status=proposal\nA m\n"], [("AMX/2 index\n%catalog=c\n%version=0 17\n%status=proposal\nA m\n", "syntax_error")]),
    # meaning files (section 6)
    "entity-meaning-file": ("entity_meaning", ["Party\tA person.\tunreviewed\n"], [("Party\tA person.\tunreviewed\textra\n", "syntax_error")]),
    "base-meaning-file": ("entity_meaning", ["entity\treview\tmeaning\nParty\treviewed\tA person.\n"], [("entity\treview\tmeaning\nParty\tA person.\treviewed\n", "bad_review_state")]),
    "extended-meaning-file": ("entity_meaning", ["Party\tA person.\treviewed\n"], [("party\tA person.\treviewed\n", "syntax_error")]),
    "review": ("entity_meaning", ["Party\tA person.\treviewed\n"], [("Party\tA person.\tdone\n", "bad_review_state")]),
    "cell": ("entity_meaning", ["Party\tA person, or a firm.\tunreviewed\n"], [("Party\t\tunreviewed\n", "syntax_error")]),
    "cell-start": ("entity_meaning", ["Party\tA.\tunreviewed\n"], [("Party\t A person.\tunreviewed\n", "non_canonical")]),
    "cell-character": ("entity_meaning", ["Party\tA back\\slash stays as it is.\tunreviewed\n"], [("Party\tA\ttab.\tunreviewed\n", "syntax_error")]),
    "field-meaning-file": ("field_meaning", ["Party.name\tThe known name.\tunreviewed\n"], [("Party.name\tThe known name.\n", "syntax_error")]),
    "field-key": ("field_meaning", ["*.active\tFalse keeps history.\tunreviewed\n"], [("Party.name.x\tThe known name.\tunreviewed\n", "syntax_error")]),
    # provenance (section 7)
    "provenance-file": ("provenance", [PROVENANCE + "E0001 Party\nE0002 - retired:Old\n"], [("AMX/2 provenance\nE0001 Party\n", "bad_header")]),
    "provenance-line": ("provenance", [PROVENANCE + "E0001 Party\n"], [(PROVENANCE + "E0001 Party #13\n", "syntax_error"), (PROVENANCE + "E0001 -\n", "syntax_error")]),
    "uid": ("provenance", [PROVENANCE + "E10000 Party\n"], [(PROVENANCE + "E01 Party\n", "syntax_error")]),
    # predicate rules (section 8.1)
    "rules-file": ("predicate_rules", [RULES_HEADER + "R001: positive(A.b)\n"], [("%status=proposal\nR001: positive(A.b)\n", "bad_header")]),
    "rule-line": ("rule_check", ["R001: positive(A.b)\n"], [("R001 positive(A.b)\n", "rule_syntax")]),
    "rule-name": ("rule_check", ["R_1: positive(A.b)\n"], [("1R: positive(A.b)\n", "rule_syntax")]),
    "predicate": ("rule_check", ["R1: not_before(A.d, A.e)\n"], [("R1: Positive(A.b)\n", "rule_syntax"), ("R1: bigger(A.b)\n", "rule_unknown_predicate")]),
    "argument": ("rule_check", ["R1: unique(A, b)\n"], [("R1: unique(A, )\n", "rule_syntax")]),
    "path": ("rule_check", ["R1: positive(A.c.c.b)\n"], [("R1: positive(A)\n", "rule_unknown_entity"), ("R1: positive(A.b.c)\n", "rule_bad_path")]),
    # prose rules, decisions, checks, basis (sections 8.2 to 8.5)
    "rule-file": ("rules", ["a_rule\tA, B.c\tTitle\tText.\n"], [("a_rule\tA\tTitle\n", "syntax_error")]),
    "rule-id": ("rules", ["a_1\tA\tTitle\tText.\n"], [("A1\tA\tTitle\tText.\n", "bad_rule_id")]),
    "scope": ("rules", ["a\tA, B.c\tTitle\tText.\n"], [("a\tA,B\tTitle\tText.\n", "non_canonical"), ("a\t\tTitle\tText.\n", "syntax_error")]),
    "scope-name": ("rules", ["a\tA.b\tTitle\tText.\n"], [("a\ta.b\tTitle\tText.\n", "syntax_error")]),
    "decision-file": ("decisions", ["D001\tagreed\t\tText.\n"], [("D001\tagreed\tText.\n", "syntax_error")]),
    "decision-id": ("decisions", ["D120\tproposed\tA\tText.\n"], [("D0001\tagreed\t\tText.\n", "bad_decision_id")]),
    "status": ("decisions", ["D001\tproposed\t\tText.\n"], [("D001\topen\t\tText.\n", "bad_decision_status")]),
    "checks-file": ("checks", ["nonempty\tNot empty.\n"], [("nonempty\tNot empty.\tx\n", "syntax_error")]),
    "basis-file": ("basis", ["A.b\tadapted_standard\n"], [("*.b\tadapted_standard\n", "syntax_error")]),
    "basis": ("basis", ["A.b\tadapted_standard\n", "A.b\tsupplier_catalog\n"], [("A.b\tAdapted\n", "bad_basis"), ("A.b\tadapted standard\n", "bad_basis")]),
    # catalogs (section 9.1)
    "catalog-file": ("catalog", ["$c\n@T: id id readable\na\n"], [("c\n@T: id id readable\na\n", "catalog_bad_file")]),
    "table": ("catalog", ["$c\n@T: id id readable\na\nb\n"], [("$c\n@T: id id readable\n", "catalog_empty_table")]),
    "header": ("catalog", ["$c\n@T: id id readable, n int\na, 1\n"], [("$c\n@T id id readable\na\n", "syntax_error")]),
    "column": ("catalog", ["$c\n@T: id id readable, n int >= 0 = 1\na\n", "$c\n@E: id, name\na, b\n"], [("$c\n@T: id id readable, n int =\na\n", "syntax_error")]),
    "column-def": ("catalog", ["$c\n@T: id id readable, f decimal? in mm > 0\na, -\n"], [("$c\n@T: id id readable, f decimal in\na, 1\n", "bad_unit")]),
    "column-name": ("catalog", ["$c\n@T: id id readable, _x text\na, b\n"], [("$c\n@T: id id readable, 2x\na, b\n", "syntax_error")]),
    "constant": ("catalog", ['$c\n@T: id id readable, n text = "a b"\na\n'], [('$c\n@T: id id readable, n text = a"b\na\n', "syntax_error")]),
    "bare-constant": ("catalog", ["$c\n@T: id id readable, n text = a-b@1\na\n"], [("$c\n@T: id id readable, n text = (a)\na\n", "syntax_error")]),
    "record-line": ("catalog", ["$c\n@T: id id readable, n text\na, b\n"], [("$c\n@T: id id readable, n text\na,, b\n", "syntax_error"), ("$c\n@T: id id readable, n text\na,b\n", "non_canonical")]),
    "cell-value": ("catalog", ["$c\n@T: id id readable, n text\na, -\n"], [('$c\n@T: id id readable, n text\na, "b"c\n', "syntax_error")]),
    "bare-value": ("catalog", ["$c\n@T: id id readable, n text\na, b c d\n"], [('$c\n@T: id id readable, n text\na, b"c\n', "syntax_error")]),
    "quoted": ("catalog", ['$c\n@T: id id readable, n text\na, "x ""y"", z"\n'], [('$c\n@T: id id readable, n text\na, "xyz\n', "syntax_error"), ('$c\n@T: id id readable, n text\na, "xyz"\n', "non_canonical")]),
    "template": ("catalog_model", ["$c\n@T: id = {a}:x, a text\nq\n", "$c\n@E: id = {name}@1, name\nq\n"],
                 [("$c\n@T: id = {missing}:x, a text\nq\n", "catalog_template"), ("$c\n@T: id = {a}:x, a text\n-\n", "catalog_template"),
                  ("$c\n@T: id = {b}, a text = {id}, b = {a}, n text\nq\n", "catalog_template")]),
}


class GrammarRules(unittest.TestCase):
    def test_every_rule_of_the_specification_has_tests(self):
        defined, inside = set(), False
        for line in SPEC.splitlines():
            if line.startswith("```"):
                inside = not inside
                continue
            m = re.match(r"([a-z][a-z0-9-]*) +=", line)
            if inside and m:
                defined.add(m.group(1))
        self.assertGreater(len(defined), 60)
        self.assertEqual(defined - set(RULES), set(), "grammar rules without tests")
        self.assertEqual(set(RULES) - defined, set(), "tests for rules that the specification does not define")

    def test_accepted_inputs(self):
        for rule, (kind, accepted, _) in RULES.items():
            self.assertTrue(accepted, rule)
            for text in accepted:
                with self.subTest(rule=rule, text=text):
                    self.assertEqual(run(kind, text), [])

    def test_rejected_inputs(self):
        for rule, (kind, _, rejected) in RULES.items():
            self.assertTrue(rejected, rule)
            for text, code in rejected:
                with self.subTest(rule=rule, text=text):
                    self.assertIn(code, run(kind, text))


if __name__ == "__main__":
    unittest.main()
