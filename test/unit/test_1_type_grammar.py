"""The AMX/2 type and field grammar."""
import unittest

from helpers import amx2lib

P, R = amx2lib.prim, amx2lib.ref


def enum(*options):
    return {"kind": "enum", "options": list(options)}


def coll(kind, *args):
    return {"kind": kind, "args": list(args)}


class TypeGrammar(unittest.TestCase):
    CASES = [
        ("text", P("text")),
        ("Quote", R("Quote")),
        ("draft|sent|accepted", enum("draft", "sent", "accepted")),
        ("json|pdf|text", enum("json", "pdf", "text")),            # values that are also primitive names
        ("GET|POST", enum("GET", "POST")),                          # upper-case values are still an enum
        ("|only", enum("only")),                                    # enum with one value
        ("map|list|set", enum("map", "list", "set")),               # values that are also keywords
        ("Quote[]", coll("list", R("Quote"))),
        ("text[][]", coll("list", coll("list", P("text")))),       # nested lists
        ("(a|b)[]", coll("list", enum("a", "b"))),                  # list of enum values
        ("set[json|pdf|text]", coll("set", enum("json", "pdf", "text"))),
        ("set[a|b][]", coll("list", coll("set", enum("a", "b")))),
        ("map[text,int]", coll("map", P("text"), P("int"))),
        ("map[text,Quote[]]", coll("map", P("text"), coll("list", R("Quote")))),
        ("map[text,map[text,a|b]]", coll("map", P("text"), coll("map", P("text"), enum("a", "b")))),
        ("oneof[Quote,text]", coll("oneof", R("Quote"), P("text"))),
        ("oneof[int,decimal,a|b,Quote[]]", coll("oneof", P("int"), P("decimal"), enum("a", "b"), coll("list", R("Quote")))),
        ("set[oneof[Quote,Invoice]]", coll("set", coll("oneof", R("Quote"), R("Invoice")))),
    ]

    def test_parse_and_write_back(self):
        for text, expected in self.CASES:
            with self.subTest(text=text):
                self.assertEqual(amx2lib.parse_type(text), expected)
                self.assertEqual(amx2lib.type_to_amx2(expected), text)

    def test_rejected_types(self):
        cases = [
            ("string", "unknown_primitive"), ("datetime[]", "unknown_primitive"), ("set[integer]", "unknown_primitive"),
            ("a|b|a", "duplicate_enum_option"), ("set[x|y|x]", "duplicate_enum_option"),
            ("[text]", "malformed_collection"), ("text[", "malformed_collection"), ("text[3]", "malformed_collection"),
            ("set[text", "malformed_collection"), ("set[]", "syntax_error"), ("set[text,int]", "malformed_collection"),
            ("map[text]", "malformed_collection"), ("map[text,int,int]", "malformed_collection"), ("oneof[text]", "malformed_collection"),
            ("set", "malformed_collection"), ("map", "malformed_collection"), ("a|b[]", "malformed_collection"),
            ("(a|b", "malformed_collection"), ("", "syntax_error"), ("text extra", "syntax_error"), ("a||b", "syntax_error"),
        ]
        for text, code in cases:
            with self.subTest(text=text):
                with self.assertRaises(amx2lib.AmxError) as caught:
                    amx2lib.parse_type(text)
                self.assertEqual(caught.exception.code, code)


