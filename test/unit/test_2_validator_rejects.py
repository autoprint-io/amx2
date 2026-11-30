"""The validator must reject broken input. Each test damages a private copy of the real model in one way."""
import unittest

from helpers import amx2lib, copy_model, error_codes, replace_in, run_tool


class ValidatorRejects(unittest.TestCase):
    def setUp(self):
        self.model = copy_model(self)
        self.commercial = self.model / "modules" / "commercial.amx2"
        self.assertEqual(error_codes(self.model), [], "the undamaged copy must be valid")

    def assert_rejected(self, code):
        codes = error_codes(self.model)
        self.assertIn(code, codes)
        result = run_tool("validate_model.py", self.model)
        self.assertEqual(result.returncode, 1, "the command line validator must exit with code 1")
        self.assertIn(code, result.stdout.decode())

    # --- the seven mutations named in the task
    def test_unknown_reference_target(self):
        replace_in(self.commercial, "Quote: id id, customer Organization,", "Quote: id id, customer Organisation,")
        self.assert_rejected("unknown_reference")

    def test_duplicate_entity_in_the_same_module(self):
        with self.commercial.open("a", encoding="utf-8") as handle:
            handle.write("Quote: id id, customer Organization\n")
        self.assert_rejected("duplicate_entity")

    def test_duplicate_entity_in_another_module(self):
        with (self.model / "modules" / "inventory.amx2").open("a", encoding="utf-8") as handle:
            handle.write("Quote: id id, customer Organization\n")
        self.assert_rejected("duplicate_entity")

    def test_duplicate_field(self):
        replace_in(self.commercial, "Quote: id id, customer Organization,", "Quote: id id, customer Organization, customer Organization,")
        self.assert_rejected("duplicate_field")

    def test_duplicate_enum_option(self):
        replace_in(self.commercial, "status draft|sent|accepted|rejected|expired", "status draft|sent|accepted|rejected|expired|sent")
        self.assert_rejected("duplicate_enum_option")

    def test_unknown_primitive(self):
        replace_in(self.commercial, "currency text,", "currency string,")
        self.assert_rejected("unknown_primitive")

    def test_malformed_collection(self):
        for broken in ("lines QuoteLine[,", "lines [QuoteLine],", "lines set[QuoteLine,", "lines map[QuoteLine],", "lines QuoteLine[]],"):
            with self.subTest(broken=broken):
                model = copy_model(self)
                replace_in(model / "modules" / "commercial.amx2", "lines QuoteLine[],", broken)
                self.assertIn("malformed_collection", error_codes(model))
                self.assertEqual(run_tool("validate_model.py", model).returncode, 1)

    def test_index_entry_pointing_to_a_missing_entity(self):
        with (self.model / "index.txt").open("a", encoding="utf-8") as handle:
            handle.write("GhostEntity inventory\n")
        self.assert_rejected("index_missing_entity")

    # --- more ways to break a model
    def test_entity_missing_from_the_index(self):
        replace_in(self.model / "index.txt", "Quote commercial\n", "")
        self.assert_rejected("entity_not_in_index")

    def test_entity_listed_under_the_wrong_module(self):
        replace_in(self.model / "index.txt", "Quote commercial\n", "Quote inventory\n")
        self.assert_rejected("index_missing_entity")

    def test_module_file_missing(self):
        (self.model / "modules" / "inventory.amx2").unlink()
        self.assert_rejected("missing_file")

    def test_module_file_not_in_the_index(self):
        (self.model / "modules" / "extra.amx2").write_text("$extra\nLoose: id id, name text\n", encoding="utf-8")
        self.assert_rejected("module_not_in_index")

    def test_missing_id_field(self):
        replace_in(self.commercial, "Quote: id id, customer Organization,", "Quote: customer Organization,")
        self.assert_rejected("missing_id_field")

    def test_id_field_not_in_first_place(self):
        replace_in(self.commercial, "Quote: id id, customer Organization,", "Quote: customer Organization, id id,")
        self.assert_rejected("missing_id_field")

    def test_id_field_with_another_type(self):
        replace_in(self.commercial, "Quote: id id, customer Organization,", "Quote: id text, customer Organization,")
        self.assert_rejected("bad_id_field")

    def test_non_canonical_spacing(self):
        replace_in(self.commercial, "Quote: id id, customer Organization,", "Quote: id id, customer Organization ,")
        self.assert_rejected("non_canonical")

    def test_stub_line_inside_a_model(self):
        replace_in(self.commercial, "Quote: id id, customer Organization, request CustomerRequest?, status draft|sent|accepted|rejected|expired, current_revision QuoteRevision", "Quote: ...")
        self.assert_rejected("stub_not_allowed")

    def test_bad_default_value(self):
        replace_in(self.commercial, "status draft|sent|accepted|rejected|expired,", "status draft|sent|accepted|rejected|expired = open,")
        self.assert_rejected("bad_default")

    def test_removed_entity_leaves_dangling_references(self):
        text = self.commercial.read_text(encoding="utf-8")
        line = next(l for l in text.split("\n") if l.startswith("QuoteLine: "))
        self.commercial.write_text(text.replace(line + "\n", ""), encoding="utf-8")
        codes = error_codes(self.model)
        for code in ("unknown_reference", "index_missing_entity", "provenance_unknown_entity"):
            self.assertIn(code, codes)
        # a candidate rule whose path goes through the removed entity is reported, not crashed on
        self.assertIn("rule_unknown_entity", codes)

    def test_slice_text_with_unknown_reference_is_rejected(self):
        path = self.model / "slice.txt"
        path.write_text("$commercial\nQuote: id id, customer Organization\n", encoding="utf-8")
        result = run_tool("validate_model.py", "--text", path)
        self.assertEqual(result.returncode, 1)
        self.assertIn("unknown_reference", result.stdout.decode())

    def test_valid_extras_are_accepted(self):
        replace_in(self.commercial, "status draft|sent|accepted|rejected|expired,", "status draft|sent|accepted|rejected|expired = draft,")
        replace_in(self.commercial, "Invoice: id id, order SalesOrder, number text,", "Invoice: id id, order SalesOrder, number text unique,")
        self.assertEqual(error_codes(self.model), [])
        model = amx2lib.load_model(self.model)
        self.assertEqual(model.entities["Quote"]["fields"][3]["default"], {"kind": "word", "value": "draft"})
        self.assertTrue(model.entities["Invoice"]["fields"][2]["unique"])


