"""The validator of the extended notation: each named change to a copy of examples/shop must give its error
code, and the undamaged copy must be valid. Also the known-errors file of a model folder."""
import shutil
import tempfile
import unittest
from pathlib import Path

from helpers import SHOP, amx2lib, run_tool

HEADER_KNOWN = "code\tplace\treason\n"

# (label, expected code, [(file, text to replace or None to append, new text)])
MUTATIONS = [
    # references, units, named checks, keys, unique, derived fields
    ("unknown reference", "unknown_reference", [("modules/partners.amx2", "contact ContactSnapshot?", "contact ContactSnap?")]),
    ("unit that is not in the Unit table", "unknown_unit", [("modules/catalog.amx2", "thickness_mm decimal? in mm > 0", "thickness_mm decimal? in mmm > 0")]),
    ("unit written as an alias", "unknown_unit", [("modules/catalog.amx2", "weight decimal? in g/m2 > 0", "weight decimal? in gsm > 0")]),
    ("named check that checks.tsv does not define", "unknown_check", [("modules/partners.amx2", "code text nonempty unique, kind", "code text nonblank unique, kind")]),
    ("named check on a type it does not fit", "bad_check_type", [("modules/partners.amx2", "legal_name text?, tax_id", "legal_name decimal? iso_4217, tax_id")]),
    ("key that names a missing field", "bad_key", [("modules/company.amx2", "key(series,period)", "key(series,month)")]),
    ("unique combination that names a missing field", "bad_unique", [("modules/partners.amx2", "unique(party,role)", "unique(party,rol)")]),
    ("unique combination written twice", "duplicate_unique", [("modules/partners.amx2", "unique(party,role)", "unique(party,role), unique(role,party)")]),
    ("derived field in a unique combination", "bad_derived", [("modules/inventory.amx2", "/value decimal >= 0", "/value decimal >= 0, unique(material,value)")]),
    ("derived field without a field meaning", "derived_without_meaning",
     [("meaning/inventory.tsv", "StockUnit.value\tQuantity times the latest cost of the material; computed, never stored.\tunreviewed\n", "")]),
    ("one-value enum around a primitive name", "non_canonical", [("modules/billing.amx2", "scope (internal_reference)", "scope (text)")]),
    # value entities
    ("value entity that refers to an entity with identity", "bad_value_entity", [("modules/partners.amx2", "address AddressSnapshot\n", "address Address\n")]),
    ("value entity with an id field", "bad_value_entity", [("modules/partners.amx2", "AddressSnapshot: value, label text", "AddressSnapshot: value, id id, label text")]),
    ("value entities in a cycle", "value_cycle", [("modules/partners.amx2", "opening_hours text?\nContactSnapshot", "opening_hours text?, back PartySnapshot?\nContactSnapshot")]),
    ("stub line in a module file", "stub_not_allowed", [("modules/partners.amx2", None, "Ghost: ...\n")]),
    # index and meaning layers
    ("entity missing from the index", "entity_not_in_index", [("index.txt", "Party partners\n", "")]),
    ("entity without a meaning", "meaning_missing_entity", [("meaning.tsv", "Party\tA person or an organization with one identity; its roles are in PartyRole.\tunreviewed\n", "")]),
    ("field meaning of a field that does not exist", "field_meaning_unknown_field", [("meaning/partners.tsv", None, "Party.nickname\tA short name.\tunreviewed\n")]),
    ("field meaning in the file of another module", "field_meaning_wrong_module", [("meaning/partners.tsv", None, "Company.currency\tThe currency.\tunreviewed\n")]),
    ("field meaning written twice", "duplicate_meaning", [("meaning/partners.tsv", None, "Party.name\tAgain.\tunreviewed\n")]),
    ("index header without provenance", "missing_file", [("index.txt", "Party partners\n", "AMX/2 index\n%catalog=c\n%version=1\n%status=proposal\nParty partners\n")]),
    # rules, decisions, checks, basis
    ("rule scope that names an unknown entity", "scope_unknown_name", [("rules/partners.tsv", "party_role_unique\tPartyRole\t", "party_role_unique\tPartyRoles\t")]),
    ("rule in the file of another module", "rule_wrong_module", [("rules/partners.tsv", "party_role_unique\tPartyRole\t", "party_role_unique\tCompany\t")]),
    ("rule identifier written twice", "duplicate_rule", [("rules/company.tsv", None, "party_role_unique\tCompany\tTitle\tText.\n")]),
    ("decision scope that names an unknown field", "scope_unknown_name", [("decisions.tsv", "D003\tproposed\tMaterial, StockUnit\t", "D003\tproposed\tMaterial, StockUnit.colour\t")]),
    ("decision identifier written twice", "duplicate_decision", [("decisions.tsv", "D003\tproposed", "D002\tproposed")]),
    ("named check defined twice", "duplicate_check_definition", [("checks.tsv", None, "nonempty\tAgain.\n")]),
    ("basis of a field that does not exist", "basis_unknown_field", [("basis.tsv", "Material.manufacturer\t", "Material.maker\t")]),
    ("basis that is not a word", "bad_basis", [("basis.tsv", "Material.manufacturer\tadapted_standard", "Material.manufacturer\tAdapted standard")]),
    # catalog values against type, enum, unit, bounds and checks
    ("catalog value that is not a number", "catalog_bad_value", [("catalogs/unit_catalog.amx2", "mm, length, 0.001, mm, []", "mm, length, 0.001x, mm, []")]),
    ("catalog value that is not an enum value", "catalog_bad_value", [("catalogs/device_catalog.amx2", "Roll printer, printer, 1600", "Roll printer, painter, 1600")]),
    ("catalog column with an unknown unit", "unknown_unit", [("catalogs/device_catalog.amx2", "max_width decimal in mm > 0", "max_width decimal in furlong > 0")]),
    ("catalog value that fails a named check", "catalog_bad_value", [("catalogs/pricing_catalog.amx2", "EUR-line-half-up@1, EUR, 2", "EUR-line-half-up@1, Eur, 2")]),
    ("catalog value outside its bounds", "catalog_bad_value", [("catalogs/pricing_catalog.amx2", "EUR-line-half-up@1, EUR, 2", "EUR-line-half-up@1, EUR, 9")]),
    ("catalog value of a one-value enum", "catalog_bad_value", [("catalogs/pricing_catalog.amx2", "EUR, 2, half_up, per_line", "EUR, 2, half_down, per_line")]),
    ("catalog value of a generated identifier that is not a UUID", "catalog_bad_value",
     [("catalogs/device_catalog.amx2", "3f6c2a10-8d4e-5b7a-9c1d-2e4f6a8b0c12, Roll printer", "roll-printer, Roll printer")]),
    ("catalog value of an entity field that fails its check", "catalog_bad_value", [("catalogs/company_catalog.amx2", "EUR, Europe/Paris, fr", "euro, Europe/Paris, fr")]),
    # references between catalog records, required columns, records
    ("catalog reference to a missing record", "catalog_unresolved_reference", [("catalogs/unit_catalog.amx2", "area, m2\n", "area, m3\n")]),
    ("catalog reference in a list to a missing record", "catalog_unresolved_reference", [("catalogs/pricing_catalog.amx2", "shipping, piece|kg\n", "shipping, piece|kilo\n")]),
    ("catalog reference between entity records to a missing record", "catalog_unresolved_reference", [("catalogs/product_catalog.amx2", "poster@1, poster-paper-200", "poster@1, poster-paper-300")]),
    ("required catalog column without a value", "catalog_missing_value", [("catalogs/pricing_catalog.amx2", "material, 2, 100, 0.9", "material, 2, -, 0.9")]),
    ("required entity field without a value", "catalog_missing_value", [("catalogs/product_catalog.amx2", "width_mm, decimal, mm, true,", "width_mm, decimal, mm, -,")]),
    ("two catalog records with the same identifier", "catalog_duplicate_record", [("catalogs/unit_catalog.amx2", "kg, mass, 1, kg, []\n", "kg, mass, 1, kg, []\nkg, mass, 1, kg, []\n")]),
    ("two catalog records with the same key", "catalog_duplicate_record",
     [("catalogs/company_catalog.amx2", "8e9f0a1b-2c3d-5e4f-8a6b-7c8d9e0f1a2b, 2026, 41\n", "8e9f0a1b-2c3d-5e4f-8a6b-7c8d9e0f1a2b, 2026, 41\n8e9f0a1b-2c3d-5e4f-8a6b-7c8d9e0f1a2b, 2026, 42\n")]),
    ("two catalog records with the same unique value", "catalog_duplicate_value", [("catalogs/product_catalog.amx2", "poster, poster@1\n", "poster, poster@1\nposter, sign@1\n")]),
    ("template that names nothing", "catalog_template", [("catalogs/product_catalog.amx2", "id = {product}:{code}, code", "id = {product}:{cod}, code")]),
    ("local name that nothing uses", "catalog_unused_local", [("catalogs/pricing_catalog.amx2", "@PriceBreak: category CostCategory, n, id = {category}:{n}", "@PriceBreak: category CostCategory, n, id = {category}:1")]),
    ("typed column in an entity table", "catalog_bad_header", [("catalogs/product_catalog.amx2", "@Product: id, code = {id}, material, unit = piece", "@Product: id, code = {id}, material int, unit = piece")]),
    ("record with a value too many", "catalog_value_count", [("catalogs/product_catalog.amx2", "sign@1, foam-board-5\n", "sign@1, foam-board-5, 2\n")]),
    ("text record that no data record has", "catalog_text_unknown_record", [("catalogs/unit_catalog.text.amx2", "mm, millimetre", "mmm, millimetre")]),
    ("text table that gives a field of the data table again", "catalog_column_conflict", [("catalogs/product_catalog.text.amx2", "@Material: id, name, manufacturer", "@Material: id, width_mm, manufacturer")]),
    ("text file without data file", "catalog_bad_file", [("catalogs/spare.text.amx2", None, "$spare\n@Unit: id, note text\nmm, A note.\n")]),
]