class FieldAndEntityLines(unittest.TestCase):
    def test_optional_unique_and_default(self):
        line = ('Sample: id id, sku text unique, code text? unique = "A,B", state on|off = on, retries int = 3, rate decimal = 0.5, '
                'active bool = true, unique bool, duration duration, tags text[]?')
        entity = amx2lib.parse_entity_line(line)
        self.assertEqual(entity["problems"], [])
        fields = {f["name"]: f for f in entity["fields"]}
        self.assertEqual(entity["fields"][0], amx2lib.ID_FIELD)
        self.assertTrue(fields["sku"]["unique"] and fields["sku"]["required"])
        self.assertTrue(fields["code"]["unique"] and not fields["code"]["required"])
        self.assertEqual(fields["code"]["default"], {"kind": "string", "value": "A,B"})   # a comma inside quoted text does not split the field
        self.assertEqual(fields["state"]["default"], {"kind": "word", "value": "on"})
        self.assertEqual(fields["retries"]["default"], {"kind": "number", "value": "3"})
        self.assertEqual(fields["unique"]["parsed_type"], P("bool"))                      # a field may be named unique
        self.assertNotIn("unique", fields["unique"])
        self.assertEqual(fields["duration"]["parsed_type"], P("duration"))                # a field may be named like its type
        self.assertEqual(amx2lib.entity_to_line(entity), line)

    def test_bad_defaults_and_bad_unique(self):
        for line, code in [("X: id id, state on|off = maybe", "bad_default"), ("X: id id, n int = 1.5", "bad_default"), ("X: id id, n int = \"1\"", "bad_default"),
                           ("X: id id, b bool = 1", "bad_default"), ("X: id id, t text = abc", "bad_default"), ("X: id id, q Quote = \"x\"", "bad_default"),
                           ("X: id id, l text[] = \"x\"", "bad_default"), ("X: id id, l text[] unique", "bad_unique"), ("X: id id, m map[text,int] unique", "bad_unique")]:
            with self.subTest(line=line):
                with self.assertRaises(amx2lib.AmxError) as caught:
                    amx2lib.parse_entity_line(line)
                self.assertEqual(caught.exception.code, code)

    def test_entity_with_only_the_id_field_and_stub(self):
        only_id = amx2lib.parse_entity_line("Empty: id id")
        self.assertEqual((only_id["fields"], only_id["problems"]), ([amx2lib.ID_FIELD], []))
        self.assertEqual(amx2lib.entity_to_line(only_id), "Empty: id id")
        stub = amx2lib.parse_entity_line("Elsewhere: ...")
        self.assertTrue(stub["stub"])
        self.assertEqual(stub["problems"], [])
        self.assertEqual(amx2lib.entity_to_line(stub), "Elsewhere: ...")

    def test_every_entity_must_start_with_the_written_id_field(self):
        cases = {"X: name text": "missing_id_field", "X:": "missing_id_field", "X: name text, id id": "missing_id_field",
                 "X: id text, name text": "bad_id_field", "X: id id?, name text": "bad_id_field", "X: id id unique, name text": "bad_id_field",
                 "X: id id, name text, name text": "duplicate_field", "X: id id, name text, id id": "duplicate_field"}
        for line, code in cases.items():
            with self.subTest(line=line):
                self.assertEqual([p.code for p in amx2lib.parse_entity_line(line)["problems"]], [code])

    def test_colon_after_a_field_name_gets_a_clear_message(self):
        with self.assertRaises(amx2lib.AmxError) as caught:
            amx2lib.parse_entity_line("Sample: id: id, name: text, size: int")
        self.assertEqual(caught.exception.code, "syntax_error")
        self.assertIn("no colon", caught.exception.message)

    def test_normalizer_repairs_only_harmless_slips(self):
        canonical = "Sample: id id, customer Organization, tags text[]?, formats set[json|pdf|text], kinds (a|b)[], lookup map[text,Quote[]]"
        cases = {
            "Sample: customer Organization, tags text[]?, formats set[json|pdf|text], kinds (a|b)[], lookup map[text,Quote[]]": ["missing id field added"],
            "Sample: customer Organization, id id, tags text[]?, formats set[json|pdf|text], kinds (a|b)[], lookup map[text,Quote[]]": ["id field moved to first place"],
            "Sample: id: id, customer: Organization, tags: text[]?, formats: set[json|pdf|text], kinds: (a|b)[], lookup: map[text,Quote[]]": ["colon after a field name removed"],
            "Sample:  id id, customer Organization,tags text[] ?, formats set[(json|pdf|text)], kinds (a|b)[], lookup map[text, Quote[]]": ["spacing or parentheses made canonical"],
            canonical: [],
        }
        for line, notes in cases.items():
            with self.subTest(line=line):
                self.assertEqual(amx2lib.normalize_entity_line(line), (canonical, notes))
        for line, code in {"Sample: id text, name text": "bad_id_field", "Sample: id id?, name text": "bad_id_field", "Sample: name string": "unknown_primitive",
                           "Sample: id id, name text, name text": "duplicate_field", "Sample: id id, tags a|b[]": "malformed_collection", "sample: id id, name text": "bad_entity_name"}.items():
            with self.subTest(line=line):
                with self.assertRaises(amx2lib.AmxError) as caught:
                    amx2lib.normalize_entity_line(line)
                self.assertEqual(caught.exception.code, code)

    def test_entity_name_must_start_with_a_capital(self):
        with self.assertRaises(amx2lib.AmxError) as caught:
            amx2lib.parse_entity_line("quote: id id, name text")
        self.assertEqual(caught.exception.code, "bad_entity_name")

    def test_text_level_rules(self):
        codes = lambda text, **kw: [i.code for i in amx2lib.parse_text(text, **kw).issues]
        self.assertEqual(codes("$m\nA: id id, b B\nB: id id, name text\n"), [])
        self.assertEqual(codes("A: id id, name text\n"), ["entity_outside_module"])
        self.assertEqual(codes("$m\nA: id id, name text\nA: id id, name text\n"), ["duplicate_entity"])
        self.assertEqual(codes("$m\nA: id id, name text\n$m\nB: id id, name text\n"), ["duplicate_module"])
        self.assertEqual(codes("$m\nA: id id, b B\n"), ["unknown_reference"])
        self.assertEqual(codes("$m\nA: id id, b B\nB: ...\n"), [])                               # a stub line defines the name
        self.assertEqual(codes("$m\nA: id id, b B\nB: ...\n", allow_stubs=False), ["stub_not_allowed"])
        self.assertEqual(codes("$m\nA: name text\n"), ["missing_id_field"])                       # the id field is always written
        self.assertEqual(codes("$m\nA:  id id, name   text\n"), ["non_canonical"])               # extra spaces
        self.assertEqual(codes("$m\nA: id id, name text"), ["non_canonical"])                     # no final line break
        self.assertEqual(codes("$m\n\nA: id id, name text\n"), ["non_canonical"])               # empty line
        self.assertEqual(codes("$m\nA: id id, tags (text)[]\n"), ["non_canonical"])              # needless parentheses


if __name__ == "__main__":
    unittest.main()