class LayersInSync(unittest.TestCase):
    """The index, the meaning layer and the provenance file must each hold exactly the entities of the model,
    and every rule must resolve. One test per way of getting out of step."""

    NEW_LINE = "StockAudit: id id, stock_unit StockUnit, counted int\n"

    def setUp(self):
        self.model = copy_model(self)
        self.assertEqual(error_codes(self.model), [])

    def assert_rejected(self, code):
        self.assertIn(code, error_codes(self.model))
        result = run_tool("validate_model.py", self.model)
        self.assertEqual(result.returncode, 1)
        self.assertIn(code, result.stdout.decode())

    def add_entity_everywhere(self):
        with (self.model / "modules" / "inventory.amx2").open("a", encoding="utf-8") as handle:
            handle.write(self.NEW_LINE)
        self.assertEqual(run_tool("rebuild_index.py", self.model).returncode, 1)
        self.assertEqual(run_tool("register_new_entities.py", self.model).returncode, 0)
        with (self.model / "meaning.tsv").open("a", encoding="utf-8") as handle:
            handle.write("StockAudit\tunreviewed\tA count of one stock unit.\n")
        self.assertEqual(error_codes(self.model), [], "an entity that is added to every layer is valid")

    def test_index_lists_an_entity_that_the_model_does_not_have(self):
        with (self.model / "index.txt").open("a", encoding="utf-8") as handle:
            handle.write("GhostEntity inventory\n")
        self.assert_rejected("index_missing_entity")

    def test_index_misses_an_entity_of_the_model(self):
        replace_in(self.model / "index.txt", "Material inventory\n", "")
        self.assert_rejected("entity_not_in_index")

    def test_meaning_layer_describes_an_entity_that_the_model_does_not_have(self):
        with (self.model / "meaning.tsv").open("a", encoding="utf-8") as handle:
            handle.write("GhostEntity\tunreviewed\tSomething that does not exist.\n")
        self.assert_rejected("meaning_unknown_entity")

    def test_meaning_layer_misses_an_entity_of_the_model(self):
        path = self.model / "meaning.tsv"
        lines = path.read_text(encoding="utf-8").split("\n")
        path.write_text("\n".join(l for l in lines if not l.startswith("Material\t")), encoding="utf-8")
        self.assert_rejected("meaning_missing_entity")

    def test_meaning_layer_file_is_missing(self):
        (self.model / "meaning.tsv").unlink()
        self.assert_rejected("missing_file")

    def test_provenance_lists_an_entity_that_the_model_does_not_have(self):
        replace_in(self.model / "provenance.txt", " Material\n", " Materiel\n")
        codes = error_codes(self.model)
        self.assertIn("provenance_unknown_entity", codes)
        self.assertIn("provenance_missing_entity", codes)

    def test_provenance_misses_an_entity_of_the_model(self):
        with (self.model / "modules" / "inventory.amx2").open("a", encoding="utf-8") as handle:
            handle.write(self.NEW_LINE)
        run_tool("rebuild_index.py", self.model)
        with (self.model / "meaning.tsv").open("a", encoding="utf-8") as handle:
            handle.write("StockAudit\tunreviewed\tA count of one stock unit.\n")
        self.assertEqual(error_codes(self.model), ["provenance_missing_entity"])
        self.assert_rejected("provenance_missing_entity")

    def test_new_entity_must_reach_every_layer(self):
        self.add_entity_everywhere()

    def test_rule_names_a_field_that_does_not_exist(self):
        replace_in(self.model / "modules" / "commercial.amx2", "quantity decimal, unit_price", "amount decimal, unit_price")   # rule R003 uses QuoteLine.quantity
        self.assert_rejected("rule_unknown_field")

    def test_rule_path_goes_through_a_field_that_is_not_a_reference(self):
        with (self.model / "rules.proposal.txt").open("a", encoding="utf-8") as handle:
            handle.write("R900: positive(StockUnit.lot.size)\n")
        self.assert_rejected("rule_bad_path")

    def test_rule_names_an_entity_that_does_not_exist(self):
        with (self.model / "rules.proposal.txt").open("a", encoding="utf-8") as handle:
            handle.write("R901: unique(GhostEntity, id)\n")
        self.assert_rejected("rule_unknown_entity")

    def test_rule_path_goes_through_a_removed_entity(self):
        path = self.model / "modules" / "commercial.amx2"
        text = path.read_text(encoding="utf-8")
        line = next(l for l in text.split("\n") if l.startswith("Invoice: "))
        path.write_text(text.replace(line + "\n", ""), encoding="utf-8")                              # rule R006 goes through it
        self.assert_rejected("rule_unknown_entity")


if __name__ == "__main__":
    unittest.main()
