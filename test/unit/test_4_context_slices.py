"""Context slices: every slice must validate on its own and must be the smallest closed set."""
import unittest

from helpers import MODEL_DIR, amx2lib, copy_model, run_tool


class ContextSlices(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = amx2lib.load_model(MODEL_DIR)
        cls.forward, cls.backward = amx2lib.reference_graph(cls.model.entities)

    def check_slice(self, text, full, stubs):
        doc = amx2lib.parse_text(text, canonical=True, allow_stubs=True)
        self.assertEqual(doc.issues, [], "a slice must validate on its own")
        self.assertEqual(sorted(e["name"] for e in doc.full_entities()), sorted(full))
        self.assertEqual(sorted(n for n, e in doc.entities.items() if e.get("stub")), sorted(stubs))
        for name in full:   # full lines are copied unchanged from the model
            self.assertEqual(amx2lib.entity_to_line(doc.entities[name]), amx2lib.entity_to_line(self.model.entities[name]))
            self.assertEqual(doc.entities[name]["module"], self.model.entities[name]["module"])
        # smallest: every stub is needed by a full line, and nothing else is there
        needed = {t for n in full for t in self.forward[n]} - set(full)
        self.assertEqual(set(stubs), needed)

    def test_one_entity_from_each_module(self):
        chosen = [names[len(names) // 2] for names in self.model.modules.values()]
        self.assertEqual(len({self.model.entities[n]["module"] for n in chosen}), len(self.model.modules))
        for name in chosen:
            for depth in (0, 1, 2):
                with self.subTest(entity=name, depth=depth):
                    text, full, stubs = amx2lib.extract_slice(self.model, [name], depth=depth)
                    self.check_slice(text, full, stubs)
                    self.assertIn(name, full)

    def test_named_entities_through_the_command_line(self):
        for name in ("Quote", "Invoice", "Person", "StockMovement", "StockLocation", "Product"):
            with self.subTest(entity=name):
                result = run_tool("extract_context.py", name, "--model", MODEL_DIR)
                self.assertEqual(result.returncode, 0, result.stderr.decode())
                folder = copy_model(self)
                (folder / "slice.txt").write_bytes(result.stdout)
                checked = run_tool("validate_model.py", "--text", folder / "slice.txt")
                self.assertEqual(checked.returncode, 0, checked.stdout.decode())

    def test_depth_semantics(self):
        text, full, stubs = amx2lib.extract_slice(self.model, ["Quote"], depth=0)
        self.assertEqual(full, ["Quote"])
        self.assertEqual(sorted(stubs), sorted(self.forward["Quote"]))
        text, full, stubs = amx2lib.extract_slice(self.model, ["Quote"], depth=1)
        self.assertEqual(sorted(full), sorted(["Quote"] + self.forward["Quote"]))
        text, full, stubs = amx2lib.extract_slice(self.model, ["Quote"], depth=None)
        self.assertEqual(stubs, [], "following references to the end leaves no stub")
        self.check_slice(text, full, stubs)

    def test_referrers_and_modules(self):
        text, full, stubs = amx2lib.extract_slice(self.model, ["Material"], depth=0, referrers=1)
        self.assertEqual(sorted(full), sorted(set(["Material"] + self.backward["Material"])))
        self.check_slice(text, full, stubs)
        text, full, stubs = amx2lib.extract_slice(self.model, [], ["inventory"], depth=0)
        self.assertEqual(full, self.model.modules["inventory"])
        self.check_slice(text, full, stubs)

    def test_whole_model_is_its_own_slice(self):
        text, full, stubs = amx2lib.extract_slice(self.model, [], list(self.model.modules), depth=0)
        self.assertEqual(text, self.model.text())
        self.assertEqual((len(full), stubs), (len(self.model.entities), []))

    def test_unknown_name_is_an_error(self):
        with self.assertRaises(amx2lib.AmxError):
            amx2lib.extract_slice(self.model, ["NoSuchEntity"])
        self.assertEqual(run_tool("extract_context.py", "NoSuchEntity", "--model", MODEL_DIR).returncode, 1)


if __name__ == "__main__":
    unittest.main()
