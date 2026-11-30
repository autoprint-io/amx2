"""Permanent entity identifiers: numbered once in order of creation, kept on rename, reorder and move,
and never used again after the entity is deleted."""
import shutil
import unittest

from helpers import MODEL_DIR, amx2lib, copy_model, error_codes, replace_in, run_tool


def uid_of(folder, name):
    model = amx2lib.load_model(folder)
    return next(row["uid"] for row in model.provenance.values() if row["name"] == name)


def provenance_lines(folder):
    return (folder / "provenance.txt").read_text(encoding="utf-8").split("\n")


def line_of(folder, name):
    return next(l for l in provenance_lines(folder) if l.split(" ")[1:2] == [name])


def delete_entity(folder, name, module):
    """Delete an entity from the module file, the index and the meaning layer. The provenance file is left alone."""
    path = folder / "modules" / f"{module}.amx2"
    text = path.read_text(encoding="utf-8")
    line = next(l for l in text.split("\n") if l.startswith(name + ": "))
    path.write_text(text.replace(line + "\n", ""), encoding="utf-8")
    replace_in(folder / "index.txt", f"{name} {module}\n", "")
    meaning = (folder / "meaning.tsv").read_text(encoding="utf-8")
    phrase = next(l for l in meaning.split("\n") if l.startswith(name + "\t"))
    (folder / "meaning.tsv").write_text(meaning.replace(phrase + "\n", ""), encoding="utf-8")
    return line, phrase


def unreferenced_entity(folder, module="inventory"):
    model = amx2lib.load_model(folder)
    _, backward = amx2lib.reference_graph(model.entities)
    return next(n for n in model.modules[module] if not backward[n])      # nothing refers to it, so it can be deleted


