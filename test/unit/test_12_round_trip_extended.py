"""Round trip of every file of both example models, idempotent normalizer, and a seeded property test:
random valid models in the extended notation are written, read back and validated."""
import random
import shutil
import tempfile
import unittest
from pathlib import Path

from helpers import MODEL_DIR, SHOP as SHOP_DIR, amx2lib, run_tool

SEED = 20261130


def round_trip_problems(folder):
    """[(file, what went wrong)] for the files of a model folder."""
    out = []
    for relative, kind in amx2lib.model_files(folder):
        if kind is None:
            out.append((relative, "the tools do not know this file"))
            continue
        text = (Path(folder) / relative).read_text(encoding="utf-8")
        value, issues = amx2lib.parse_file(kind, text, str(relative))
        written = amx2lib.write_file(kind, value)
        if written != text:
            out.append((relative, "parse and write do not give the same text"))
            continue
        again, _ = amx2lib.parse_file(kind, written, str(relative))
        if not amx2lib.same_value(kind, value, again):
            out.append((relative, "parsing the canonical text again gives another value"))
        canonical, _, errors = amx2lib.canonical_file_text(kind, text, str(relative))
        if errors or canonical != text:
            out.append((relative, "the normalizer changes a canonical file"))
    return out


class ExampleModels(unittest.TestCase):
    def test_every_file_of_the_base_example(self):
        self.assertEqual(round_trip_problems(MODEL_DIR), [])

    def test_every_file_of_the_extended_example(self):
        self.assertEqual(round_trip_problems(SHOP_DIR), [])
        kinds = {kind for _, kind in amx2lib.model_files(SHOP_DIR)}
        self.assertEqual(kinds, {"index", "structure", "entity_meaning", "field_meaning", "rules", "decisions", "checks", "basis", "catalog", "catalog_text"})

    def test_folder_normalizer_changes_nothing_on_both_examples(self):
        for folder in (MODEL_DIR, SHOP_DIR):
            result = run_tool("normalize_model_folder.py", folder, "--check")
            self.assertEqual(result.returncode, 0, result.stdout.decode())
            self.assertIn("0 files not canonical", result.stdout.decode())

    def test_normalizer_repairs_loose_lines_of_the_extended_example_and_is_idempotent(self):
        rnd = random.Random(SEED)
        for path in sorted((SHOP_DIR / "modules").glob("*.amx2")):
            canonical = path.read_text(encoding="utf-8")
            loose_lines = []
            for line in canonical.split("\n")[:-1]:
                if line.startswith("$"):
                    loose_lines.append(line)
                    continue
                name, body = line.split(": ", 1)
                items = amx2lib.split_fields(body)
                loose = []
                for item in items:
                    if item.startswith(("unique(", "key(")) or item in ("value", "id id", "id id readable"):
                        loose.append(item)
                        continue
                    field = amx2lib.parse_field(item)
                    head = ("/" if field.get("derived") else "") + field["name"] + "  " + amx2lib.type_to_amx2(field["parsed_type"]) + ("" if field["required"] else "?")
                    marks = []
                    if field.get("unit"):
                        marks.append("in  " + field["unit"])
                    marks += [f"{op} {number}" for op, number in field.get("bounds", [])]
                    marks += list(field.get("checks", [])) + (["unique"] if field.get("unique") else [])
                    rnd.shuffle(marks)
                    if "default" in field:
                        marks.append("= " + amx2lib.default_to_text(field["default"]))
                    loose.append(" ".join([head] + marks))
                loose_lines.append(f"{name} :  " + " ,".join(loose))
            text = "\n".join(loose_lines) + "\n"
            first, notes, errors = amx2lib.normalize_structure_text(text)
            self.assertEqual(errors, [], path.name)
            self.assertEqual(first, canonical, path.name)
            second, notes, errors = amx2lib.normalize_structure_text(first)
            self.assertEqual((second, notes, errors), (first, [], []), path.name)


# --------------------------------------------------------------------------
# random valid models
# --------------------------------------------------------------------------

UNITS = ["mm", "m2", "g/m2", "%", "°C", "currency/h", "s"]
TEXT_VALUES = ["plain", "with, comma", 'a "quoted" word', "-", "", " padded ", "a|b", "k=v", "{}", "[]", "x\\y", "Größe"]


