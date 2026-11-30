#!/usr/bin/env python3
"""AMX/2 core library (standard library only).

This is the one library that every AMX/2 tool uses. It is split into three modules:

* `amx2lib` (this file): the structure notation (types, fields and their marks, entity lines,
  texts and context slices), the model folder (index, module files, provenance, the predicate
  rules file), and the validator that ties all files together;
* `amx2prose`: the tab-separated prose and table files (entity and field meanings, prose rules,
  decisions, named checks, basis);
* `amx2data`: the catalog data files (`catalogs/<catalog>.amx2` and `<catalog>.text.amx2`).

No tool keeps its own parser. Every parser has a writer that gives the canonical text, and
`parse(write(x)) == x` holds for every in-memory value.

In-memory shapes (the "typed model"; every key is listed, optional keys are present only when used):

    type    {"kind": "primitive", "name": "text"}
            {"kind": "reference", "target": "Quote"}
            {"kind": "enum", "options": ["a", "b"]}          a one-value enum written (a) also has "paren": True;
                                                             written |a it has no such key
            {"kind": "list" | "set", "args": [T]}
            {"kind": "map", "args": [K, V]}
            {"kind": "oneof", "args": [T1, T2, ...]}
    field   {"name", "parsed_type", "required"}            always
            "derived": True                                written /name
            "unit": "mm"                                   in mm
            "bounds": [[">=", "0"], ["<=", "100"]]         lower bound first; numbers in canonical form
            "checks": ["iso_4217", "nonempty"]             named checks other than unique, sorted
            "unique": True                                 the named check unique
            "default": {"kind": "number"|"string"|"word", "value": ...}
    entity  {"name", "fields", "stub"}                     fields include the written id field, if there is one
            "key": ["a", "b"]                              identity key(a,b); no id field then
            "value": True                                  a value entity: no identity
            "unique_groups": [["a", "b"], ...]             unique(a,b) items, in written order
            "module", "source"                             set by the loaders

Every finding is an `Issue` with a code from ERROR_CODES, a place `file:line:column` and a message
that says what is wrong and what is expected.
"""
from __future__ import annotations

from collections import Counter, OrderedDict
from decimal import Decimal
import json
from pathlib import Path
import re