class Identity(unittest.TestCase):
    def test_the_entities_are_numbered_once_in_their_current_order(self):
        model = amx2lib.load_model(MODEL_DIR)
        self.assertEqual(list(model.provenance), [amx2lib.format_uid(n) for n in range(1, 15)])
        self.assertEqual([row["name"] for row in model.provenance.values()], list(model.entities))
        self.assertEqual(model.provenance_header["last_uid"], "E0014")
        self.assertEqual((amx2lib.format_uid(7), amx2lib.format_uid(12345)), ("E0007", "E12345"))
        self.assertEqual([amx2lib.uid_number(u) for u in ("E0007", "E12345", "E007", "E00007", "E0000", "e0007", "0007")], [7, 12345, None, None, None, None, None])

    def test_rename_keeps_the_identifier(self):
        folder = copy_model(self)
        before = uid_of(folder, "QuoteLine")
        for path in sorted((folder / "modules").glob("*.amx2")):
            text = path.read_text(encoding="utf-8")
            text = text.replace("QuoteLine: ", "OfferLine: ").replace(" QuoteLine,", " OfferLine,").replace(" QuoteLine[]", " OfferLine[]").replace(" QuoteLine?", " OfferLine?").replace(" QuoteLine\n", " OfferLine\n")
            path.write_text(text, encoding="utf-8")
        replace_in(folder / "index.txt", "QuoteLine commercial", "OfferLine commercial")
        replace_in(folder / "meaning.tsv", "QuoteLine\t", "OfferLine\t")
        rules = folder / "rules.proposal.txt"
        rules.write_text(rules.read_text(encoding="utf-8").replace("QuoteLine.", "OfferLine."), encoding="utf-8")
        codes = error_codes(folder)
        self.assertIn("provenance_missing_entity", codes, "a rename that forgets the provenance file is rejected")
        self.assertIn("provenance_unknown_entity", codes)
        line = line_of(folder, "QuoteLine")
        replace_in(folder / "provenance.txt", line + "\n", line.replace(" QuoteLine", " OfferLine") + "\n")
        self.assertEqual(error_codes(folder), [])
        self.assertEqual(uid_of(folder, "OfferLine"), before)

    def test_reorder_and_move_to_another_module_keep_the_identifier(self):
        folder = copy_model(self)
        name = "PostalAddress"
        before = uid_of(folder, name)
        source_module = amx2lib.load_model(folder).entities[name]["module"]
        source = folder / "modules" / f"{source_module}.amx2"
        text = source.read_text(encoding="utf-8")
        line = next(l for l in text.split("\n") if l.startswith(name + ": "))
        source.write_text(text.replace(line + "\n", ""), encoding="utf-8")
        target = folder / "modules" / "inventory.amx2"
        lines = target.read_text(encoding="utf-8").split("\n")
        lines.insert(1, line)   # first entity of another module: moved and reordered
        target.write_text("\n".join(lines), encoding="utf-8")
        self.assertNotEqual(error_codes(folder), [], "the index must follow the move")
        self.assertEqual(run_tool("rebuild_index.py", folder).returncode, 0)
        self.assertEqual(error_codes(folder), [])
        model = amx2lib.load_model(folder)
        self.assertEqual(model.entities[name]["module"], "inventory")
        self.assertEqual(uid_of(folder, name), before)

    def test_new_entity_gets_the_next_number(self):
        folder = copy_model(self)
        with (folder / "modules" / "inventory.amx2").open("a", encoding="utf-8") as handle:
            handle.write("StockAudit: id id, stock_unit StockUnit, counted int, counted_at instant\n")
        with (folder / "meaning.tsv").open("a", encoding="utf-8") as handle:
            handle.write("StockAudit\tunreviewed\tA count of one stock unit.\n")
        self.assertEqual(run_tool("rebuild_index.py", folder).returncode, 1)       # still no identifier
        self.assertEqual(error_codes(folder), ["provenance_missing_entity"])
        result = run_tool("register_new_entities.py", folder)
        self.assertEqual(result.returncode, 0)
        self.assertIn("registered: E0015 StockAudit", result.stdout.decode())
        self.assertEqual(error_codes(folder), [])
        self.assertEqual(uid_of(folder, "StockAudit"), "E0015")
        self.assertEqual(amx2lib.load_model(folder).provenance_header["last_uid"], "E0015")
        self.assertEqual(provenance_lines(folder)[-2], "E0015 StockAudit")
        self.assertIn("0 entities registered", run_tool("register_new_entities.py", folder).stdout.decode())   # a second run changes nothing

    def test_duplicate_identifier_is_rejected(self):
        folder = copy_model(self)
        with (folder / "modules" / "inventory.amx2").open("a", encoding="utf-8") as handle:
            handle.write("StockAudit: id id, stock_unit StockUnit\n")
        run_tool("rebuild_index.py", folder)
        with (folder / "meaning.tsv").open("a", encoding="utf-8") as handle:
            handle.write("StockAudit\tunreviewed\tA count of one stock unit.\n")
        with (folder / "provenance.txt").open("a", encoding="utf-8") as handle:
            handle.write("E0005 StockAudit\n")                                  # E0005 already belongs to another entity
        codes = error_codes(folder)
        self.assertIn("duplicate_uid", codes)
        result = run_tool("validate_model.py", folder)
        self.assertEqual(result.returncode, 1)
        self.assertIn("identifier E0005 is used more than once", result.stdout.decode())

    def test_one_entity_with_two_identifiers_is_rejected(self):
        folder = copy_model(self)
        replace_in(folder / "provenance.txt", "%last_uid=E0014", "%last_uid=E0015")
        with (folder / "provenance.txt").open("a", encoding="utf-8") as handle:
            handle.write("E0015 Organization\n")
        self.assertIn("duplicate_provenance_entry", error_codes(folder))

    def retire(self, folder):
        """Delete one entity the right way. Returns (name, module, identifier, entity line, meaning line)."""
        name = unreferenced_entity(folder)
        uid = uid_of(folder, name)
        line, phrase = delete_entity(folder, name, "inventory")
        self.assertEqual(error_codes(folder), ["provenance_unknown_entity"], "a delete that forgets the provenance file is rejected")
        result = run_tool("retire_entity.py", name, "--model", folder)
        self.assertEqual(result.returncode, 0, result.stderr.decode())
        self.assertEqual(error_codes(folder), [])
        retired_line = next(l for l in provenance_lines(folder) if l.startswith(uid + " "))
        self.assertRegex(retired_line, rf"^{uid} - retired:{name}$")
        return name, "inventory", uid, line, phrase

    def test_reuse_of_a_retired_identifier_is_rejected(self):
        folder = copy_model(self)
        name, module, uid, line, phrase = self.retire(folder)
        with (folder / "modules" / "inventory.amx2").open("a", encoding="utf-8") as handle:
            handle.write("StockAudit: id id, stock_unit StockUnit\n")
        run_tool("rebuild_index.py", folder)
        with (folder / "meaning.tsv").open("a", encoding="utf-8") as handle:
            handle.write("StockAudit\tunreviewed\tA count of one stock unit.\n")
        with (folder / "provenance.txt").open("a", encoding="utf-8") as handle:
            handle.write(f"{uid} StockAudit\n")                                 # the retired identifier, given to a new entity
        self.assertIn("retired_uid_reused", error_codes(folder))
        result = run_tool("validate_model.py", folder)
        self.assertEqual(result.returncode, 1)
        self.assertIn(f"identifier {uid} is retired (it belonged to {name}) and is used again for StockAudit", result.stdout.decode())

    def test_entity_deleted_and_created_again_with_the_same_name_gets_a_new_identifier(self):
        folder = copy_model(self)
        name, module, old_uid, line, phrase = self.retire(folder)
        with (folder / "modules" / f"{module}.amx2").open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")                                              # the same entity line, with the same name
        with (folder / "meaning.tsv").open("a", encoding="utf-8") as handle:
            handle.write(phrase + "\n")
        run_tool("rebuild_index.py", folder)
        self.assertEqual(error_codes(folder), ["provenance_missing_entity"])
        self.assertEqual(run_tool("register_new_entities.py", folder).returncode, 0)
        self.assertEqual(error_codes(folder), [])
        self.assertEqual(uid_of(folder, name), "E0015")
        self.assertNotEqual(uid_of(folder, name), old_uid)
        self.assertIn(f"retired:{name}", next(l for l in provenance_lines(folder) if l.startswith(old_uid + " ")))

    def test_line_of_a_retired_identifier_cannot_be_deleted(self):
        folder = copy_model(self)
        name, module, uid, line, phrase = self.retire(folder)
        retired_line = next(l for l in provenance_lines(folder) if l.startswith(uid + " "))
        replace_in(folder / "provenance.txt", retired_line + "\n", "")
        self.assertEqual(error_codes(folder), ["uid_missing"])

    def test_retire_tool_refuses_an_entity_that_still_exists(self):
        folder = copy_model(self)
        result = run_tool("retire_entity.py", "Quote", "--model", folder)
        self.assertEqual(result.returncode, 1)
        self.assertIn("still defined", result.stderr.decode())
        self.assertEqual(run_tool("retire_entity.py", "GhostEntity", "--model", folder).returncode, 1)
        self.assertEqual(error_codes(folder), [])

    def test_comparison_with_an_earlier_provenance_file(self):
        """What one file alone cannot show: a retired line changed back into an active one, or lines cut off the end."""
        folder = copy_model(self)
        name, module, uid, line, phrase = self.retire(folder)
        earlier = folder.parent / "provenance.earlier.txt"
        shutil.copy(folder / "provenance.txt", earlier)
        self.assertEqual(run_tool("validate_model.py", folder, "--previous", earlier).returncode, 0)

        # 1. the retired line is rewritten as the line of a new entity
        with (folder / "modules" / "inventory.amx2").open("a", encoding="utf-8") as handle:
            handle.write("StockAudit: id id, stock_unit StockUnit\n")
        run_tool("rebuild_index.py", folder)
        with (folder / "meaning.tsv").open("a", encoding="utf-8") as handle:
            handle.write("StockAudit\tunreviewed\tA count of one stock unit.\n")
        retired_line = next(l for l in provenance_lines(folder) if l.startswith(uid + " "))
        replace_in(folder / "provenance.txt", retired_line, f"{uid} StockAudit")
        self.assertEqual(error_codes(folder), [], "one file alone cannot show this")
        result = run_tool("validate_model.py", folder, "--previous", earlier)
        self.assertEqual(result.returncode, 1)
        self.assertIn("retired_uid_reused", result.stdout.decode())

        # 2. the last line is cut off and the counter is lowered
        folder = copy_model(self)
        earlier_text = (folder / "provenance.txt").read_text(encoding="utf-8")
        model = amx2lib.load_model(folder)
        last_name = model.provenance["E0014"]["name"]
        _, backward = amx2lib.reference_graph(model.entities)
        self.assertFalse(backward[last_name], "the last entity must be free to delete for this test")
        delete_entity(folder, last_name, model.entities[last_name]["module"])
        replace_in(folder / "provenance.txt", line_of(folder, last_name) + "\n", "")
        replace_in(folder / "provenance.txt", "%last_uid=E0014", "%last_uid=E0013")
        codes = [i.code for i in amx2lib.load_model(folder, check_rules=False).errors()]
        self.assertEqual(codes, [], "one file alone cannot show this")
        history = [i.code for i in amx2lib.check_identifier_history(earlier_text, amx2lib.load_model(folder))]
        self.assertEqual(sorted(history), ["uid_counter_lowered", "uid_removed"])

    def test_registry_problems_are_rejected(self):
        cases = {
            "syntax_error": lambda text: text + "not a provenance line\n",
            "syntax_error ": lambda text: text.replace("E0006 ", "E006 ", 1),                         # an identifier has at least four digits
            "syntax_error  ": lambda text: text.replace("\nE0006 ", "\n0006 ", 1),
            "bad_header": lambda text: text.replace("%last_uid=E0014\n", ""),
            "bad_header ": lambda text: text.replace("%last_uid=E0014", "%last_uid=14"),
            "uid_beyond_counter": lambda text: text.replace("%last_uid=E0014", "%last_uid=E0013"),
            "uid_missing": lambda text: text.replace("%last_uid=E0014", "%last_uid=E0019"),
            "non_canonical": lambda text: "\n".join(text.split("\n")[:6] + [text.split("\n")[7], text.split("\n")[6]] + text.split("\n")[8:]),
            "provenance_missing_entity": lambda text: "\n".join(text.split("\n")[:6] + text.split("\n")[7:]),
            "provenance_unknown_entity": lambda text: text.replace("%last_uid=E0014", "%last_uid=E0015") + "E0015 Ghost\n",
        }
        for code, damage in cases.items():
            with self.subTest(code=code):
                folder = copy_model(self)
                path = folder / "provenance.txt"
                path.write_text(damage(path.read_text(encoding="utf-8")), encoding="utf-8")
                self.assertIn(code.strip(), error_codes(folder))


if __name__ == "__main__":
    unittest.main()