class RandomModel:
    """A random valid model folder in the extended notation. Every choice comes from one seeded generator."""

    def __init__(self, rnd):
        self.rnd = rnd
        self.modules = [f"m{i}" for i in range(rnd.randint(1, 3))]
        self.entities = {}        # name -> entity dict
        self.order = []
        self.module_of = {}
        self.field_meanings = []  # (module, key)
        self.make_entities()

    def scalar_type(self, identity_names, value_names, allow_value=True):
        rnd = self.rnd
        roll = rnd.random()
        if roll < 0.35:
            return amx2lib.prim(rnd.choice(amx2lib.PRIMITIVES))
        if roll < 0.5 and identity_names:
            return amx2lib.ref(rnd.choice(identity_names))
        if roll < 0.6 and value_names and allow_value:
            return amx2lib.ref(rnd.choice(value_names))
        if roll < 0.7:
            return {"kind": "enum", "options": [rnd.choice(["half_up", "draft", "x_1"])], "paren": True}
        if roll < 0.75:
            return {"kind": "enum", "options": [rnd.choice(["text", "GET", "only"])]}
        options = rnd.sample(["a", "b", "json", "text", "GET", "draft", "map", "set"], rnd.randint(2, 4))
        return {"kind": "enum", "options": options}

    def any_type(self, identity_names, value_names, depth=0):
        rnd = self.rnd
        if depth < 2 and rnd.random() < 0.25:
            kind = rnd.choice(["list", "set", "map", "oneof"])
            if kind in ("list", "set"):
                return {"kind": kind, "args": [self.any_type(identity_names, value_names, depth + 1)]}
            if kind == "map":
                return {"kind": "map", "args": [amx2lib.prim("text"), self.any_type(identity_names, value_names, depth + 1)]}
            return {"kind": "oneof", "args": [self.any_type(identity_names, value_names, depth + 1) for _ in range(rnd.randint(2, 3))]}
        return self.scalar_type(identity_names, value_names)

    def marks(self, field, in_value_entity):
        rnd = self.rnd
        parsed = field["parsed_type"]
        if amx2lib.is_numeric(parsed) and rnd.random() < 0.6:
            if rnd.random() < 0.6:
                field["unit"] = rnd.choice(UNITS)
            whole = amx2lib.is_numeric(parsed, ("int",))
            low = rnd.randint(-5, 5) if whole else rnd.choice(["-273.15", "0", "0.5", "2"])
            bounds = []
            if rnd.random() < 0.7:
                bounds.append([rnd.choice([">", ">="]), str(low)])
            if rnd.random() < 0.6:
                bounds.append([rnd.choice(["<", "<="]), str(int(float(low)) + rnd.randint(2, 100))])
            if bounds:
                field["bounds"] = bounds
            if parsed["kind"] == "primitive" and rnd.random() < 0.4 and not field.get("derived"):
                value = str(int(float(low)) + 1) if bounds else "1"
                if amx2lib._in_bounds(value, bounds):
                    field["default"] = {"kind": "number", "value": value}
        if parsed == amx2lib.prim("text") and rnd.random() < 0.5:
            field["checks"] = sorted(rnd.sample(["nonempty", "iso_4217", "spare_check"], rnd.randint(1, 2)))
        if parsed["kind"] in ("primitive", "reference", "enum") and not in_value_entity and not field.get("derived") and rnd.random() < 0.15:
            if not (parsed["kind"] == "reference" and self.entities.get(parsed["target"], {}).get("value")):
                field["unique"] = True
        if parsed["kind"] == "enum" and not field.get("derived") and rnd.random() < 0.3:
            field["default"] = {"kind": "word", "value": parsed["options"][0]}
        if parsed == amx2lib.prim("bool") and not field.get("derived") and rnd.random() < 0.5:
            field["default"] = {"kind": "word", "value": rnd.choice(["true", "false"])}
        if parsed == amx2lib.prim("text") and not field.get("derived") and rnd.random() < 0.2:
            field["default"] = {"kind": "string", "value": rnd.choice(["a, b", "x"])}

    def make_entities(self):
        rnd = self.rnd
        count = rnd.randint(3, 9)
        names = [f"E{i}" for i in range(count)]
        kinds = {n: rnd.choices(["id", "readable", "key", "value"], [5, 2, 2, 2])[0] for n in names}
        identity_names = [n for n in names if kinds[n] != "value"]
        for position, name in enumerate(names):
            module = self.modules[min(position * len(self.modules) // count, len(self.modules) - 1)]
            entity = {"name": name, "fields": [], "stub": False}
            kind = kinds[name]
            earlier_values = [n for n in names[:position] if kinds[n] == "value"]
            if kind in ("id", "readable"):
                entity["fields"].append(dict(amx2lib.READABLE_ID_FIELD if kind == "readable" else amx2lib.ID_FIELD))
            if kind == "value":
                entity["value"] = True
            for number in range(rnd.randint(1 if kind == "key" else 0, 5)):
                if kind == "value":
                    parsed = self.scalar_type([], earlier_values)
                else:
                    parsed = self.any_type(identity_names, earlier_values)
                field = {"name": f"f{number}", "parsed_type": parsed, "required": rnd.random() < 0.7}
                if kind != "value" and rnd.random() < 0.12:
                    field["derived"] = True
                    self.field_meanings.append((module, f"{name}.f{number}"))
                self.marks(field, kind == "value")
                entity["fields"].append(field)
            fields = [f for f in entity["fields"] if f["name"] != "id"]
            scalar = [f for f in fields if f["required"] and not f.get("derived") and f["parsed_type"]["kind"] in ("primitive", "reference", "enum")
                      and not (f["parsed_type"]["kind"] == "reference" and kinds.get(f["parsed_type"]["target"]) == "value")]
            if kind == "key":
                if not scalar:
                    field = {"name": "k", "parsed_type": amx2lib.prim("text"), "required": True}
                    entity["fields"].insert(0, field)
                    scalar = [field]
                entity["key"] = [f["name"] for f in scalar[:rnd.randint(1, 2)]]
            plain = [f for f in fields if not f.get("derived") and f["parsed_type"]["kind"] in ("primitive", "reference", "enum")
                     and not (f["parsed_type"]["kind"] == "reference" and kinds.get(f["parsed_type"]["target"]) == "value")]
            if kind != "value" and len(plain) >= 2 and rnd.random() < 0.4:
                group = [f["name"] for f in rnd.sample(plain, 2)]
                if set(group) != set(entity.get("key", [])):
                    entity["unique_groups"] = [group]
            self.entities[name] = entity
            self.order.append(name)
            self.module_of[name] = module

    def write(self, folder):
        rnd = self.rnd
        folder = Path(folder)
        (folder / "modules").mkdir(parents=True)
        for module in self.modules:
            names = [n for n in self.order if self.module_of[n] == module]
            (folder / "modules" / f"{module}.amx2").write_text("$" + module + "\n" + "".join(amx2lib.entity_to_line(self.entities[n]) + "\n" for n in names), encoding="utf-8")
        (folder / "index.txt").write_text(amx2lib.index_text(None, [(n, self.module_of[n]) for n in self.order]), encoding="utf-8")
        (folder / "meaning.tsv").write_text("".join(f"{n}\tThe entity {n}, which has, a comma.\t{rnd.choice(['reviewed', 'unreviewed'])}\n" for n in self.order), encoding="utf-8")
        (folder / "meaning").mkdir()
        for module in self.modules:
            lines = [f"{key}\tWhere the value of {key} comes from.\tunreviewed\n" for m, key in self.field_meanings if m == module]
            if lines:
                (folder / "meaning" / f"{module}.tsv").write_text("".join(lines), encoding="utf-8")
        (folder / "checks.tsv").write_text("nonempty\tNot empty.\niso_4217\tA currency code.\nreadable\tA readable code.\nspare_check\tA check that only this model has.\n", encoding="utf-8")
        (folder / "rules").mkdir()
        for module in self.modules:
            first = [n for n in self.order if self.module_of[n] == module]
            others = rnd.sample(self.order, min(2, len(self.order)))
            scope = list(dict.fromkeys([first[0]] + others + ["Unit.factor"]))
            (folder / "rules" / f"{module}.tsv").write_text(f"rule_{module}\t{', '.join(scope)}\tA title\tA text, with a comma and a back\\slash.\n", encoding="utf-8")
        (folder / "decisions.tsv").write_text("D001\tagreed\t\tFirst.\nD007\tproposed\t" + self.order[0] + "\tSecond.\n", encoding="utf-8")
        (folder / "catalogs").mkdir()
        units = "".join(f"{u}, {rnd.choice(['1', '0.001', '-'])}, " + rnd.choice(["[]", "a|b", "x"]) + "\n" for u in UNITS)
        (folder / "catalogs" / "units.amx2").write_text("$units\n@Unit: id id readable, factor decimal?, aliases text[]\n" + units
                                                         + "@Kind: id = k:{code}, code text unique, units Unit[], share decimal? in % >= 0 <= 100, note text\n"
                                                         + "".join(f"c{i}, {rnd.choice(UNITS)}|{UNITS[0]}, {rnd.choice(['0', '12.5', '-'])}, "
                                                                   f"{amx2_cell(rnd.choice(TEXT_VALUES))}\n" for i in range(rnd.randint(1, 4))), encoding="utf-8")
        (folder / "catalogs" / "units.text.amx2").write_text("$units\n@Unit: id, name text\n" + "".join(f"{u}, {amx2_cell(rnd.choice(TEXT_VALUES))}\n" for u in UNITS), encoding="utf-8")


def amx2_cell(value):
    import amx2data
    return amx2data.cell_text(value)


class RandomModels(unittest.TestCase):
    def test_random_valid_models_are_written_read_back_and_valid(self):
        rnd = random.Random(SEED)
        seen = set()
        for number in range(60):
            generated = RandomModel(rnd)
            # in memory: every entity line reads back to the same entity
            for name, entity in generated.entities.items():
                line = amx2lib.entity_to_line(entity)
                parsed = amx2lib.parse_entity_line(line)
                self.assertEqual(parsed.pop("problems"), [], line)
                self.assertEqual(parsed, entity, line)
                self.assertEqual(amx2lib.entity_to_line(parsed), line)
                for field in entity["fields"]:
                    seen.update(k for k in ("derived", "unit", "bounds", "checks", "unique", "default") if k in field)
                    seen.update(t["kind"] + ("_paren" if t.get("paren") else "") for t in amx2lib.walk_type(field["parsed_type"]))
                seen.update(k for k in ("key", "value", "unique_groups") if k in entity)
            # on disk: the folder is valid, and every file reads back to itself
            folder = Path(tempfile.mkdtemp(prefix="amx2-random-"))
            self.addCleanup(shutil.rmtree, folder, True)
            generated.write(folder / "model")
            model = amx2lib.load_model(folder / "model")
            self.assertEqual(model.errors(), [], f"random model {number}")
            self.assertEqual(round_trip_problems(folder / "model"), [], f"random model {number}")
        for feature in ("derived", "unit", "bounds", "checks", "unique", "default", "key", "value", "unique_groups",
                        "enum_paren", "enum", "list", "set", "map", "oneof", "reference", "primitive"):
            self.assertIn(feature, seen, "the random models must exercise every construct")

    def test_the_same_seed_gives_the_same_models(self):
        first = [amx2lib.entity_to_line(e) for e in RandomModel(random.Random(SEED)).entities.values()]
        second = [amx2lib.entity_to_line(e) for e in RandomModel(random.Random(SEED)).entities.values()]
        self.assertEqual(first, second)


if __name__ == "__main__":
    unittest.main()


class NoCrashOnDamagedInput(unittest.TestCase):
    """Seeded fuzz test: random edits of real files never make the library fail with anything other than a
    finding (an Issue) or an AmxError, and a damaged model folder always loads."""
    CHARS = list(',|()[]{}"\t =-?/@$:.*%°<>#\\') + ["\n", "a", "Z", "0", "id ", "key(", "unique(", "value, ", "in ", "readable ", "{x}"]

    def damage(self, rnd, text):
        for _ in range(rnd.randint(1, 4)):
            pos = rnd.randrange(len(text) + 1)
            if rnd.random() < 0.5:
                text = text[:pos] + rnd.choice(self.CHARS) + text[pos:]
            else:
                text = text[:pos] + text[pos + 1:]
        return text

    def test_damaged_files(self):
        rnd = random.Random(SEED)
        files = [(Path(folder) / rel, kind) for folder in (MODEL_DIR, SHOP_DIR) for rel, kind in amx2lib.model_files(folder) if kind and kind != "legend"]
        for number in range(400):
            path, kind = rnd.choice(files)
            lines = path.read_text(encoding="utf-8").split("\n")
            start = rnd.randrange(max(1, len(lines) - 20))
            text = self.damage(rnd, "\n".join(lines[:1] + lines[start:start + 20]))
            with self.subTest(number=number, file=str(path)):
                try:
                    value, issues = amx2lib.parse_file(kind, text, "damaged")
                    amx2lib.write_file(kind, value)
                    amx2lib.canonical_file_text(kind, text, "damaged")
                except amx2lib.AmxError:
                    pass

    def test_damaged_folders(self):
        rnd = random.Random(SEED)
        for number in range(15):
            folder = Path(tempfile.mkdtemp(prefix="amx2-damaged-"))
            self.addCleanup(shutil.rmtree, folder, True)
            shutil.copytree(SHOP_DIR, folder / "m")
            files = [rel for rel, kind in amx2lib.model_files(folder / "m") if kind and kind != "legend"]
            for rel in rnd.sample(files, 2):
                path = folder / "m" / rel
                path.write_text(self.damage(rnd, path.read_text(encoding="utf-8")), encoding="utf-8")
            with self.subTest(number=number):
                model = amx2lib.load_model(folder / "m")
                self.assertTrue(all(isinstance(i, amx2lib.Issue) for i in model.issues))