def copy_shop(test):
    folder = Path(tempfile.mkdtemp(prefix="amx2-shop-"))
    test.addCleanup(shutil.rmtree, folder, True)
    target = folder / "shop"
    shutil.copytree(SHOP, target)
    return target


def codes_of(folder, severity="error"):
    model = amx2lib.load_model(folder)
    known_file = amx2lib.known_errors_file(folder)
    known = amx2lib.read_known_errors(known_file) if known_file.exists() else []
    issues = amx2lib.apply_known_errors(model.issues, folder, known, "known")
    return [i.code for i in issues if i.severity == severity]


def apply(folder, steps):
    for name, old, new in steps:
        path = folder / name
        text = path.read_text(encoding="utf-8") if path.exists() else ""
        if old is None:
            text += new
        else:
            if old not in text:
                raise AssertionError(f"text to replace not found in {name}: {old!r}")
            text = text.replace(old, new, 1)
        path.write_text(text, encoding="utf-8")


class ExtendedValidator(unittest.TestCase):
    def test_the_undamaged_copy_is_valid(self):
        folder = copy_shop(self)
        self.assertEqual(codes_of(folder), [])
        self.assertEqual(codes_of(folder, "warning"), [])

    def test_each_mutation_is_rejected_with_its_code(self):
        for label, code, steps in MUTATIONS:
            with self.subTest(mutation=label):
                folder = copy_shop(self)
                apply(folder, steps)
                self.assertIn(code, codes_of(folder))

    def test_known_errors_file(self):
        # one error put back and listed as known: accepted with the list, reported without it
        folder = copy_shop(self)
        known_file = amx2lib.known_errors_file(folder)
        apply(folder, [("catalogs/unit_catalog.amx2", "@UnitDimension: id id readable, base_unit Unit", "@UnitDimension: id id, base_unit Unit")])
        known_file.write_text(HEADER_KNOWN + "catalog_bad_value\tcatalogs/unit_catalog.amx2:3\ta generated identifier with readable values\n", encoding="utf-8")
        self.assertEqual(codes_of(folder), [])
        self.assertEqual(codes_of(folder, "known"), ["catalog_bad_value"])
        result = run_tool("validate_model.py", folder)
        self.assertEqual(result.returncode, 0, result.stdout.decode()[-2000:])
        self.assertIn("1 known model errors", result.stdout.decode())
        result = run_tool("validate_model.py", folder, "--no-known-errors")
        self.assertEqual(result.returncode, 1)
        self.assertIn(f"catalog_bad_value [{folder.resolve()}/catalogs/unit_catalog.amx2:3", result.stdout.decode())

    def test_a_known_error_that_is_gone_is_reported(self):
        folder = copy_shop(self)
        amx2lib.known_errors_file(folder).write_text(HEADER_KNOWN + "catalog_bad_value\tcatalogs/unit_catalog.amx2:3\tan error that the model does not have\n", encoding="utf-8")
        self.assertIn("known_error_not_found", codes_of(folder))

    def test_warnings_do_not_fail(self):
        folder = copy_shop(self)
        apply(folder, [("modules/billing.amx2", "scope (internal_reference)", "scope |internal_reference"), ("checks.tsv", None, "spare\tA check that nothing uses.\n")])
        self.assertEqual(codes_of(folder), [])
        self.assertEqual(sorted(set(codes_of(folder, "warning"))), ["one_value_enum_bar", "unused_check"])

    def test_scopes_can_name_catalog_record_types(self):
        folder = copy_shop(self)
        apply(folder, [("decisions.tsv", "D003\tproposed\tMaterial, StockUnit\t", "D003\tproposed\tMaterial, Unit.factor, PriceBreak\t")])
        self.assertEqual(codes_of(folder), [])

    def test_errors_name_file_line_and_column(self):
        folder = copy_shop(self)
        apply(folder, [("modules/catalog.amx2", "thickness_mm decimal? in mm > 0", "thickness_mm decimal? in 2mm > 0")])
        issue = next(i for i in amx2lib.load_model(folder).issues if i.code == "bad_unit")
        line = next(n for n, l in enumerate((folder / "modules" / "catalog.amx2").read_text(encoding="utf-8").split("\n"), 1) if "in 2mm" in l)
        column = (folder / "modules" / "catalog.amx2").read_text(encoding="utf-8").split("\n")[line - 1].index("2mm") + 1
        self.assertEqual(issue.where, f"{folder}/modules/catalog.amx2:{line}:{column}")
        self.assertIn("starts with a letter", issue.message)


if __name__ == "__main__":
    unittest.main()