PRIMITIVES = (
    "id", "text", "int", "decimal", "bool", "instant", "hash", "json",
    "quantity", "type_ref", "local_date", "duration", "uri",
)
COLLECTION_KEYWORDS = ("set", "map", "oneof")
IDENT = r"[A-Za-z_][A-Za-z0-9_]*"
IDENT_RE = re.compile(IDENT)
ENTITY_NAME_RE = re.compile(r"[A-Z][A-Za-z0-9_]*\Z")
MODULE_NAME_RE = re.compile(IDENT + r"\Z")
NUMBER_RE = re.compile(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?")
INTEGER_RE = re.compile(r"-?(?:0|[1-9][0-9]*)\Z")
CHECK_NAME_RE = re.compile(r"[a-z][a-z0-9_]*\Z")
UNIT_RE = re.compile(r"(?:[^\W\d]|[%°])(?:\w|[/%°])*\Z")
BOUND_OPERATORS = (">", ">=", "<", "<=")
LOWER_OPERATORS = (">", ">=")
STUB_BODY = "..."

INDEX_MAGIC = "AMX/2 index"
PROVENANCE_MAGIC = "AMX/2 provenance"
RULES_MAGIC = "AMX/2 rules"
MEANING_HEADER = "entity\treview\tmeaning"
INDEX_KEYS = ("catalog", "version", "status")
PROVENANCE_KEYS = ("last_uid",)
UID_RE = re.compile(r"E([0-9]{4,})\Z")
REVIEW_STATES = ("unreviewed", "reviewed")
RULE_PREDICATES = ("unique", "positive", "nonnegative", "same", "not_before")

# Named checks whose meaning the notation fixes. `unique` and `readable` are always known; a model
# that uses any other named check must define it in checks.tsv.
RESERVED_CHECKS = ("unique", "readable")
# Named checks the tools can evaluate on catalog values, with the types they apply to.
# "textual" means text, or a list or set of text. "numeric" means decimal, or a list or set of decimal.
KNOWN_CHECKS = {
    "nonempty": "textual_or_collection",
    "iso_3166_1": "textual",
    "iso_4217": "textual",
    "bcp_47": "textual",
    "iana_time_zone": "textual",
    "iana_media_type": "textual",
    "currency_scale": "numeric",
}
# The words that cannot be named checks because they are marks of the notation.
RESERVED_MARK_WORDS = ("in",)

# Every error code the tools can report, with one line on what it means.
ERROR_CODES = {
    # lines and types
    "syntax_error": "the text does not follow the grammar",
    "bad_entity_name": "an entity name does not start with a capital letter",
    "unknown_primitive": "a lowercase type that is not a primitive",
    "malformed_collection": "a list, set, map or oneof is written wrongly",
    "duplicate_enum_option": "an enum value is written twice",
    "duplicate_field": "a field name is written twice in one entity",
    "missing_id_field": "the line does not start with id id, key(...) or value",
    "bad_id_field": "the id field has another type or marks other than readable",
    "bad_default": "a default value does not fit its field",
    "bad_unique": "the mark unique or an item unique(...) is used where it is not allowed",
    "duplicate_unique": "the same combination of fields is unique twice, or is the key",
    "bad_key": "key(...) names a field that cannot be part of the key",
    "bad_value_entity": "a value entity has identity, a unique constraint or a reference to an entity with identity",
    "value_cycle": "value entities embed each other in a cycle",
    "bad_derived": "a derived field is in the key or a unique constraint, or has a default",
    "bad_unit": "a unit is written wrongly or on a type that is not a number",
    "unknown_unit": "a unit is not an identifier of the Unit table of the catalogs",
    "bad_bound": "a bound is written wrongly, on a type that is not a number, or the bounds leave no value",
    "duplicate_check": "a named check is written twice on one field",
    "unknown_check": "a named check is not defined in checks.tsv",
    "bad_check_type": "a named check is on a type it does not apply to",
    "bad_readable": "the check readable is on a field that is not the id field",
    "one_value_enum_bar": "a one-value enum is written |a; the extended notation writes (a)",
    "non_canonical": "the text means the right thing but is not written in canonical form",
    # texts
    "entity_outside_module": "an entity line comes before any $module line",
    "duplicate_module": "a module starts twice",
    "duplicate_entity": "an entity is defined twice",
    "unknown_reference": "a type names an entity that is not defined",
    "stub_not_allowed": "a stub line Name: ... is outside a context slice",
    # model folder
    "missing_file": "a required file is missing",
    "bad_encoding": "a file is not UTF-8",
    "bad_header": "the header lines of a file are missing or wrong",
    "duplicate_header": "a header line is written twice",
    "bad_module_file": "a module file does not hold exactly its own module",
    "module_not_in_index": "a module file is not listed in the index",
    "duplicate_index_entry": "the index lists an entity twice",
    "index_module_split": "a module is in more than one block of the index",
    "index_missing_entity": "the index lists an entity that the module files do not define",
    "entity_not_in_index": "an entity of the module files is not in the index",
    "index_order_mismatch": "the index lists the entities of a module in another order than the module file",
    # provenance and identity
    "duplicate_uid": "an identifier is used twice",
    "retired_uid_reused": "a retired identifier is used again",
    "uid_missing": "a line of an assigned identifier was deleted",
    "uid_beyond_counter": "an identifier is higher than %last_uid",
    "duplicate_provenance_entry": "an entity has two identifiers",
    "provenance_unknown_entity": "provenance names an entity that the model does not define",
    "provenance_missing_entity": "an entity has no identifier",
    "uid_removed": "an identifier of the earlier provenance file is gone",
    "uid_counter_lowered": "%last_uid went down",
    # meaning layers
    "meaning_unknown_entity": "an entity meaning names an entity that the model does not define",
    "meaning_missing_entity": "an entity has no meaning phrase",
    "duplicate_meaning": "an entity or field has two meaning lines",
    "bad_review_state": "the review state is not unreviewed or reviewed",
    "field_meaning_unknown_field": "a field meaning names a field that does not exist",
    "field_meaning_wrong_module": "a field meaning is in the file of another module",
    "derived_without_meaning": "a derived field has no field meaning that says where its value comes from",
    # predicate rules
    "rule_syntax": "a predicate rule is written wrongly",
    "duplicate_rule": "a rule identifier is used twice",
    "rule_bad_header": "the header of the rules file is wrong",
    "rule_unknown_predicate": "a predicate rule uses an unknown predicate",
    "rule_unknown_entity": "a rule names an entity that does not exist",
    "rule_unknown_field": "a rule names a field that does not exist",
    "rule_bad_path": "a rule path steps through a field that is not a reference",
    "rule_bad_arguments": "a predicate rule has the wrong arguments",
    "rule_type_mismatch": "the types of a predicate rule do not fit",
    # prose rules, decisions, named checks, basis
    "scope_unknown_name": "a scope names an entity or field that does not exist",
    "scope_empty": "a rule has no scope",
    "rule_wrong_module": "the first entity of a rule scope is not in the module of the rules file",
    "bad_rule_id": "a rule identifier is written wrongly",
    "bad_decision_id": "a decision identifier is not D and three digits",
    "bad_decision_status": "a decision status is not agreed or proposed",
    "duplicate_decision": "a decision identifier is used twice",
    "decision_order": "decisions are not in ascending order",
    "duplicate_check_definition": "checks.tsv defines a named check twice",
    "bad_check_name": "checks.tsv defines a name that is not a lowercase word or is a reserved word",
    "unused_check": "checks.tsv defines a named check that no field uses (a warning)",
    "bad_basis": "a basis value is not one lowercase word in snake_case",
    "basis_unknown_field": "basis.tsv names a field that does not exist",
    "duplicate_basis": "basis.tsv names a field twice",
    # catalog data
    "catalog_bad_file": "a catalog file has a wrong name, first line or partner file",
    "catalog_bad_header": "a table header names a column that cannot be there",
    "catalog_empty_table": "a table has no record",
    "catalog_value_count": "a record has another number of values than the header has columns",
    "catalog_bad_value": "a value does not fit the type, enum, bounds or checks of its column",
    "catalog_missing_value": "a required field or column has no value",
    "catalog_unresolved_reference": "a reference value names no record of the target",
    "catalog_duplicate_record": "two records of one type have the same identifier or key",
    "catalog_duplicate_value": "two records have the same value in a unique column or combination",
    "catalog_template": "a {name} in a value names nothing, names an empty value, or the names form a cycle",
    "catalog_unused_local": "a local name of a header is used in no {name}",
    "catalog_text_unknown_record": "a text table holds a record that the data tables do not have",
    "catalog_column_conflict": "two tables give the same column different types or values",
    # known model errors
    "known_error_not_found": "the known-errors file lists an error that the validator no longer finds",
}


class AmxError(Exception):
    """One problem in AMX text. `code` is a short stable name that tests can match.
    `column` is the 1-based character position in the line, when it is known."""

    def __init__(self, code, message, column=None):
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message
        self.column = column


class Issue:
    """One validation finding with its place: `file`, `file:line` or `file:line:column`."""

    def __init__(self, code, where, message, severity="error"):
        self.code = code
        self.where = where
        self.message = message
        self.severity = severity

    def __repr__(self):
        return f"{self.severity.upper()} {self.code} [{self.where}] {self.message}"

    def __eq__(self, other):
        return isinstance(other, Issue) and (self.code, self.where, self.message, self.severity) == (other.code, other.where, other.message, other.severity)

    def __hash__(self):
        return hash((self.code, self.where, self.message, self.severity))

    def as_dict(self):
        return {"severity": self.severity, "code": self.code, "where": self.where, "message": self.message}


def place(source, line=None, column=None):
    """The place of a finding: file, file:line or file:line:column."""
    out = str(source)
    if line is not None:
        out += f":{line}"
        if column is not None:
            out += f":{column}"
    return out


def issue_from(exc, source, line, column_offset=0):
    """An Issue for an AmxError raised while reading one line. `column_offset` is added to the column of the error."""
    column = None if exc.column is None else exc.column + column_offset
    return Issue(exc.code, place(source, line, column), exc.message)


# --------------------------------------------------------------------------
# Numbers
# --------------------------------------------------------------------------

def canonical_number(text):
    """The canonical spelling of a number: no trailing zeros after the point, no point without
    digits after it, no minus sign on zero. `1.50` -> `1.5`, `2.0` -> `2`, `-0` -> `0`."""
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    if text in ("-0", ""):
        text = "0"
    return text


# --------------------------------------------------------------------------
# Types: AMX/2 text <-> type objects
# --------------------------------------------------------------------------

def prim(name):
    return {"kind": "primitive", "name": name}


def ref(target):
    return {"kind": "reference", "target": target}


ID_FIELD = {"name": "id", "parsed_type": prim("id"), "required": True}
READABLE_ID_FIELD = {"name": "id", "parsed_type": prim("id"), "required": True, "checks": ["readable"]}


class _Cursor:
    def __init__(self, text, pos=0):
        self.s = text
        self.i = pos

    def fail(self, code, message, at=None):
        return AmxError(code, message, column=(self.i if at is None else at) + 1)

    def skip_spaces(self):
        while self.i < len(self.s) and self.s[self.i] == " ":
            self.i += 1

    def peek(self, token):
        return self.s.startswith(token, self.i)

    def at_end(self):
        return self.i >= len(self.s)

    def ident(self, what="a name"):
        m = IDENT_RE.match(self.s, self.i)
        if not m:
            found = self.s[self.i:self.i + 12] or "end of text"
            raise self.fail("syntax_error", f"expected {what} but found {found!r} in {self.s!r}")
        self.i = m.end()
        return m.group(0)


class TypeParser(_Cursor):
    """Parser for one AMX/2 type. It accepts extra spaces; the canonical check is done by the caller."""

    def expect(self, token, code="malformed_collection"):
        self.skip_spaces()
        if not self.peek(token):
            found = self.s[self.i:self.i + 12] or "end of text"
            raise self.fail(code, f"expected {token!r} but found {found!r} in type {self.s!r}")
        self.i += len(token)

    def parse_type(self):
        self.skip_spaces()
        parsed, bare_enum = self._primary()
        while self.peek("["):
            if not self.peek("[]"):
                raise self.fail("malformed_collection", f"a list is written T[]; found {self.s[self.i:self.i + 8]!r} in type {self.s!r}")
            if bare_enum:
                raise self.fail("malformed_collection", f"a list of enum values needs parentheses, for example (a|b)[]; found type {self.s!r}")
            self.i += 2
            parsed, bare_enum = {"kind": "list", "args": [parsed]}, False
        return parsed

    def _enum(self, first, start):
        options = [first]
        while self.peek("|"):
            self.i += 1
            options.append(self.ident("an enum value"))
        duplicates = sorted(k for k, n in Counter(options).items() if n > 1)
        if duplicates:
            raise self.fail("duplicate_enum_option", f"enum value written more than once: {', '.join(duplicates)}", at=start)
        return {"kind": "enum", "options": options}

    def _primary(self):
        if self.at_end():
            raise self.fail("syntax_error", f"a type is missing in {self.s!r}")
        start = self.i
        if self.peek("("):
            self.i += 1
            self.skip_spaces()
            # (a): a one-value enum, when a is one lowercase word that is not a primitive
            m = re.compile(r"([a-z_][A-Za-z0-9_]*) *\)").match(self.s, self.i)
            if m and can_be_paren_enum(m.group(1)):
                self.i = m.end()
                return {"kind": "enum", "options": [m.group(1)], "paren": True}, False
            inner = self.parse_type()
            self.expect(")")
            return inner, False
        if self.peek("["):
            raise self.fail("malformed_collection", f"a list is written T[], not [T]; found type {self.s!r}")
        if self.peek("|"):
            self.i += 1
            return self._enum(self.ident("an enum value"), start), True
        word = self.ident("a type")
        if word in COLLECTION_KEYWORDS and self.peek("["):
            self.i += 1
            args = [self.parse_type()]
            self.skip_spaces()
            while self.peek(","):
                self.i += 1
                args.append(self.parse_type())
                self.skip_spaces()
            self.expect("]")
            wanted = {"set": "exactly 1 type", "map": "exactly 2 types", "oneof": "2 or more types"}[word]
            valid = {"set": len(args) == 1, "map": len(args) == 2, "oneof": len(args) >= 2}[word]
            if not valid:
                raise self.fail("malformed_collection", f"{word}[...] needs {wanted}; found {len(args)} in type {self.s!r}", at=start)
            return {"kind": word, "args": args}, False
        if self.peek("|"):
            return self._enum(word, start), True
        if word in COLLECTION_KEYWORDS:
            raise self.fail("malformed_collection", f"{word} must be followed by [...] in type {self.s!r}", at=start)
        if word[0].isupper():
            return ref(word), False
        if word in PRIMITIVES:
            return prim(word), False
        raise self.fail("unknown_primitive", f"{word!r} is not a primitive type; primitives are: {' '.join(PRIMITIVES)}; "
                                             f"a one-value enum is written ({word})", at=start)


def parse_type(text):
    parser = TypeParser(text)
    parsed = parser.parse_type()
    parser.skip_spaces()
    if not parser.at_end():
        raise parser.fail("syntax_error", f"unexpected text {parser.s[parser.i:]!r} after type in {text!r}")
    return parsed


def type_to_amx2(parsed):
    kind = parsed["kind"]
    if kind == "primitive":
        return parsed["name"]
    if kind == "reference":
        return parsed["target"]
    if kind == "enum":
        options = parsed["options"]
        if len(options) > 1:
            return "|".join(options)
        return "(" + options[0] + ")" if parsed.get("paren") else "|" + options[0]
    if kind == "list":
        inner = type_to_amx2(parsed["args"][0])
        if parsed["args"][0]["kind"] == "enum" and not parsed["args"][0].get("paren"):
            inner = "(" + inner + ")"
        return inner + "[]"
    if kind in COLLECTION_KEYWORDS:
        return kind + "[" + ",".join(type_to_amx2(a) for a in parsed["args"]) + "]"
    raise AmxError("internal", f"unknown type kind {kind!r}")


def plain_type(parsed):
    """The type without spelling details (the two spellings of a one-value enum mean the same)."""
    out = {k: v for k, v in parsed.items() if k != "paren"}
    if "args" in out:
        out["args"] = [plain_type(a) for a in out["args"]]
    return out


def walk_type(parsed):
    yield parsed
    for arg in parsed.get("args", []):
        yield from walk_type(arg)


def referenced_names(parsed):
    return [t["target"] for t in walk_type(parsed) if t["kind"] == "reference"]


def element_type(parsed):
    """The item type of a list or set; the type itself otherwise."""
    while parsed["kind"] in ("list", "set"):
        parsed = parsed["args"][0]
    return parsed


def is_numeric(parsed, names=("int", "decimal")):
    """True for int or decimal, or a list or set of them (at any depth)."""
    inner = element_type(parsed)
    return inner["kind"] == "primitive" and inner["name"] in names


# --------------------------------------------------------------------------
# Fields and entity lines
# --------------------------------------------------------------------------

def split_items(body, offset=0):
    """Split a list of items at commas that are outside brackets, parentheses and quoted text.
    Returns [(item text without outer spaces, 1-based column of the item in the line)]."""
    parts, depth, start, in_string, i = [], [], 0, False, 0
    pairs = {"]": "[", ")": "("}
    while i < len(body):
        c = body[i]
        if in_string:
            if c == "\\":
                i += 1
            elif c == '"':
                in_string = False
        elif c == '"':
            in_string = True
        elif c in "[(":
            depth.append(c)
        elif c in "])":
            if not depth or depth.pop() != pairs[c]:
                raise AmxError("malformed_collection", f"bracket {c!r} has no matching opening bracket in {body!r}", column=offset + i + 1)
        elif c == "," and not depth:
            parts.append((start, i))
            start = i + 1
        i += 1
    if in_string:
        raise AmxError("syntax_error", f"quoted text is not closed in {body!r}", column=offset + len(body))
    if depth:
        raise AmxError("malformed_collection", f"bracket {depth[-1]!r} is not closed in {body!r}", column=offset + len(body))
    parts.append((start, len(body)))
    out = []
    for a, b in parts:
        raw = body[a:b]
        text = raw.strip()
        if not text:
            raise AmxError("syntax_error", f"empty item between commas in {body!r}", column=offset + a + 1)
        out.append((text, offset + a + (len(raw) - len(raw.lstrip())) + 1))
    return out


def split_fields(body):
    """Split the field list at commas that are outside brackets and outside quoted text."""
    return [text for text, _ in split_items(body)]


def _parse_default(cursor):
    cursor.skip_spaces()
    if cursor.peek('"'):
        try:
            value, end = json.JSONDecoder().raw_decode(cursor.s, cursor.i)
        except ValueError:
            raise cursor.fail("syntax_error", f"default text is not a valid quoted string in {cursor.s!r}")
        if not isinstance(value, str):
            raise cursor.fail("syntax_error", f"default text is not a valid quoted string in {cursor.s!r}")
        cursor.i = end
        return {"kind": "string", "value": value}
    m = NUMBER_RE.match(cursor.s, cursor.i)
    if m and not IDENT_RE.match(cursor.s, m.end()):
        cursor.i = m.end()
        return {"kind": "number", "value": canonical_number(m.group(0))}
    return {"kind": "word", "value": cursor.ident("a default value")}


def default_to_text(default):
    if default["kind"] == "string":
        return json.dumps(default["value"], ensure_ascii=False)
    return default["value"]


def check_default(parsed_type, default):
    """Raise AmxError when the default value does not fit the type."""
    kind = parsed_type["kind"]
    shown = default_to_text(default)
    if kind == "enum":
        if default["kind"] != "word" or default["value"] not in parsed_type["options"]:
            raise AmxError("bad_default", f"default {shown} is not one of the enum values {'|'.join(parsed_type['options'])}")
        return
    if kind != "primitive":
        raise AmxError("bad_default", f"a default value is allowed only on primitive and enum types, not on {type_to_amx2(parsed_type)}")
    name = parsed_type["name"]
    if name == "bool":
        ok = default["kind"] == "word" and default["value"] in ("true", "false")
    elif name == "int":
        ok = default["kind"] == "number" and bool(INTEGER_RE.match(default["value"]))
    elif name == "decimal":
        ok = default["kind"] == "number"
    elif name == "json":
        ok = default["kind"] in ("string", "number") or default["value"] in ("true", "false", "null")
    else:
        ok = default["kind"] == "string"
    if not ok:
        raise AmxError("bad_default", f"default {shown} does not fit type {name}")


def _in_bounds(number, bounds):
    value = Decimal(number)
    for op, limit in bounds:
        limit = Decimal(limit)
        if not {">": value > limit, ">=": value >= limit, "<": value < limit, "<=": value <= limit}[op]:
            return False
    return True


def bounds_text(bounds):
    return " ".join(f"{op} {number}" for op, number in bounds)


def _read_token(cursor):
    start = cursor.i
    while cursor.i < len(cursor.s) and cursor.s[cursor.i] != " ":
        cursor.i += 1
    return cursor.s[start:cursor.i], start


MARK_ORDER = ("unit", "bound", "check", "default")


def parse_field(text, notes=None):
    """Parse one field: [/]name type[?] [in unit] [bounds] [named checks] [= default].

    The marks may come in any order and with extra spaces; the canonical writer puts them in the
    order unit, bounds, named checks (alphabetical, unique among them), default. When `notes` is a
    list, a note is added there for each repair the canonical form makes beyond spacing."""
    cursor = TypeParser(text)
    cursor.skip_spaces()
    derived = False
    if cursor.peek("/"):
        derived = True
        cursor.i += 1
    name = cursor.ident("a field name")
    if cursor.peek(":"):
        raise cursor.fail("syntax_error", f"field {name!r} is followed by a colon; a field is written 'name type', with a space and no colon, in {text!r}")
    if cursor.at_end() or not cursor.peek(" "):
        raise cursor.fail("syntax_error", f"field {name!r} has no type; a field is written 'name type' in {text!r}")
    parsed_type = cursor.parse_type()
    field = {"name": name, "parsed_type": parsed_type, "required": True}
    cursor.skip_spaces()
    if cursor.peek("?"):
        cursor.i += 1
        field["required"] = False
    unit, bounds, checks, seen_kinds = None, [], [], []
    while True:
        cursor.skip_spaces()
        if cursor.at_end():
            break
        start = cursor.i
        if cursor.peek("=") and not cursor.peek("=="):
            cursor.i += 1
            if not cursor.peek(" "):
                raise cursor.fail("syntax_error", f"a default is written '= value', with a space after '='; found {text[start:start + 12]!r}", at=start)
            field["default"] = _parse_default(cursor)
            seen_kinds.append("default")
            cursor.skip_spaces()
            if not cursor.at_end():
                raise cursor.fail("syntax_error", f"the default value must be the last mark of the field; found {cursor.s[cursor.i:]!r} after it in {text!r}")
            break
        token, start = _read_token(cursor)
        if token == "?":
            raise cursor.fail("syntax_error", f"'?' must come directly after the type, as in 'name text?'; found it after other marks in {text!r}", at=start)
        if token == "in":
            cursor.skip_spaces()
            unit_token, unit_start = _read_token(cursor)
            if not unit_token:
                raise cursor.fail("bad_unit", f"'in' must be followed by a unit, as in 'in mm'; found nothing in {text!r}", at=start)
            if not UNIT_RE.match(unit_token):
                raise cursor.fail("bad_unit", f"{unit_token!r} is not a unit identifier: it starts with a letter, % or °, and holds letters, digits, _, /, % or °", at=unit_start)
            if unit is not None:
                raise cursor.fail("bad_unit", f"a field has at most one unit; found 'in {unit}' and 'in {unit_token}'", at=start)
            unit = unit_token
            seen_kinds.append("unit")
            continue
        if token in BOUND_OPERATORS:
            cursor.skip_spaces()
            number_token, number_start = _read_token(cursor)
            m = NUMBER_RE.fullmatch(number_token)
            if not m:
                raise cursor.fail("bad_bound", f"a bound is an operator and a number, as in '>= 0' or '< -2.5'; {number_token or 'nothing'!r} is not a number", at=number_start)
            bounds.append([token, canonical_number(number_token)])
            if canonical_number(number_token) != number_token and notes is not None:
                notes.append("number written in canonical form")
            seen_kinds.append("bound")
            continue
        if re.fullmatch(r"[<>]=?-?[0-9.]+", token):
            raise cursor.fail("bad_bound", f"a bound needs a space between the operator and the number, as in '>= 0'; found {token!r}", at=start)
        if CHECK_NAME_RE.match(token) and token not in RESERVED_MARK_WORDS:
            if token in checks:
                raise cursor.fail("duplicate_check", f"named check {token} is written twice on field {name}", at=start)
            checks.append(token)
            seen_kinds.append("check")
            continue
        raise cursor.fail("syntax_error", f"unexpected mark {token!r} in field {text!r}; after a type come 'in unit', bounds such as '>= 0', "
                                         f"lowercase named checks and '= default'", at=start)
    if notes is not None and seen_kinds != sorted(seen_kinds, key=MARK_ORDER.index):
        notes.append("marks put in canonical order")
    if notes is not None and [c for c in checks] != sorted(checks):
        notes.append("named checks put in alphabetical order")
    if derived:
        field["derived"] = True
    if unit is not None:
        field["unit"] = unit
    if bounds:
        lowers = [b for b in bounds if b[0] in LOWER_OPERATORS]
        uppers = [b for b in bounds if b[0] not in LOWER_OPERATORS]
        if len(lowers) > 1 or len(uppers) > 1:
            raise AmxError("bad_bound", f"field {name} has at most one lower bound (> or >=) and one upper bound (< or <=); found {bounds_text(bounds)}")
        field["bounds"] = lowers + uppers
    if "unique" in checks:
        checks.remove("unique")
        field["unique"] = True
    if checks:
        field["checks"] = sorted(checks)
    # rules that need only the field itself
    if field.get("unique") and parsed_type["kind"] not in ("primitive", "reference", "enum"):
        raise AmxError("bad_unique", f"unique is allowed only on primitive, reference and enum types, not on {type_to_amx2(parsed_type)}")
    if unit is not None and not is_numeric(parsed_type):
        raise AmxError("bad_unit", f"'in {unit}' is allowed only on int or decimal, or a list or set of them; field {name} has type {type_to_amx2(parsed_type)}")
    if bounds:
        if not is_numeric(parsed_type):
            raise AmxError("bad_bound", f"a bound is allowed only on int or decimal, or a list or set of them; field {name} has type {type_to_amx2(parsed_type)}")
        if is_numeric(parsed_type, ("int",)) and not all(INTEGER_RE.match(n) for _, n in bounds):
            raise AmxError("bad_bound", f"field {name} is an int, so its bounds must be whole numbers; found {bounds_text(field['bounds'])}")
        if len(field["bounds"]) == 2:
            (lop, low), (uop, high) = field["bounds"]
            low, high = Decimal(low), Decimal(high)
            if low > high or (low == high and (lop == ">" or uop == "<")):
                raise AmxError("bad_bound", f"the bounds of field {name} leave no value: {bounds_text(field['bounds'])}")
    if derived:
        if "default" in field:
            raise AmxError("bad_derived", f"derived field /{name} is computed, so it has no default")
        if field.get("unique"):
            raise AmxError("bad_derived", f"derived field /{name} is computed, so it cannot be marked unique")
    if "default" in field:
        check_default(parsed_type, field["default"])
        if field["default"]["kind"] == "number" and field.get("bounds") and not _in_bounds(field["default"]["value"], field["bounds"]):
            raise AmxError("bad_default", f"default {field['default']['value']} of field {name} is outside its bounds {bounds_text(field['bounds'])}")
    return field


def field_to_amx2(field):
    text = ("/" if field.get("derived") else "") + field["name"] + " " + type_to_amx2(field["parsed_type"])
    if not field["required"]:
        text += "?"
    if field.get("unit") is not None:
        text += " in " + field["unit"]
    if field.get("bounds"):
        text += " " + bounds_text(field["bounds"])
    names = list(field.get("checks", [])) + (["unique"] if field.get("unique") else [])
    for name in sorted(names):
        text += " " + name
    if "default" in field:
        text += " = " + default_to_text(field["default"])
    return text


def identity_to_amx2(entity):
    if entity.get("value"):
        return "value"
    if entity.get("key") is not None:
        return "key(" + ",".join(entity["key"]) + ")"
    return None


def entity_to_line(entity):
    if entity.get("stub"):
        return f"{entity['name']}: {STUB_BODY}"
    items = []
    identity = identity_to_amx2(entity)
    if identity:
        items.append(identity)
    items.extend(field_to_amx2(f) for f in entity["fields"])
    items.extend("unique(" + ",".join(group) + ")" for group in entity.get("unique_groups", []))
    if not items:
        return entity["name"] + ":"
    return entity["name"] + ": " + ", ".join(items)


_NAME_LIST_RE = re.compile(r"\s*\(\s*(" + IDENT + r"(?:\s*,\s*" + IDENT + r")*)\s*\)\s*\Z")


def _name_list(text, word):
    m = _NAME_LIST_RE.match(text[len(word):])
    if not m:
        raise AmxError("syntax_error", f"{word}(...) holds field names separated by commas, as in {word}(a,b); found {text!r}")
    return [n.strip() for n in m.group(1).split(",")]


def _is_group(text, word):
    """key(...) and unique(...) have no space before the parenthesis. With a space, `unique (a|b)` is a
    field named unique whose type is in parentheses."""
    return text.startswith(word + "(")


def is_identity_field(field):
    return field == ID_FIELD or field == READABLE_ID_FIELD


def _entity_problems(entity, id_column):
    """Findings that need only the entity line itself. Returns [(AmxError, column)]."""
    problems = []
    name, fields = entity["name"], entity["fields"]
    names = [f["name"] for f in fields]
    by_name = {f["name"]: f for f in fields}
    if entity.get("value") or entity.get("key") is not None:
        kind = "a value entity" if entity.get("value") else "an entity with key(...)"
        if "id" in names:
            code = "bad_value_entity" if entity.get("value") else "bad_key"
            problems.append(AmxError(code, f"{name} is {kind}, so it has no field id; remove the field id"))
    elif not fields or fields[0]["name"] != "id":
        problems.append(AmxError("missing_id_field", f"entity {name} must start with the field 'id id' (or 'id id readable', key(...) or value)"))
    elif not is_identity_field(fields[0]):
        problems.append(AmxError("bad_id_field", f"the first field of {name} must be exactly 'id id' or 'id id readable' (type id, required, no other mark)"))
    for position, f in enumerate(fields):
        if "readable" in f.get("checks", []) and not (position == 0 and f["name"] == "id"):
            problems.append(AmxError("bad_readable", f"readable marks only the id field; {name}.{f['name']} cannot have it"))
    key = entity.get("key")
    if key is not None:
        if len(set(key)) != len(key):
            problems.append(AmxError("bad_key", f"key({','.join(key)}) of {name} names a field twice"))
        for k in key:
            f = by_name.get(k)
            if f is None:
                problems.append(AmxError("bad_key", f"key({','.join(key)}) of {name} names {k}, which is not a field of {name}"))
            elif f.get("derived"):
                problems.append(AmxError("bad_key", f"key field {name}.{k} is derived; a key field is stored"))
            elif not f["required"]:
                problems.append(AmxError("bad_key", f"key field {name}.{k} is optional; a key field is required"))
            elif f["parsed_type"]["kind"] not in ("primitive", "reference", "enum"):
                problems.append(AmxError("bad_key", f"key field {name}.{k} has type {type_to_amx2(f['parsed_type'])}; a key field has a primitive, reference or enum type"))
    seen_groups = [frozenset(key)] if key else []
    for group in entity.get("unique_groups", []):
        shown = f"unique({','.join(group)})"
        if entity.get("value"):
            problems.append(AmxError("bad_value_entity", f"{name} is a value entity, so it has no {shown}"))
            continue
        if len(group) < 2:
            problems.append(AmxError("bad_unique", f"{shown} of {name} names one field; write the mark unique after that field instead"))
        if len(set(group)) != len(group):
            problems.append(AmxError("bad_unique", f"{shown} of {name} names a field twice"))
        for g in group:
            f = by_name.get(g)
            if f is None:
                problems.append(AmxError("bad_unique", f"{shown} of {name} names {g}, which is not a field of {name}"))
            elif f.get("derived"):
                problems.append(AmxError("bad_derived", f"derived field {name}.{g} is in {shown}; a derived field is computed and is in no unique constraint"))
            elif f["parsed_type"]["kind"] not in ("primitive", "reference", "enum"):
                problems.append(AmxError("bad_unique", f"{name}.{g} in {shown} has type {type_to_amx2(f['parsed_type'])}; a field of a unique constraint has a primitive, reference or enum type"))
        if frozenset(group) in seen_groups:
            problems.append(AmxError("duplicate_unique", f"{shown} of {name} repeats the key or another unique(...) with the same fields"))
        seen_groups.append(frozenset(group))
    if entity.get("value"):
        for f in fields:
            if f.get("unique"):
                problems.append(AmxError("bad_value_entity", f"{name} is a value entity, so its field {f['name']} cannot be unique"))
    return [(p, id_column) for p in problems]


def parse_entity_line(line):
    """Parse one entity line. Returns the entity; `entity["problems"]` lists non-fatal findings
    (AmxError objects, each with its column when known)."""
    m = re.match(r"\s*(" + IDENT + r")\s*:(.*)\Z", line, re.S)
    if not m:
        raise AmxError("syntax_error", f"an entity is written 'Name: id id, field type, field type'; found {line[:60]!r}", column=1)
    name, body = m.group(1), m.group(2)
    if not ENTITY_NAME_RE.match(name):
        raise AmxError("bad_entity_name", f"an entity name starts with a capital letter; found {name!r}", column=m.start(1) + 1)
    if body.strip() == STUB_BODY:
        return {"name": name, "fields": [], "stub": True, "problems": []}
    items = split_items(body, offset=m.start(2)) if body.strip() else []
    entity = {"name": name, "fields": [], "stub": False}
    problems, seen, groups = [], set(), []
    first_column = items[0][1] if items else m.end(1) + 1
    for position, (item, column) in enumerate(items):
        if position == 0 and item == "value":
            entity["value"] = True
            continue
        if position == 0 and _is_group(item, "key"):
            try:
                entity["key"] = _name_list(item, "key")
            except AmxError as exc:
                exc.column = column
                raise
            continue
        if _is_group(item, "key") or (item == "value" and position > 0):
            raise AmxError("syntax_error", f"{item} states the identity of {name}, so it must be the first item of the line", column=column)
        if _is_group(item, "unique"):
            try:
                groups.append(_name_list(item, "unique"))
            except AmxError as exc:
                exc.column = column
                raise
            continue
        if groups:
            raise AmxError("syntax_error", f"the unique(...) items of {name} must come after its last field; found field {item!r} after them", column=column)
        try:
            field = parse_field(item)
        except AmxError as exc:
            exc.column = column + (exc.column - 1 if exc.column else 0)
            raise
        if field["name"] in seen:
            err = AmxError("duplicate_field", f"field {name}.{field['name']} is written more than once")
            err.column = column
            problems.append(err)
            continue
        seen.add(field["name"])
        entity["fields"].append(field)
    if groups:
        entity["unique_groups"] = groups
    for err, column in _entity_problems(entity, first_column):
        if err.column is None:
            err.column = column
        problems.append(err)
    entity["problems"] = problems
    return entity


def normalize_entity_line(line):
    """Canonical form of an entity line that was written loosely, for example by a model.

    It repairs only slips that cannot change the meaning: extra spaces, needless parentheses, a colon
    after a field name, marks in another order, numbers such as 1.50, and an `id id` field that is
    missing or not in first place (every entity without key(...) or value has that field, and it is
    always first). Anything else raises AmxError.
    Returns (canonical line, [notes about what was repaired]).
    """
    m = re.match(r"\s*(" + IDENT + r")\s*:(.*)\Z", line, re.S)
    if not m:
        raise AmxError("syntax_error", f"an entity is written 'Name: id id, field type, field type'; found {line[:60]!r}", column=1)
    name, body = m.group(1), m.group(2).strip()
    if not ENTITY_NAME_RE.match(name):
        raise AmxError("bad_entity_name", f"an entity name starts with a capital letter; found {name!r}", column=1)
    if body == STUB_BODY:
        return f"{name}: {STUB_BODY}", []
    notes, mark_notes, fixed_items = [], [], []
    identity, rest = None, []
    for position, part in enumerate(split_fields(body) if body else []):
        if part == "value" or _is_group(part, "key"):
            if identity is not None:
                raise AmxError("syntax_error", f"{name} states its identity twice: {identity!r} and {part!r}")
            identity = part
            if position != 0:
                notes.append("identity moved to first place")
            continue
        if _is_group(part, "unique"):
            rest.append(part)
            continue
        fixed = re.sub(r"^(/?" + IDENT + r")\s*:\s*", r"\1 ", part)
        if fixed != part and "colon after a field name removed" not in notes:
            notes.append("colon after a field name removed")
        rest.append(fixed)
    # unique(...) items go to the end of the line
    groups = [p for p in rest if _is_group(p, "unique")]
    fields_text = [p for p in rest if not _is_group(p, "unique")]
    if groups and rest != fields_text + groups:
        notes.append("unique(...) items moved to the end")
    fields, seen = [], set()
    for part in fields_text:
        field = parse_field(part, notes=mark_notes)
        if field["name"] in seen:
            raise AmxError("duplicate_field", f"field {name}.{field['name']} is written more than once")
        seen.add(field["name"])
        fields.append(field)
    entity = {"name": name, "fields": fields, "stub": False}
    if identity == "value":
        entity["value"] = True
    elif identity is not None:
        entity["key"] = _name_list(identity, "key")
    else:
        written_id = [f for f in fields if f["name"] == "id"]
        if written_id and not is_identity_field(written_id[0]):
            raise AmxError("bad_id_field", f"the id field of {name} must be exactly 'id id' or 'id id readable' (type id, required, no other mark)")
        if not written_id:
            fields.insert(0, dict(ID_FIELD))
            notes.append("missing id field added")
        elif fields[0]["name"] != "id":
            fields.remove(written_id[0])
            fields.insert(0, written_id[0])
            notes.append("id field moved to first place")
    if groups:
        entity["unique_groups"] = [_name_list(g, "unique") for g in groups]
    for err, _ in _entity_problems(entity, 1):
        raise err
    for note in mark_notes:
        if note not in notes:
            notes.append(note)
    canonical = entity_to_line(entity)
    if not notes and canonical != line:
        notes.append("spacing or parentheses made canonical")
    return canonical, notes


def all_fields(entity):
    """The fields of an entity. Since the id field is written, this is simply the list of its fields."""
    return list(entity["fields"])


def has_identity(entity):
    """Records of the entity can be referenced: it has an id field or a key. A value entity has no identity."""
    return not entity.get("value")


def can_be_paren_enum(value):
    """True when the one-value enum with this value can be written (value): one word that starts with a
    lowercase letter or _ and is not a primitive or set, map, oneof. Any other value is written |value."""
    return re.fullmatch(r"[a-z_][A-Za-z0-9_]*", value) is not None and value not in PRIMITIVES and value not in COLLECTION_KEYWORDS


def one_value_enums_written_with_bar(parsed):
    return [t for t in walk_type(parsed) if t["kind"] == "enum" and len(t["options"]) == 1 and not t.get("paren")]


# --------------------------------------------------------------------------
# Checks that need several entities (texts and model folders)
# --------------------------------------------------------------------------

def field_columns(line):
    """{field name: 1-based column of the field} for an entity line; empty when the line does not split."""
    m = re.match(r"\s*(" + IDENT + r")\s*:(.*)\Z", line, re.S)
    if not m:
        return {}
    try:
        items = split_items(m.group(2), offset=m.start(2))
    except AmxError:
        return {}
    out = {}
    for text, column in items:
        f = re.match(r"/?(" + IDENT + r") ", text)
        if f:
            out.setdefault(f.group(1), column)
    return out


COLUMNS = {}   # place of an entity line (file:line) -> {field name: column}; filled by parse_text, read by field_place


def field_place(entity, field_name):
    """file:line:column of a field of an entity, or file:line when the column is not known."""
    column = COLUMNS.get(entity.get("source"), {}).get(field_name)
    return entity["source"] + (f":{column}" if column else "")


def check_entity_graph(entities, issues, stubs_are_identity=True):
    """References, value entities and their cycles. `entities` maps names to entity dicts that carry "source"."""
    for entity in entities.values():
        if entity.get("stub"):
            continue
        for field in entity["fields"]:
            for target in referenced_names(field["parsed_type"]):
                if target not in entities:
                    issues.append(Issue("unknown_reference", field_place(entity, field["name"]),
                                        f"{entity['name']}.{field['name']} refers to entity {target}, which is not defined"))
                    continue
                target_entity = entities[target]
                if entity.get("value") and has_identity(target_entity) and not (target_entity.get("stub") and not stubs_are_identity):
                    issues.append(Issue("bad_value_entity", field_place(entity, field["name"]),
                                        f"value entity {entity['name']} refers to {target} in field {field['name']}; a value entity embeds only other value entities"))
                if target_entity.get("value"):
                    if entity.get("key") is not None and field["name"] in entity["key"]:
                        issues.append(Issue("bad_key", field_place(entity, field["name"]), f"key field {entity['name']}.{field['name']} embeds value entity {target}; a key field holds a single value"))
                    if field.get("unique") or any(field["name"] in g for g in entity.get("unique_groups", [])):
                        issues.append(Issue("bad_unique", field_place(entity, field["name"]), f"{entity['name']}.{field['name']} embeds value entity {target}, so it cannot be unique"))
    # cycles among value entities
    values = {n for n, e in entities.items() if e.get("value") and not e.get("stub")}
    edges = {n: sorted({t for f in entities[n]["fields"] for t in referenced_names(f["parsed_type"]) if t in values}) for n in values}
    state, reported = {}, set()

    def visit(node, path):
        state[node] = "open"
        for nxt in edges[node]:
            if state.get(nxt) == "open":
                cycle = path[path.index(nxt):] + [nxt]
                key = frozenset(cycle)
                if key not in reported:
                    reported.add(key)
                    issues.append(Issue("value_cycle", entities[nxt]["source"], f"value entities embed each other in a cycle: {' -> '.join(cycle)}"))
            elif nxt not in state:
                visit(nxt, path + [nxt])
        state[node] = "done"

    for node in sorted(values):
        if node not in state:
            visit(node, [node])


# --------------------------------------------------------------------------
# AMX/2 text (one or more modules, possibly a context slice)
# --------------------------------------------------------------------------

class Document:
    """Parsed AMX/2 text: modules in order, each with its entities in order."""

    def __init__(self):
        self.modules = OrderedDict()   # module name -> [entity names]
        self.entities = OrderedDict()  # entity name -> entity dict (with "module")
        self.issues = []

    def text(self):
        out = []
        for module, names in self.modules.items():
            out.append("$" + module)
            out.extend(entity_to_line(self.entities[n]) for n in names)
        return "\n".join(out) + "\n"

    def full_entities(self):
        return [e for e in self.entities.values() if not e.get("stub")]


def _lines(text):
    return text.split("\n")[:-1] if text.endswith("\n") else text.split("\n")


def parse_text(text, source="text", canonical=True, allow_stubs=True, check_graph=True):
    """Parse AMX/2 text. All problems are collected in `document.issues`; nothing is skipped silently."""
    doc = Document()
    issues = doc.issues
    if text and not text.endswith("\n"):
        issues.append(Issue("non_canonical", source, "the text must end with a line break"))
    module = None
    for number, line in enumerate(_lines(text), 1):
        where = place(source, number)
        if not line.strip():
            if canonical:
                issues.append(Issue("non_canonical", where, "empty lines are not allowed"))
            continue
        if line.startswith("$"):
            name = line[1:]
            if not MODULE_NAME_RE.match(name):
                issues.append(Issue("syntax_error", place(source, number, 2), f"invalid module name {name!r}; a module name is a lowercase word such as $sales"))
                module = None
            elif name in doc.modules:
                issues.append(Issue("duplicate_module", where, f"module ${name} starts more than once"))
                module = name
            else:
                doc.modules[name] = []
                module = name
            continue
        try:
            entity = parse_entity_line(line)
        except AmxError as exc:
            issues.append(issue_from(exc, source, number))
            continue
        line_issues = [issue_from(p, source, number) for p in entity.pop("problems")]
        issues.extend(line_issues)
        if canonical and entity_to_line(entity) != line and not line_issues:
            issues.append(Issue("non_canonical", where, f"line is not in canonical form; expected: {entity_to_line(entity)}"))
        if entity["stub"] and not allow_stubs:
            issues.append(Issue("stub_not_allowed", where, f"{entity['name']}: ... (fields omitted) is allowed only in a context slice"))
        if module is None:
            issues.append(Issue("entity_outside_module", where, f"entity {entity['name']} comes before any $module line"))
            continue
        if entity["name"] in doc.entities:
            issues.append(Issue("duplicate_entity", where, f"entity {entity['name']} is defined more than once"))
            continue
        entity["module"] = module
        entity["source"] = where
        COLUMNS[where] = field_columns(line)
        doc.entities[entity["name"]] = entity
        doc.modules[module].append(entity["name"])
    if check_graph:
        check_entity_graph(doc.entities, issues)
    return doc


# --------------------------------------------------------------------------
# Model folder: index, modules, meaning layers, provenance, rules, catalogs
# --------------------------------------------------------------------------

def format_uid(number):
    """Permanent identifier number N as text: E0001, E0002, ... E9999, E10000, ..."""
    return f"E{number:04d}"


def uid_number(uid):
    """The number of an identifier, or None when the text is not a well-formed identifier."""
    m = UID_RE.match(uid or "")
    if not m or format_uid(int(m.group(1))) != uid or int(m.group(1)) < 1:
        return None
    return int(m.group(1))


class Model:
    """A model folder loaded in memory. `issues` holds every finding of the load."""

    def __init__(self, folder):
        self.folder = Path(folder)
        self.header = OrderedDict()        # catalog, version, status (empty when the index has no header)
        self.index_has_header = False
        self.index = []                    # [(entity name, module)] in index order
        self.modules = OrderedDict()       # module -> [entity names] as written in the module file
        self.entities = OrderedDict()      # entity name -> entity dict
        self.provenance_header = OrderedDict()
        self.provenance = OrderedDict()    # uid -> {"uid","name","retired_name"}; name is None for a retired identifier
        self.has_provenance = False
        self.meaning = OrderedDict()       # entity name -> {"review","meaning"}
        self.meaning_file = None           # amx2prose.EntityMeaningFile
        self.field_meaning_files = OrderedDict()   # file stem -> amx2prose.FieldMeaningFile
        self.prose_rule_files = OrderedDict()      # module -> amx2prose.RuleFile
        self.decisions = None              # amx2prose.DecisionFile or None
        self.checks = None                 # amx2prose.CheckFile or None
        self.basis = None                  # amx2prose.BasisFile or None
        self.catalogs = OrderedDict()      # catalog name -> {"data": amx2data.CatalogFile, "text": amx2data.CatalogFile or None}
        self.catalog_index = None          # amx2data.CatalogIndex, after validation
        self.rules = None                  # parsed predicate rules or None when there is no rules file
        self.issues = []

    def errors(self):
        return [i for i in self.issues if i.severity == "error"]

    def text(self, modules=None):
        """The structure of the whole model (or of some modules) as one AMX/2 text."""
        out = []
        for module, names in self.modules.items():
            if modules is not None and module not in modules:
                continue
            out.append("$" + module)
            out.extend(entity_to_line(self.entities[n]) for n in names if n in self.entities)
        return "\n".join(out) + "\n"

    def field_count(self):
        return sum(len(e["fields"]) for e in self.entities.values())

    def field_meanings(self):
        """{"Entity.field" or "*.field": row} over all field meaning files."""
        out = OrderedDict()
        for f in self.field_meaning_files.values():
            for row in f.rows:
                out.setdefault(row.key, row)
        return out

    def prose_rules(self):
        return [row for f in self.prose_rule_files.values() for row in f.rows]

    def units(self):
        """The identifiers of the Unit table of the catalogs, or None when there is no Unit table."""
        if self.catalog_index is None:
            return None
        return self.catalog_index.ids_of("Unit")


def read_text_file(path, issues, what):
    """The text of a file, or None. Missing files, bad encoding and CR LF line breaks are reported."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except FileNotFoundError:
        issues.append(Issue("missing_file", str(path), f"{what} file is missing"))
        return None
    except UnicodeDecodeError:
        issues.append(Issue("bad_encoding", str(path), f"{what} file is not valid UTF-8"))
        return None
    if "\r" in text:
        issues.append(Issue("non_canonical", str(path), "line breaks must be LF, not CR LF"))
        text = text.replace("\r\n", "\n").replace("\r", "\n")
    if not text.endswith("\n"):
        issues.append(Issue("non_canonical", str(path), "the file must end with a line break"))
        text += "\n"
    return text


def _read_lines(path, issues, what):
    text = read_text_file(path, issues, what)
    if text is None:
        return None
    return text.split("\n")[:-1]


def _parse_header_lines(lines, start, wanted_keys, issues, path):
    header, n = OrderedDict(), start
    while n < len(lines) and lines[n].startswith("%"):
        m = re.fullmatch(r"%([a-z][a-z0-9_]*)=(\S+)", lines[n])
        if not m:
            issues.append(Issue("syntax_error", f"{path}:{n + 1}:1", f"a header line is written %key=value; found {lines[n]!r}"))
        elif m.group(1) in header:
            issues.append(Issue("duplicate_header", f"{path}:{n + 1}", f"header %{m.group(1)} is written more than once"))
        else:
            header[m.group(1)] = m.group(2)
        n += 1
    if tuple(header) != tuple(wanted_keys):
        issues.append(Issue("bad_header", str(path), f"expected the header lines {', '.join('%' + k for k in wanted_keys)} in this order; found {', '.join('%' + k for k in header) or 'none'}"))
    return header, n


def parse_index(text, source="index.txt"):
    """Read an index. Returns (header or None, [(name, module, line number)], issues)."""
    issues = []
    lines = _lines(text) if text else []
    header, n = None, 0
    if lines and lines[0] == INDEX_MAGIC:
        header, n = _parse_header_lines(lines, 1, INDEX_KEYS, issues, source)
    elif lines and (lines[0].startswith("AMX") or lines[0].startswith("%")):
        issues.append(Issue("bad_header", f"{source}:1", f"the first line of an index with a header must be {INDEX_MAGIC!r}"))
    rows = []
    for number in range(n, len(lines)):
        m = re.fullmatch(r"(" + IDENT + r") (" + IDENT + r")", lines[number])
        if not m:
            issues.append(Issue("syntax_error", f"{source}:{number + 1}:1", f"an index line is written 'EntityName module', with one space; found {lines[number]!r}"))
            continue
        rows.append((m.group(1), m.group(2), number + 1))
    return header, rows, issues


def index_text(header, rows):
    """Canonical text of an index. `header` is None for an index without header lines."""
    lines = []
    if header is not None:
        lines = [INDEX_MAGIC] + [f"%{k}={header.get(k, '')}" for k in INDEX_KEYS]
    lines.extend(f"{name} {module}" for name, module in rows)
    return "\n".join(lines) + "\n"


def load_model(folder, check_rules=True, check_meaning=True):
    """Load and validate a model folder. Returns a Model; read `model.issues`.

    The full validation is the default. `check_meaning=False` reads the structure alone (index, module
    files and provenance) and leaves out every other layer; `check_rules=False` leaves out the predicate
    rules file. Only tools that read the structure alone (the exporters, the converter's own round trip)
    use them."""
    model = Model(folder)
    issues = model.issues
    folder = model.folder

    # 1. index
    index_path = folder / "index.txt"
    index_source = read_text_file(index_path, issues, "index")
    index_modules = OrderedDict()
    if index_source is not None:
        header, rows, found = parse_index(index_source, str(index_path))
        issues.extend(found)
        model.index_has_header = header is not None
        model.header = header or OrderedDict()
        seen = set()
        for name, module, number in rows:
            if name in seen:
                issues.append(Issue("duplicate_index_entry", f"{index_path}:{number}", f"entity {name} is listed more than once in the index"))
                continue
            seen.add(name)
            model.index.append((name, module))
            index_modules.setdefault(module, []).append(name)
        last_seen, closed = None, set()
        for name, module in model.index:
            if module != last_seen:
                if module in closed:
                    issues.append(Issue("index_module_split", str(index_path), f"module {module} appears in more than one block in the index (at entity {name})"))
                if last_seen is not None:
                    closed.add(last_seen)
                last_seen = module

    # 2. module files
    modules_dir = folder / "modules"
    for module, wanted in index_modules.items():
        path = modules_dir / f"{module}.amx2"
        try:
            text = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            issues.append(Issue("missing_file", str(path), f"the index lists module {module} but its file is missing"))
            for name in wanted:
                issues.append(Issue("index_missing_entity", str(index_path), f"the index lists {name} in module {module}, but the module file is missing"))
            continue
        doc = parse_text(text, source=str(path), canonical=True, allow_stubs=False, check_graph=False)
        issues.extend(doc.issues)   # references and value entities need the whole model: they are checked below
        if list(doc.modules) != [module]:
            issues.append(Issue("bad_module_file", str(path), f"the file must hold exactly one module named ${module}; found {', '.join('$' + m for m in doc.modules) or 'none'}"))
        found = [n for names in doc.modules.values() for n in names]
        model.modules[module] = []
        for name in found:
            entity = doc.entities[name]
            if name in model.entities:
                issues.append(Issue("duplicate_entity", entity["source"], f"entity {name} is defined more than once (also in module {model.entities[name]['module']})"))
                continue
            entity["module"] = module
            model.entities[name] = entity
            model.modules[module].append(name)
        for name in wanted:
            if name not in found:
                issues.append(Issue("index_missing_entity", str(index_path), f"the index lists {name} in module {module}, but {path.name} does not define it"))
        for name in found:
            if name not in wanted:
                issues.append(Issue("entity_not_in_index", doc.entities[name]["source"], f"entity {name} is defined in {path.name} but the index does not list it in module {module}"))
        if sorted(found) == sorted(wanted) and found != wanted:
            issues.append(Issue("index_order_mismatch", str(path), f"the entities of module {module} are not in the same order in the index and in the module file"))
    if modules_dir.is_dir():
        for path in sorted(modules_dir.iterdir()):
            if path.suffix == ".amx2" and path.stem not in index_modules:
                issues.append(Issue("module_not_in_index", str(path), f"module file {path.name} is not listed in the index"))

    # 3. references and value entities across modules
    check_entity_graph(model.entities, issues)

    # 4. provenance and identity: required when the index has its header (a registered model)
    if model.index_has_header or (folder / "provenance.txt").exists():
        if not model.index_has_header and index_source is not None:
            issues.append(Issue("bad_header", f"{index_path}:1", f"the model has provenance.txt, so index.txt must start with {INDEX_MAGIC!r} and the lines "
                                f"{', '.join('%' + k + '=' for k in INDEX_KEYS)}"))
        _load_provenance(model)
    if check_meaning:
        import amx2prose
        import amx2data
        # 5. meaning layers (the entity meanings are required)
        amx2prose.load_meaning_layers(model)
        # 6. named checks (optional file), then the catalog data (optional folder), whose columns use them
        amx2prose.load_checks(model)
        amx2data.load_catalogs(model)
        # 7. prose rules, decisions, basis (optional files); a scope can name a catalog record type
        amx2prose.load_prose_files(model)
        # 8. units, named checks and derived fields need the layers above
        check_field_marks(model)
    # 9. predicate rules (optional file)
    rules_path = folder / "rules.proposal.txt"
    if check_rules and rules_path.exists():
        model.rules = load_rules(rules_path, model)
    return model


def check_field_marks(model):
    """Units against the Unit table, named checks against checks.tsv and their types, derived fields against their meanings."""
    issues = model.issues
    units = model.units()
    defined = None if model.checks is None else {row.name for row in model.checks.rows}
    used = set()
    meanings = model.field_meanings()
    for entity in model.entities.values():
        for field in entity["fields"]:
            where = field_place(entity, field["name"])
            label = f"{entity['name']}.{field['name']}"
            if field.get("unit") is not None:
                if units is None:
                    issues.append(Issue("unknown_unit", where, f"{label} is 'in {field['unit']}', but the model has no Unit table in catalogs/ that defines units"))
                elif field["unit"] not in units:
                    issues.append(Issue("unknown_unit", where, f"{label} is 'in {field['unit']}', which is not an identifier of the Unit table"))
            names = list(field.get("checks", [])) + (["unique"] if field.get("unique") else [])
            issues.extend(check_named_checks(names, field, label, where, defined, readable_checked=True))
            used.update(names)
            for enum in one_value_enums_written_with_bar(field["parsed_type"]):
                value = enum["options"][0]
                if can_be_paren_enum(value):
                    issues.append(Issue("one_value_enum_bar", where, f"{label} writes the one-value enum |{value}; the extended notation writes ({value}), "
                                        "which its legend explains", severity="warning"))
            if field.get("derived") and f"{entity['name']}.{field['name']}" not in meanings:
                issues.append(Issue("derived_without_meaning", where, f"derived field {label} needs a line '{label}<TAB>sentence<TAB>unreviewed' "
                                    f"in meaning/{entity['module']}.tsv that says where its value comes from"))
    if model.catalog_index is not None:
        used.update(model.catalog_index.used_checks)
    if model.checks is not None:
        for row in model.checks.rows:
            if row.name not in used:
                issues.append(Issue("unused_check", place(model.checks.source, row.line), f"named check {row.name} is defined but no field uses it", severity="warning"))


def check_named_checks(names, field, label, where, defined, readable_checked=False):
    """Issues for the named checks of one field (or catalog column). `defined` is the set of names of
    checks.tsv, or None when the model has no checks.tsv."""
    out = []
    parsed = field["parsed_type"]
    for name in names:
        if name == "readable" and not readable_checked:
            if field["name"] != "id" or parsed != prim("id"):
                out.append(Issue("bad_readable", where, f"readable marks only the id field; {label} cannot have it"))
        if name not in RESERVED_CHECKS and (defined is None or name not in defined):
            out.append(Issue("unknown_check", where, f"{label} uses named check {name}, which checks.tsv does not define"
                             + ("" if defined is not None else " (the model has no checks.tsv)")))
        elif name in RESERVED_CHECKS and defined is not None and name not in defined and name != "unique":
            out.append(Issue("unknown_check", where, f"{label} uses named check {name}; when the model has checks.tsv, it must define {name} too"))
        applies = KNOWN_CHECKS.get(name)
        inner = element_type(parsed)
        if applies == "textual" and not (inner["kind"] == "primitive" and inner["name"] == "text"):
            out.append(Issue("bad_check_type", where, f"named check {name} applies to text, or a list or set of text; {label} has type {type_to_amx2(parsed)}"))
        elif applies == "numeric" and not is_numeric(parsed, ("decimal",)):
            out.append(Issue("bad_check_type", where, f"named check {name} applies to decimal, or a list or set of decimal; {label} has type {type_to_amx2(parsed)}"))
        elif applies == "textual_or_collection" and not (parsed["kind"] in ("list", "set", "map") or (inner["kind"] == "primitive" and inner["name"] in ("text", "id", "hash", "uri", "json"))):
            out.append(Issue("bad_check_type", where, f"named check {name} applies to text-like types (text, id, hash, uri, json) and to lists, sets and maps; {label} has type {type_to_amx2(parsed)}"))
    return out


def _load_provenance(model):
    """Provenance and identity. One line per identifier ever assigned: `uid EntityName`, or for a
    retired identifier `uid - retired:LastName`. Identifiers are numbered in the order of assignment."""
    issues = model.issues
    path = model.folder / "provenance.txt"
    lines = _read_lines(path, issues, "provenance")
    if lines is None:
        return
    model.has_provenance = True
    if not lines or lines[0] != PROVENANCE_MAGIC:
        issues.append(Issue("bad_header", f"{path}:1", f"the first line must be {PROVENANCE_MAGIC!r}"))
    model.provenance_header, n = _parse_header_lines(lines, 1, PROVENANCE_KEYS, issues, path)
    last = uid_number(model.provenance_header.get("last_uid", ""))
    if "last_uid" in model.provenance_header and last is None:
        issues.append(Issue("bad_header", str(path), f"%last_uid must be an identifier such as E0290; found {model.provenance_header['last_uid']!r}"))
    names, retired, previous = {}, set(), 0
    for number in range(n, len(lines)):
        where = f"{path}:{number + 1}"
        m = PROVENANCE_ROW_RE.match(lines[number])
        if not m or uid_number(m.group(1)) is None or (m.group(2) == "-") != bool(m.group(3)):
            issues.append(Issue("syntax_error", where + ":1", "a provenance line is written 'E0001 EntityName', or 'E0001 - retired:LastName' "
                                f"for a retired identifier; found {lines[number]!r}"))
            continue
        uid, name, retired_name = m.groups()
        value = uid_number(uid)
        if uid in model.provenance:
            first = model.provenance[uid]
            if (first["name"] is None) != (name == "-"):
                issues.append(Issue("retired_uid_reused", where, f"identifier {uid} is retired (it belonged to {first['retired_name'] or retired_name}) "
                                    f"and is used again for {name if name != '-' else first['name']}; a retired identifier is never assigned again"))
            else:
                issues.append(Issue("duplicate_uid", where, f"identifier {uid} is used more than once"))
            continue
        if value < previous:
            issues.append(Issue("non_canonical", where, f"provenance lines must be in ascending order of identifier; {uid} comes after a higher one"))
        previous = max(previous, value)
        if last is not None and value > last:
            issues.append(Issue("uid_beyond_counter", where, f"identifier {uid} is higher than %last_uid={model.provenance_header['last_uid']}; "
                                "identifiers are assigned by tools/register_new_entities.py"))
        if name == "-":
            retired.add(uid)
        else:
            if name in names:
                issues.append(Issue("duplicate_provenance_entry", where, f"entity {name} has more than one identifier ({names[name]} and {uid})"))
                continue
            names[name] = uid
            if name not in model.entities:
                issues.append(Issue("provenance_unknown_entity", where, f"provenance lists {name} ({uid}), which the model does not define; "
                                    "when the entity was deleted, mark its identifier as retired with tools/retire_entity.py"))
        model.provenance[uid] = {"uid": uid, "name": None if name == "-" else name, "retired_name": retired_name}
    if last is not None:
        present = {uid_number(uid) for uid in model.provenance}
        missing = [format_uid(k) for k in range(1, last + 1) if k not in present]
        if missing:
            issues.append(Issue("uid_missing", str(path), f"{len(missing)} identifiers up to %last_uid have no line, for example {', '.join(missing[:5])}; "
                                "the line of a retired identifier must stay in the file"))
    for name in model.entities:
        if name not in names:
            issues.append(Issue("provenance_missing_entity", str(path), f"entity {name} has no provenance line, so it has no permanent identifier; "
                                "run tools/register_new_entities.py"))


PROVENANCE_ROW_RE = re.compile(r"(E[0-9]+) (" + IDENT + r"|-)(?: retired:(" + IDENT + r"))?\Z")


def check_identifier_history(previous_text, model, source="the earlier provenance file"):
    """Compare the provenance of `model` with an earlier version of the same file (for example the last
    committed one). Returns a list of Issue. This is the check that one file alone cannot make: an identifier
    that existed before must still exist, and one that was retired must still be retired."""
    issues = []
    where = str(model.folder / "provenance.txt")
    earlier, earlier_last = {}, None
    for line in previous_text.split("\n"):
        if line.startswith("%last_uid="):
            earlier_last = uid_number(line.split("=", 1)[1])
        m = PROVENANCE_ROW_RE.match(line)
        if m and uid_number(m.group(1)) is not None:
            earlier.setdefault(m.group(1), (m.group(2), m.group(3)))
    if not earlier or earlier_last is None:
        return [Issue("bad_header", source, "the earlier file is not an AMX/2 provenance file with %last_uid and identifier lines")]
    last = uid_number(model.provenance_header.get("last_uid", ""))
    if last is None or last < earlier_last:
        issues.append(Issue("uid_counter_lowered", where, f"%last_uid was {format_uid(earlier_last)} in {source} and is now "
                            f"{model.provenance_header.get('last_uid', 'missing')}; the counter never goes down"))
    for uid, (name, retired_name) in earlier.items():
        now = model.provenance.get(uid)
        if now is None:
            issues.append(Issue("uid_removed", where, f"identifier {uid} ({retired_name or name}) is in {source} but not in the current file; "
                                "an identifier line is never deleted"))
        elif name == "-" and now["name"] is not None:
            issues.append(Issue("retired_uid_reused", where, f"identifier {uid} was retired in {source} (it belonged to {retired_name}) and now "
                                f"belongs to {now['name']}; a retired identifier is never assigned again"))
    return issues


def write_model_files(folder, header, modules, entities, provenance_header, provenance_rows):
    """Write index, module files and provenance. The meaning layer and the rules are separate files and are not touched."""
    folder = Path(folder)
    (folder / "modules").mkdir(parents=True, exist_ok=True)
    index = [INDEX_MAGIC] + [f"%{k}={header[k]}" for k in INDEX_KEYS]
    for module, names in modules.items():
        index.extend(f"{name} {module}" for name in names)
        lines = ["$" + module] + [entity_to_line(entities[name]) for name in names]
        (folder / "modules" / f"{module}.amx2").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (folder / "index.txt").write_text("\n".join(index) + "\n", encoding="utf-8")
    prov = [PROVENANCE_MAGIC] + [f"%{k}={provenance_header[k]}" for k in PROVENANCE_KEYS]
    prov.extend(provenance_line(row) for row in provenance_rows)
    (folder / "provenance.txt").write_text("\n".join(prov) + "\n", encoding="utf-8")


def provenance_line(row):
    line = f"{row['uid']} {row['name'] or '-'}"
    if row["name"] is None:
        line += f" retired:{row['retired_name']}"
    return line


def provenance_text(header, rows):
    return "\n".join([PROVENANCE_MAGIC] + [f"%{k}={header.get(k, '')}" for k in PROVENANCE_KEYS] + [provenance_line(r) for r in rows]) + "\n"


def rebuild_index_text(model):
    """Index text that matches the module files, keeping the module order of the current index and its header (or its lack of one)."""
    rows = [(name, module) for module, names in model.modules.items() for name in names]
    return index_text(model.header if model.index_has_header else None, rows)


def module_file_text(model, module):
    """Canonical text of one module file."""
    return "$" + module + "\n" + "".join(entity_to_line(model.entities[n]) + "\n" for n in model.modules[module])


# --------------------------------------------------------------------------
# Context extractor
# --------------------------------------------------------------------------

def reference_graph(entities):
    """forward[name] = entities that `name` references; backward[name] = entities that reference `name`."""
    forward = {name: [] for name in entities}
    backward = {name: [] for name in entities}
    for name, entity in entities.items():
        for field in entity["fields"]:
            for target in referenced_names(field["parsed_type"]):
                if target in entities:
                    if target not in forward[name]:
                        forward[name].append(target)
                    if name not in backward[target]:
                        backward[target].append(name)
    return forward, backward


def extract_slice(model, names=(), modules=(), depth=1, referrers=0):
    """The smallest self-contained slice.

    Full lines: the requested entities, what they reference up to `depth` steps, and the entities
    that reference the requested ones up to `referrers` steps. A value entity that a full line embeds
    is always in full, at any depth, because it is part of that line's structure (a stub would hide
    that it is embedded and not referenced). Every other entity that a full line refers to appears as
    a stub line `Name: ...`. `depth=None` follows references to the end.
    Returns (text, full names, stub names).
    """
    unknown = [n for n in names if n not in model.entities] + [m for m in modules if m not in model.modules]
    if unknown:
        raise AmxError("unknown_name", "not in the model: " + ", ".join(unknown))
    forward, backward = reference_graph(model.entities)
    seeds = list(dict.fromkeys(list(names) + [n for m in modules for n in model.modules[m]]))
    full = set(seeds)
    frontier, step = set(seeds), 0
    while frontier and (depth is None or step < depth):
        frontier = {t for n in frontier for t in forward[n]} - full
        full |= frontier
        step += 1
    frontier = set(seeds)
    for _ in range(referrers):
        frontier = {s for n in frontier for s in backward[n]} - full
        full |= frontier
    # embedded value entities are always in full
    grow = True
    while grow:
        embedded = {t for n in full for t in forward[n] if model.entities[t].get("value")} - full
        full |= embedded
        grow = bool(embedded)
    stubs = {t for n in full for t in forward[n]} - full
    out = []
    for module, module_names in model.modules.items():
        lines = []
        for name in module_names:
            if name in full:
                lines.append(entity_to_line(model.entities[name]))
            elif name in stubs:
                lines.append(f"{name}: {STUB_BODY}")
        if lines:
            out.append("$" + module)
            out.extend(lines)
    ordered = [n for n in model.entities if n in full]
    return "\n".join(out) + "\n", ordered, [n for n in model.entities if n in stubs]


# Each line of the extended legend (spec/legend-amx2-extended.txt) with the feature of a slice that
# needs it. The first eight lines are the base legend (spec/legend-amx2.txt).
STRUCTURE_LEGEND_FEATURES = (
    "always",            # AMX/2. One entity per line: Name: id id, ...
    "primitive",         # Lowercase types are primitives ...
    "reference",         # A Capitalized type is a reference ...
    "bar_enum",          # Words joined by | are enum values ...
    "collection",        # T[] or (a|b)[] is a list ...
    "optional",          # A trailing ? marks an optional field ...
    "unique_or_default",  # unique: no duplicates; = v: default.
    "always",            # $x starts module x.
    "key_or_value",      # In place of id id: key(a,b) ... value ...
    "unique_group",      # unique(a,b): ...
    "unit_bound_check",  # After a type: in u ... bound ... named check
    "derived",           # /field is derived ...
    "paren_enum_or_readable",  # (a) is an enum with one value. On id, readable ...
)
SLICE_NOTE_FEATURE = "stub"
# Each line of the data legend (spec/legend-amx2-data.txt) with the feature that needs it.
DATA_LEGEND_FEATURES = (
    "always",            # AMX/2 data. @Name: a, b starts a table ...
    "always",            # If Name is an entity ... catalog record type.
    "constant_template_or_local",  # In a header, a = v ...; {b} ...; local name
    "omitted_field",     # A field that is not in the header takes its default ...
    "always",            # Values: - is no value ...
    "text_table",        # A file <catalog>.text.amx2 ...
)


def structure_features(entities):
    """The legend features that a set of entity dicts uses."""
    features = {"always"}
    for entity in entities:
        if entity.get("stub"):
            features.add(SLICE_NOTE_FEATURE)
            continue
        if entity.get("key") is not None or entity.get("value"):
            features.add("key_or_value")
        if entity.get("unique_groups"):
            features.add("unique_group")
        for field in entity["fields"]:
            if not field["required"]:
                features.add("optional")
            if field.get("unique") or "default" in field:
                features.add("unique_or_default")
            if field.get("unit") is not None or field.get("bounds") or field.get("checks"):
                features.add("unit_bound_check")
            if "readable" in field.get("checks", []):
                features.add("paren_enum_or_readable")
            if field.get("derived"):
                features.add("derived")
            for t in walk_type(field["parsed_type"]):
                if t["kind"] == "primitive":
                    features.add("primitive")
                elif t["kind"] == "reference":
                    features.add("reference")
                elif t["kind"] == "enum":
                    features.add("paren_enum_or_readable" if t.get("paren") else "bar_enum")
                else:
                    features.add("collection")
    return features


def slice_legend(structure_legend, slice_note, data_legend, entities, data_features=None):
    """The legend lines that a slice needs: the lines of the extended structure legend whose feature the
    entities use, the slice note when there is a stub line, and the lines of the data legend when the slice
    has catalog tables (`data_features` is then the set of data features they use)."""
    features = structure_features(entities)
    out = select_legend_lines(structure_legend, STRUCTURE_LEGEND_FEATURES, features)
    if SLICE_NOTE_FEATURE in features:
        out += slice_note
    if data_features:
        out += select_legend_lines(data_legend, DATA_LEGEND_FEATURES, data_features)
    return out


def _scope_entities(names):
    return {n.split(".")[0] for n in names}


def slice_extras(model, full, meaning=False, rules=False, decisions=False, catalogs=False):
    """Text blocks that go after the structure of a slice, for the entities in `full`.
    Returns (text, data legend features or None)."""
    full = list(full)
    chosen = set(full)
    out = []
    if meaning:
        lines = [f"{name}: {model.meaning[name]['meaning']}" for name in full if name in model.meaning]
        field_lines, shared = [], OrderedDict()
        meanings = model.field_meanings()
        for name in full:
            for f in model.entities[name]["fields"]:
                row = meanings.get(f"{name}.{f['name']}")
                if row is not None:
                    field_lines.append(f"{name}.{f['name']}: {row.text}")
                elif f"*.{f['name']}" in meanings:
                    shared[f"*.{f['name']}"] = meanings[f"*.{f['name']}"].text
        field_lines += [f"{key}: {text}" for key, text in shared.items()]
        out.append("Meaning (proposals):\n" + "".join(l + "\n" for l in lines))
        if field_lines:
            out.append("Field meanings (*.field: every entity that has the field):\n" + "".join(l + "\n" for l in field_lines))
    if rules:
        lines = [f"{r.id} [{', '.join(r.scope)}]: {r.title}. {r.text}" for r in model.prose_rules() if _scope_entities(r.scope) & chosen]
        if model.rules:
            lines += [f"{r['id']}: {r['predicate']}({', '.join(r['args'])})" for r in model.rules["rules"]
                      if {a.split(".")[0] for a in r["args"]} & chosen]
        if lines:
            out.append("Rules:\n" + "".join(l + "\n" for l in lines))
    if decisions and model.decisions is not None:
        lines = [f"{d.id} ({d.status}) [{', '.join(d.scope)}]: {d.text}" for d in model.decisions.rows if _scope_entities(d.scope) & chosen]
        if lines:
            out.append("Decisions:\n" + "".join(l + "\n" for l in lines))
    data_features = None
    if catalogs and model.catalogs:
        import amx2data
        blocks, data_features = amx2data.tables_of(model, chosen)
        if blocks:
            out.append("Catalog tables:\n" + "".join(f"File catalogs/{label}:\n{text}" for label, text in blocks))
        else:
            data_features = None
    return "\n".join(out), data_features


def select_legend_lines(legend_text, line_features, features):
    """The lines of a legend whose feature is in `features`, in legend order."""
    lines = legend_text.split("\n")[:-1]
    if len(lines) != len(line_features):
        raise AmxError("internal", f"the legend has {len(lines)} lines but the tools know {len(line_features)}")
    return "".join(line + "\n" for line, feature in zip(lines, line_features) if feature in features)


# --------------------------------------------------------------------------
# Rules (proposals): AMX-RULES/1 reader, AMX/2 rules reader, type check
# --------------------------------------------------------------------------

def _split_args(text):
    parts = [p.strip() for p in text.split(",")]
    if any(not p for p in parts):
        raise AmxError("rule_syntax", f"empty argument in ({text})")
    return parts


def rules_to_amx2_text(meta, rules):
    lines = [RULES_MAGIC] + [f"%{k}={v}" for k, v in meta.items()]
    lines += [f"{r['id']}: {r['predicate']}({', '.join(r['args'])})" for r in rules]
    return "\n".join(lines) + "\n"


def parse_rules_amx2(text, source="rules"):
    """Read an AMX/2 rules file. Returns (meta, rules, issues)."""
    issues, meta, rules, seen = [], OrderedDict(), [], set()
    lines = _lines(text)
    if not lines or lines[0] != RULES_MAGIC:
        issues.append(Issue("bad_header", f"{source}:1", f"the first line must be {RULES_MAGIC!r}"))
    for number, line in enumerate(lines[1:], 2):
        where = f"{source}:{number}"
        if line.startswith("%"):
            m = re.fullmatch(r"%([a-z][a-z0-9_]*)=(\S+)", line)
            if not m or m.group(1) in meta or rules:
                issues.append(Issue("rule_syntax", where + ":1", f"invalid, repeated or misplaced header line {line!r}"))
            else:
                meta[m.group(1)] = m.group(2)
            continue
        m = re.fullmatch(r"([A-Za-z][A-Za-z0-9_]*): ([a-z_]+)\((.*)\)", line)
        if not m:
            issues.append(Issue("rule_syntax", where + ":1", f"a rule is written 'RuleId: predicate(arg, arg)'; found {line!r}"))
            continue
        rule_id, predicate, args = m.groups()
        if rule_id in seen:
            issues.append(Issue("duplicate_rule", where, f"rule {rule_id} is written more than once"))
            continue
        seen.add(rule_id)
        try:
            rules.append({"id": rule_id, "predicate": predicate, "args": _split_args(args), "where": where})
        except AmxError as exc:
            issues.append(Issue(exc.code, where, exc.message))
    return meta, rules, issues


def resolve_path(path, entities):
    """Type of a dotted path such as Quote.current_revision.total. Every step but the last must be a reference."""
    parts = path.split(".")
    if len(parts) < 2 or parts[0] not in entities:
        raise AmxError("rule_unknown_entity", f"path {path!r} must start with an entity of the model and name at least one field")
    entity, result = parts[0], None
    for position, field_name in enumerate(parts[1:]):
        fields = {f["name"]: f for f in all_fields(entities[entity])}
        if field_name not in fields:
            raise AmxError("rule_unknown_field", f"{entity} has no field {field_name} (path {path!r})")
        result = fields[field_name]["parsed_type"]
        if position < len(parts) - 2:
            if result["kind"] != "reference":
                raise AmxError("rule_bad_path", f"{entity}.{field_name} is not a reference, so path {path!r} cannot continue after it")
            if result["target"] not in entities:
                raise AmxError("rule_unknown_entity", f"{entity}.{field_name} refers to {result['target']}, which the model does not define (path {path!r})")
            entity = result["target"]
    return result


def check_rule(rule, entities):
    """Type-check one rule against the model. Raises AmxError when it does not fit."""
    predicate, args, rule_id = rule["predicate"], rule["args"], rule["id"]
    if predicate not in RULE_PREDICATES:
        raise AmxError("rule_unknown_predicate", f"{rule_id}: unknown predicate {predicate!r}; known: {', '.join(RULE_PREDICATES)}")
    if predicate == "unique":
        if len(args) < 2 or args[0] not in entities:
            raise AmxError("rule_unknown_entity", f"{rule_id}: unique needs an entity of the model and at least one field")
        names = {f["name"] for f in all_fields(entities[args[0]])}
        if len(set(args[1:])) != len(args) - 1:
            raise AmxError("rule_bad_arguments", f"{rule_id}: a field is listed more than once")
        missing = [a for a in args[1:] if a not in names]
        if missing:
            raise AmxError("rule_unknown_field", f"{rule_id}: {args[0]} has no field {', '.join(missing)}")
    elif predicate in ("positive", "nonnegative"):
        if len(args) != 1:
            raise AmxError("rule_bad_arguments", f"{rule_id}: {predicate} needs exactly one path")
        resolved = resolve_path(args[0], entities)
        if resolved["kind"] != "primitive" or resolved["name"] not in ("int", "decimal", "quantity"):
            raise AmxError("rule_type_mismatch", f"{rule_id}: {args[0]} has type {type_to_amx2(resolved)}; {predicate} needs int, decimal or quantity")
    else:  # same, not_before
        if len(args) != 2 or args[0].split(".")[0] != args[1].split(".")[0]:
            raise AmxError("rule_bad_arguments", f"{rule_id}: {predicate} needs two paths that start at the same entity")
        left, right = (resolve_path(a, entities) for a in args)
        if plain_type(left) != plain_type(right):
            raise AmxError("rule_type_mismatch", f"{rule_id}: the two paths have different types: {type_to_amx2(left)} and {type_to_amx2(right)}")
        if predicate == "not_before" and (left["kind"] != "primitive" or left["name"] not in ("instant", "local_date")):
            raise AmxError("rule_type_mismatch", f"{rule_id}: not_before needs instant or local_date; found {type_to_amx2(left)}")


def check_rules(meta, rules, model, source="rules"):
    """Type-check all rules. Returns a list of Issue; empty means every rule fits the model."""
    issues = []
    wanted = {"status": "proposal", "for": f"{model.header.get('catalog')}@{model.header.get('version')}"}
    required = {k: v for k, v in meta.items() if k != "carried_from"}   # %carried_from is optional: the version the rules were first written for
    if required != wanted or list(meta)[:2] != ["status", "for"]:
        issues.append(Issue("rule_bad_header", source, f"rules header must be %status=proposal and %for={wanted['for']}, then optionally %carried_from=...; found {dict(meta)}"))
    for rule in rules:
        try:
            check_rule(rule, model.entities)
        except AmxError as exc:
            issues.append(Issue(exc.code, rule.get("where", source), exc.message))
    return issues


def load_rules(path, model):
    text = Path(path).read_text(encoding="utf-8")
    meta, rules, issues = parse_rules_amx2(text, source=str(path))
    issues += check_rules(meta, rules, model, source=str(path))
    model.issues.extend(issues)
    return {"meta": meta, "rules": rules}


# --------------------------------------------------------------------------
# Known model errors
# --------------------------------------------------------------------------

def read_known_errors(path):
    """A known-errors file: a header line `code<TAB>place<TAB>reason`, then one line per known error.
    `place` is the path of the file relative to the model folder and the line number, as in
    `catalogs/unit_catalog.amx2:20`. Returns [(code, place, reason, line number)]."""
    out = []
    lines = _lines(Path(path).read_text(encoding="utf-8"))
    if not lines or lines[0] != "code\tplace\treason":
        raise AmxError("bad_header", f"{path}: the first line must be 'code<TAB>place<TAB>reason'")
    for number, line in enumerate(lines[1:], 2):
        parts = line.split("\t")
        if len(parts) != 3 or parts[0] not in ERROR_CODES or not re.fullmatch(r"[^:\t]+:[1-9][0-9]*", parts[1]) or not parts[2].strip():
            raise AmxError("syntax_error", f"{path}:{number}: a known error is written 'code<TAB>file:line<TAB>reason' with a known code; found {line!r}")
        out.append((parts[0], parts[1], parts[2], number))
    return out


def apply_known_errors(issues, folder, known, source="known errors"):
    """Mark the issues that the known-errors list names as known (severity "known"). Each listed line
    matches one issue at most: the first error with the same code at that file and line. Every listed
    line that matches no error becomes an error itself (`known_error_not_found`), so that the list stays
    exact and every other error keeps the validator strict. Returns the new issue list."""
    folder = str(Path(folder))
    out, pending = [], list(known)
    for issue in issues:
        hit = None
        if issue.severity == "error":
            for entry in pending:
                code, where = entry[0], f"{folder}/{entry[1]}"
                if issue.code == code and (issue.where == where or issue.where.startswith(where + ":")):
                    hit = entry
                    break
        if hit is not None:
            pending.remove(hit)
            out.append(Issue(issue.code, issue.where, issue.message + " [known model error]", severity="known"))
        else:
            out.append(issue)
    for code, where, reason, number in pending:
        out.append(Issue("known_error_not_found", f"{source}:{number}", f"the validator no longer finds {code} at {where}; remove this line from the known-errors file"))
    return out


def errors_after_known(model):
    """The errors of a loaded model that its known-errors file (if any) does not list."""
    path = known_errors_file(model.folder)
    issues = model.issues
    if path.exists():
        issues = apply_known_errors(issues, model.folder, read_known_errors(path), str(path))
    return [i for i in issues if i.severity == "error"]


def known_errors_file(folder):
    """The known-errors file of a model folder: <folder name>.known-model-errors.tsv next to the folder."""
    folder = Path(folder).resolve()
    return folder.parent / f"{folder.name}.known-model-errors.tsv"


# --------------------------------------------------------------------------
# Every file of a model folder: kind, parse, write
# --------------------------------------------------------------------------

def parse_provenance(text, source="provenance.txt"):
    """Read a provenance file without checking it against a model. Returns ((header, rows), issues)."""
    issues = []
    lines = _lines(text)
    if not lines or lines[0] != PROVENANCE_MAGIC:
        issues.append(Issue("bad_header", f"{source}:1", f"the first line must be {PROVENANCE_MAGIC!r}"))
    header, n = _parse_header_lines(lines, 1, PROVENANCE_KEYS, issues, source)
    rows = []
    for number in range(n, len(lines)):
        m = PROVENANCE_ROW_RE.match(lines[number])
        if not m or uid_number(m.group(1)) is None or (m.group(2) == "-") != bool(m.group(3)):
            issues.append(Issue("syntax_error", f"{source}:{number + 1}:1", "a provenance line is written 'E0001 EntityName', or 'E0001 - retired:LastName' "
                                f"for a retired identifier; found {lines[number]!r}"))
            continue
        uid, name, retired_name = m.groups()
        rows.append({"uid": uid, "name": None if name == "-" else name, "retired_name": retired_name})
    return (header, rows), issues


def file_kind(relative_path):
    """The kind of a file of a model folder, from its path relative to the folder; None for a file the tools do not read."""
    parts = Path(relative_path).parts
    name = parts[-1]
    if len(parts) == 1:
        return {"index.txt": "index", "provenance.txt": "provenance", "rules.proposal.txt": "predicate_rules",
                "meaning.tsv": "entity_meaning", "decisions.tsv": "decisions", "checks.tsv": "checks", "basis.tsv": "basis",
                "legend.txt": "legend", "legend-data.txt": "legend"}.get(name)
    if len(parts) == 2:
        folder = parts[0]
        if folder == "modules" and name.endswith(".amx2"):
            return "structure"
        if folder == "meaning" and name.endswith(".tsv"):
            return "field_meaning"
        if folder == "rules" and name.endswith(".tsv"):
            return "rules"
        if folder == "catalogs" and name.endswith(".text.amx2"):
            return "catalog_text"
        if folder == "catalogs" and name.endswith(".amx2"):
            return "catalog"
    return None


def parse_file(kind, text, source="text"):
    """Parse the text of a file of the given kind. Returns (in-memory value, issues)."""
    import amx2prose
    import amx2data
    stem = Path(str(source)).name.split(".")[0]
    if kind == "structure":
        doc = parse_text(text, source=source, canonical=True, allow_stubs=True, check_graph=False)
        return doc, doc.issues
    if kind == "index":
        header, rows, issues = parse_index(text, source)
        return (header, [(n, m) for n, m, _ in rows]), issues
    if kind == "provenance":
        return parse_provenance(text, source)
    if kind == "predicate_rules":
        meta, rules, issues = parse_rules_amx2(text, source)
        return (meta, [{k: v for k, v in r.items() if k != "where"} for r in rules]), issues
    if kind in ("catalog", "catalog_text"):
        return amx2data.parse_catalog_file(text, source, kind == "catalog_text")
    if kind == "legend":
        return text, ([] if text.endswith("\n") else [Issue("non_canonical", source, "the file must end with a line break")])
    parser, _ = amx2prose.FILE_KINDS[kind]
    return parser(text, source, stem)


def write_file(kind, value):
    """The canonical text of an in-memory value of the given kind."""
    import amx2prose
    import amx2data
    if kind == "structure":
        return value.text()
    if kind == "index":
        return index_text(*value)
    if kind == "provenance":
        return provenance_text(*value)
    if kind == "predicate_rules":
        return rules_to_amx2_text(*value)
    if kind in ("catalog", "catalog_text"):
        return amx2data.catalog_file_text(value)
    if kind == "legend":
        return value
    _, writer = amx2prose.FILE_KINDS[kind]
    return writer(value)


def same_value(kind, a, b):
    """True when two in-memory values of the given kind are equal (a structure document compares its modules and entities)."""
    if kind == "structure":
        strip = lambda doc: (list(doc.modules.items()), {n: {k: v for k, v in e.items() if k != "source"} for n, e in doc.entities.items()})
        return strip(a) == strip(b)
    return a == b


def model_files(folder):
    """[(path relative to the folder, kind)] of every file in a model folder, in a fixed order; kind is None for a file the tools do not read."""
    folder = Path(folder)
    out = []
    for path in sorted(p for p in folder.rglob("*") if p.is_file()):
        relative = path.relative_to(folder)
        if any(part.startswith(".") or part == "__pycache__" for part in relative.parts):
            continue
        out.append((relative, file_kind(relative)))
    return out


def normalize_structure_text(text):
    """Canonical form of loosely written structure text (lines that a model wrote). Returns (text, notes, errors)."""
    out, notes, errors = [], [], []
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            notes.append(f"line {number}: empty line removed")
            continue
        if line.strip().startswith("$"):
            out.append(line.strip())
            continue
        try:
            canonical, repaired = normalize_entity_line(line)
        except AmxError as exc:
            column = f", column {exc.column}" if exc.column else ""
            errors.append(f"line {number}{column}: {exc}")
            continue
        out.append(canonical)
        notes.extend(f"line {number}: {note}" for note in repaired)
    return "\n".join(out) + "\n", notes, errors


def canonical_file_text(kind, text, source="text"):
    """Canonical form of the text of a file. Structure text gets the repairs of normalize_entity_line; every
    other kind is parsed and written again. Returns (text, notes, errors); on errors the text is None."""
    if kind == "structure":
        canonical, notes, errors = normalize_structure_text(text)
        return (None if errors else canonical), notes, errors
    text = text.replace("\r\n", "\n")
    if not text.endswith("\n"):
        text += "\n"
    value, issues = parse_file(kind, text, source)
    errors = [i for i in issues if i.severity == "error" and i.code != "non_canonical"]
    if errors:
        return None, [], [repr(i) for i in errors]
    canonical = write_file(kind, value)
    notes = [f"{i.where}: {i.message}" for i in issues if i.code == "non_canonical"]
    return canonical, notes, []
