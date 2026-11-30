#!/usr/bin/env python3
"""AMX/2 catalog data files: part of the AMX/2 library (see amx2lib.py).

A catalog is a file `catalogs/<catalog>.amx2` (the data) and, optionally, `catalogs/<catalog>.text.amx2`
(names and descriptions). Both have the same syntax:

    $catalog_name
    @Name: column, column = constant, column type marks, ...
    value, value, ...

A header line starts a table. `Name` is an entity of the model (its columns are fields of the entity,
written without a type) or a catalog record type (its columns have a type, in the field syntax of the
structure). The meaning of every value depends on the type of its column; section 9 of the
specification gives the rules.

`parse_catalog_file` reads one file into a CatalogFile; `catalog_file_text` writes it back in canonical
form; `load_catalogs` reads all files of a model folder and checks them against the model.
"""
from __future__ import annotations

from collections import OrderedDict, defaultdict
from dataclasses import dataclass, field as dc_field
from decimal import Decimal
import re

from amx2lib import (AmxError, ENTITY_NAME_RE, IDENT, INTEGER_RE, MODULE_NAME_RE, NUMBER_RE, Issue,
                     KNOWN_CHECKS, RESERVED_CHECKS, canonical_number, check_named_checks, element_type,
                     parse_field, field_to_amx2, place, prim, read_text_file, type_to_amx2, _lines)

TEMPLATE_RE = re.compile(r"\{([a-z_][A-Za-z0-9_]*)\}")
BARE_CONSTANT_RE = re.compile(r'[^\s,"()\[\]]+\Z')
UUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\Z")
READABLE_ID_RE = re.compile(r"[^\s|]+\Z")
INSTANT_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]+)?(?:Z|[+-][0-9]{2}:[0-9]{2})\Z")
DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\Z")
DURATION_RE = re.compile(r"P(?!\Z)(?:[0-9]+Y)?(?:[0-9]+M)?(?:[0-9]+W)?(?:[0-9]+D)?(?:T(?=[0-9])(?:[0-9]+H)?(?:[0-9]+M)?(?:[0-9]+(?:\.[0-9]+)?S)?)?\Z")
URI_RE = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*:\S+\Z")
CHECK_PATTERNS = {
    "iso_3166_1": re.compile(r"[A-Z]{2}\Z"),
    "iso_4217": re.compile(r"[A-Z]{3}\Z"),
    "bcp_47": re.compile(r"[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*\Z"),
    "iana_time_zone": re.compile(r"(?:UTC|[A-Z][A-Za-z_+-]*(?:/[A-Za-z0-9_+-]+)+)\Z"),
    "iana_media_type": re.compile(r"[a-z]+/[a-z0-9][a-z0-9.+-]*\Z"),
}
NOT_CHECKABLE_ON_ONE_VALUE = ("currency_scale",)
TEXT_SUFFIX = ".text"


# --------------------------------------------------------------------------
# In-memory records
# --------------------------------------------------------------------------

@dataclass
class Column:
    name: str
    field: dict = None          # the column definition in field syntax, or None for an untyped column
    constant: str = None        # the constant value (unquoted text), or None for a value column
    column: int = dc_field(default=0, compare=False)

    @property
    def is_constant(self):
        return self.constant is not None


@dataclass
class Row:
    values: list                # one entry per value column; None stands for "no value" (-)
    line: int = dc_field(default=0, compare=False)
    columns: list = dc_field(default_factory=list, compare=False)


@dataclass
class Table:
    name: str
    columns: list
    rows: list
    line: int = dc_field(default=0, compare=False)

    def value_columns(self):
        return [c for c in self.columns if not c.is_constant]


@dataclass
class CatalogFile:
    catalog: str
    is_text: bool
    tables: list
    source: str = dc_field(default="", compare=False)


# --------------------------------------------------------------------------
# Values: splitting, quoting
# --------------------------------------------------------------------------

def quote(text):
    return '"' + text.replace('"', '""') + '"'


def needs_quotes(text):
    """A cell value is written bare unless it is empty, holds a comma or a double quote, starts or ends
    with white space, or is the single character - (which bare means no value)."""
    return text == "" or text == "-" or "," in text or '"' in text or text != text.strip()


def cell_text(value):
    if value is None:
        return "-"
    return quote(value) if needs_quotes(value) else value


def constant_text(value):
    """A header constant is written bare when it holds no white space, comma, double quote, bracket or parenthesis."""
    return value if BARE_CONSTANT_RE.match(value) else quote(value)


def split_cells(line, start_column=1):
    """Split a record line at commas outside double quotes. Returns [(value or None, quoted, column)].
    Raises AmxError on a quote that is not closed or text after a closing quote."""
    out, i, n = [], 0, len(line)
    while True:
        while i < n and line[i] == " ":
            i += 1
        column = start_column + i
        if i < n and line[i] == '"':
            i += 1
            buf = []
            while True:
                if i >= n:
                    raise AmxError("syntax_error", "a quoted value is not closed; a value in double quotes ends with a double quote (write \"\" for a quote inside)", column=column)
                if line[i] == '"':
                    if i + 1 < n and line[i + 1] == '"':
                        buf.append('"')
                        i += 2
                        continue
                    i += 1
                    break
                buf.append(line[i])
                i += 1
            while i < n and line[i] == " ":
                i += 1
            if i < n and line[i] != ",":
                raise AmxError("syntax_error", f"after a quoted value comes a comma or the end of the line; found {line[i:i + 10]!r}", column=start_column + i)
            out.append(("".join(buf), True, column))
        else:
            j = line.find(",", i)
            j = n if j < 0 else j
            raw = line[i:j].rstrip(" ")
            if raw == "":
                raise AmxError("syntax_error", "a value is missing between two commas; write - for no value and \"\" for empty text", column=column)
            if '"' in raw:
                raise AmxError("syntax_error", f"a double quote inside a bare value; put the whole value in double quotes and write \"\" for each quote inside: {raw!r}", column=column)
            out.append((None if raw == "-" else raw, False, column))
            i = j
        if i >= n:
            return out
        i += 1   # the comma


def split_header_items(text, start_column):
    """Split header items at commas outside quotes, brackets and parentheses. Returns [(item, column)]."""
    items, depth, quoted, start, i = [], 0, False, 0, 0
    while i < len(text):
        c = text[i]
        if quoted:
            if c == '"':
                if i + 1 < len(text) and text[i + 1] == '"':
                    i += 2
                    continue
                quoted = False
        elif c == '"':
            quoted = True
        elif c in "[(":
            depth += 1
        elif c in "])":
            depth -= 1
        elif c == "," and depth == 0:
            items.append((start, i))
            start = i + 1
        i += 1
    if quoted:
        raise AmxError("syntax_error", "a quoted constant is not closed", column=start_column + len(text))
    items.append((start, len(text)))
    out = []
    for a, b in items:
        raw = text[a:b]
        item = raw.strip()
        if not item:
            raise AmxError("syntax_error", "an empty column between two commas in a header", column=start_column + a)
        out.append((item, start_column + a + len(raw) - len(raw.lstrip())))
    return out


def _unquote_constant(text, column):
    text = text.strip()
    if text.startswith('"'):
        if len(text) < 2 or not text.endswith('"'):
            raise AmxError("syntax_error", f"a quoted constant must end with a double quote: {text!r}", column=column)
        inner = text[1:-1]
        if re.search(r'(?<!")"(?!")', inner.replace('""', "")):
            raise AmxError("syntax_error", f"a double quote inside a quoted constant is written twice: {text!r}", column=column)
        return inner.replace('""', '"'), True
    if not text or not BARE_CONSTANT_RE.match(text):
        raise AmxError("syntax_error", f"a constant with white space, a comma, a quote or a bracket goes in double quotes: {text!r}", column=column)
    return text, False


def _find_equals(item):
    """Position of the '=' that starts a constant: outside quotes, not part of >=, <= or ==."""
    quoted = False
    for i, c in enumerate(item):
        if c == '"':
            quoted = not quoted
        elif c == "=" and not quoted:
            before = item[:i].rstrip()
            if before.endswith(("<", ">", "=")) or item[i + 1:i + 2] == "=":
                continue
            return i
    return -1


def parse_header_item(item, column):
    equals = _find_equals(item)
    constant = None
    left = item
    if equals >= 0:
        left = item[:equals].strip()
        constant, _ = _unquote_constant(item[equals + 1:], column + equals + 1)
    if re.fullmatch(IDENT, left):
        return Column(left, None, constant, column)
    if not left:
        raise AmxError("syntax_error", f"a header column starts with a name; found {item!r}", column=column)
    try:
        field = parse_field(left)
    except AmxError as exc:
        exc.column = column + (exc.column - 1 if exc.column else 0)
        raise
    if "default" in field:
        raise AmxError("syntax_error", f"a column has no default; '= v' after a column gives every record the value v", column=column)
    return Column(field["name"], field, constant, column)


def column_text(col):
    text = col.name if col.field is None else field_to_amx2(col.field)
    if col.constant is not None:
        text += " = " + constant_text(col.constant)
    return text


def header_text(table):
    return f"@{table.name}: " + ", ".join(column_text(c) for c in table.columns)


def parse_catalog_file(text, source, is_text=False):
    """Read one catalog file. Returns (CatalogFile, issues). Syntax only: the checks against the model
    are made by load_catalogs."""
    issues = []
    lines = _lines(text)
    catalog = None
    if not lines or not lines[0].startswith("$") or not MODULE_NAME_RE.match(lines[0][1:]):
        issues.append(Issue("catalog_bad_file", place(source, 1, 1), "the first line of a catalog file is $catalog_name"))
    else:
        catalog = lines[0][1:]
    tables, table = [], None
    for number, line in enumerate(lines[1:], 2):
        if line == "":
            issues.append(Issue("non_canonical", place(source, number), "empty lines are not allowed"))
            continue
        if line != line.rstrip(" ") or line != line.lstrip(" "):
            issues.append(Issue("non_canonical", place(source, number), "a line has no space at its start or end"))
            line = line.strip(" ")
        if line.startswith("@"):
            m = re.match(r"@(" + IDENT + r") *: *(.*)\Z", line)
            if not m:
                issues.append(Issue("syntax_error", place(source, number, 1), f"a table header is written '@Name: column, column'; found {line[:60]!r}"))
                table = None
                continue
            try:
                items = split_header_items(m.group(2), m.start(2) + 1)
                columns = [parse_header_item(item, column) for item, column in items]
            except AmxError as exc:
                issues.append(Issue(exc.code, place(source, number, exc.column), exc.message))
                table = None
                continue
            names = [c.name for c in columns]
            duplicates = sorted({n for n in names if names.count(n) > 1})
            if duplicates:
                issues.append(Issue("catalog_bad_header", place(source, number, 1), f"the header names {', '.join(duplicates)} more than once"))
            table = Table(m.group(1), columns, [], number)
            tables.append(table)
            if header_text(table) != line:
                issues.append(Issue("non_canonical", place(source, number), f"the header is not in canonical form; expected: {header_text(table)}"))
            continue
        if table is None:
            issues.append(Issue("syntax_error", place(source, number, 1), "a record line comes before any table header (or after a header that has an error)"))
            continue
        try:
            cells = split_cells(line)
        except AmxError as exc:
            issues.append(Issue(exc.code, place(source, number, exc.column), exc.message))
            continue
        wanted = len(table.value_columns())
        if len(cells) != wanted:
            issues.append(Issue("catalog_value_count", place(source, number, 1), f"the record has {len(cells)} values; the header of @{table.name} (line {table.line}) has {wanted} columns "
                                f"without '=': {', '.join(c.name for c in table.value_columns())}"))
            continue
        row = Row([value for value, _, _ in cells], number, [column for _, _, column in cells])
        table.rows.append(row)
        canonical = ", ".join(cell_text(v) for v in row.values)
        if canonical != line:
            issues.append(Issue("non_canonical", place(source, number), f"the record is not in canonical form; expected: {canonical}"))
    for t in tables:
        if not t.rows:
            issues.append(Issue("catalog_empty_table", place(source, t.line), f"table @{t.name} has no record"))
    return CatalogFile(catalog, is_text, tables, source), issues


def catalog_file_text(catalog_file):
    out = ["$" + (catalog_file.catalog or "")]
    for table in catalog_file.tables:
        out.append(header_text(table))
        out.extend(", ".join(cell_text(v) for v in row.values) for row in table.rows)
    return "\n".join(out) + "\n"


# --------------------------------------------------------------------------
# Checks against the model
# --------------------------------------------------------------------------

class Finding:
    """One problem of one value. Findings of the same kind in the same column of the same table are
    reported as one issue that lists the lines."""

    def __init__(self, code, source, line, column, group, message):
        self.code, self.source, self.line, self.column, self.group, self.message = code, source, line, column, group, message


def _aggregate(findings):
    groups = OrderedDict()
    for f in findings:
        groups.setdefault((f.code, f.source, f.group), []).append(f)
    out = []
    for (code, source, _), items in groups.items():
        first = items[0]
        if len(items) == 1:
            out.append(Issue(code, place(source, first.line, first.column), first.message))
        else:
            lines = [str(i.line) for i in items[1:]]
            shown = ", ".join(lines[:12]) + (", ..." if len(lines) > 12 else "")
            out.append(Issue(code, place(source, first.line, first.column), f"{first.message} (and {len(items) - 1} more records in this file, lines {shown})"))
    return out


class TypeInfo:
    """A record type: an entity of the model, or a catalog record type declared in a table header."""

    def __init__(self, name, entity=None):
        self.name = name
        self.entity = entity
        self.columns = OrderedDict()      # name -> field dict (for entities: the fields of the entity)
        self.declared_at = None
        if entity is not None:
            for f in entity["fields"]:
                self.columns[f["name"]] = f
        self.records = []                 # [Record]

    @property
    def is_entity(self):
        return self.entity is not None

    def id_column(self):
        return "id" if "id" in self.columns else None

    def key_columns(self):
        if self.entity is not None and self.entity.get("key") is not None:
            return list(self.entity["key"])
        return ["id"] if "id" in self.columns else []

    def single_unique_columns(self):
        out = [n for n, f in self.columns.items() if f.get("unique")]
        key = self.key_columns()
        if len(key) == 1:
            out.insert(0, key[0])
        return out


class Record:
    def __init__(self, type_name, values, source, line, columns, table_line):
        self.type_name = type_name
        self.values = values          # column name -> text or None
        self.source = source
        self.line = line
        self.columns = columns        # column name -> 1-based column of the value in the line
        self.table_line = table_line


class CatalogIndex:
    """Every record type and record of the catalogs of a model."""

    def __init__(self):
        self.types = OrderedDict()
        self.used_checks = set()
        self.pending_units = []       # (unit, place, label) of typed columns, checked once the Unit table is read
        self.pending_targets = []     # (target, place, label) of reference columns

    def names(self):
        """Every record type name and every Type.column name, for scopes."""
        out = set()
        for name, info in self.types.items():
            if not info.is_entity:
                out.add(name)
                out.update(f"{name}.{c}" for c in info.columns)
        return out

    def ids_of(self, type_name):
        info = self.types.get(type_name)
        if info is None or info.id_column() is None:
            return None
        return {r.values.get("id") for r in info.records if r.values.get("id") is not None}


def _implied_id_field():
    return {"name": "id", "parsed_type": prim("id"), "required": True, "checks": ["readable"]}


def _expand(values, where_name):
    """Replace every {name} by the value of that column, repeatedly. Returns (values, problems)."""
    resolved, problems = {}, []

    def get(name, stack):
        if name in resolved:
            return resolved[name]
        if name in stack:
            raise AmxError("catalog_template", f"the names in {{...}} form a cycle: {' -> '.join(stack + [name])}")
        raw = values.get(name)
        if raw is None:
            resolved[name] = None
            return None

        def sub(m):
            other = m.group(1)
            if other not in values:
                raise AmxError("catalog_template", f"{{{other}}} in {name} names no column or local name of the header")
            value = get(other, stack + [name])
            if value is None:
                raise AmxError("catalog_template", f"{{{other}}} in {name} stands for the value of {other}, which this record does not have")
            return value
        out = TEMPLATE_RE.sub(sub, raw)
        resolved[name] = out
        return out

    for name in list(values):
        try:
            get(name, [])
        except AmxError as exc:
            problems.append((name, exc.message))
            resolved.setdefault(name, None)
    return resolved, problems


def check_value(field, text, info_by_name, references):
    """Problems of one value (text, never None) for a column definition. Reference values are added to
    `references` as (target, value). Returns a list of messages."""
    return _check_typed(field["parsed_type"], text, field, info_by_name, references, top=True)


def _check_scalar_marks(field, text, parsed):
    problems = []
    if field.get("bounds") and parsed["kind"] == "primitive" and parsed["name"] in ("int", "decimal"):
        value = Decimal(text)
        for op, limit in field["bounds"]:
            limit = Decimal(limit)
            if not {">": value > limit, ">=": value >= limit, "<": value < limit, "<=": value <= limit}[op]:
                problems.append(f"{text} is outside the bound {op} {limit}")
    for name in field.get("checks", []):
        if name == "nonempty" and parsed["kind"] == "primitive" and not text.strip():
            problems.append("the value is empty, but the column is nonempty")
        pattern = CHECK_PATTERNS.get(name)
        if pattern and not pattern.match(text):
            problems.append(f"{text!r} does not pass the named check {name}")
    return problems


def _check_typed(parsed, text, field, info_by_name, references, top=False):
    kind = parsed["kind"]
    if kind in ("list", "set"):
        if text == "[]":
            return ["an empty list in a nonempty column"] if top and "nonempty" in field.get("checks", []) else []
        items = text.split("|")
        problems = []
        if any(i == "" for i in items):
            return [f"{text!r} has an empty list item; items are separated by single bars, as in a|b"]
        if kind == "set" and len(set(items)) != len(items):
            problems.append(f"{text!r} holds an item twice, but the column is a set")
        for item in items:
            problems.extend(_check_typed(parsed["args"][0], item, field, info_by_name, references))
        return problems
    if kind == "map":
        if text == "{}":
            return []
        problems, keys = [], []
        for pair in text.split("|"):
            if "=" not in pair:
                return [f"{text!r} is not a map; a map is written k=v|k=v, and an empty map {{}}"]
            k, v = pair.split("=", 1)
            keys.append(k)
            problems.extend(_check_typed(parsed["args"][0], k, field, info_by_name, references))
            problems.extend(_check_typed(parsed["args"][1], v, field, info_by_name, references))
        if len(set(keys)) != len(keys):
            problems.append(f"{text!r} holds a key twice")
        return problems
    if kind == "oneof":
        for alternative in parsed["args"]:
            trial = []
            if not _check_typed(alternative, text, field, info_by_name, trial):
                references.extend(trial)
                return []
        return [f"{text!r} fits none of the types of {type_to_amx2(parsed)}"]
    if kind == "enum":
        if text not in parsed["options"]:
            return [f"{text!r} is not one of the enum values {'|'.join(parsed['options'])}"]
        return []
    if kind == "reference":
        target = info_by_name.get(parsed["target"])
        if target is not None and target.entity is not None and target.entity.get("value"):
            return [f"{parsed['target']} is a value entity; a table cannot hold an embedded value"]
        references.append((parsed["target"], text))
        return []
    name = parsed["name"]
    problem = None
    if name == "int":
        if not INTEGER_RE.match(text):
            problem = f"{text!r} is not a whole number"
    elif name == "decimal":
        if not NUMBER_RE.fullmatch(text):
            problem = f"{text!r} is not a number (digits, an optional - and an optional decimal point)"
        elif canonical_number(text) != text:
            problem = f"{text!r} is not in canonical form; write {canonical_number(text)}"
    elif name == "bool":
        if text not in ("true", "false"):
            problem = f"{text!r} is not true or false"
    elif name == "id":
        if "readable" in field.get("checks", []):
            if not READABLE_ID_RE.match(text):
                problem = f"{text!r} is not a readable code: it holds no white space and no |"
        elif not UUID_RE.match(text):
            problem = f"{text!r} is not a UUID in lowercase; an id without the check readable is a generated identifier (write id id readable for a readable code)"
    elif name == "instant":
        if not INSTANT_RE.match(text):
            problem = f"{text!r} is not an instant such as 2026-11-30T15:30:00Z"
    elif name == "local_date":
        if not DATE_RE.match(text):
            problem = f"{text!r} is not a date such as 2026-11-30"
    elif name == "duration":
        if not DURATION_RE.match(text):
            problem = f"{text!r} is not an ISO 8601 duration such as PT30M"
    elif name == "uri":
        if not URI_RE.match(text):
            problem = f"{text!r} is not a URI with a scheme, such as https://example.org"
    elif name == "hash":
        if not re.fullmatch(r"[0-9a-f]+", text):
            problem = f"{text!r} is not a digest in lowercase hexadecimal digits"
    elif name == "quantity":
        m = re.fullmatch(r"(\S+) (\S+)", text)
        if not m or not NUMBER_RE.fullmatch(m.group(1)):
            problem = f"{text!r} is not a quantity: a number, one space and a unit, such as 12.5 mm"
        else:
            references.append(("Unit", m.group(2)))
    elif name == "type_ref":
        if not ENTITY_NAME_RE.match(text) or text not in info_by_name:
            problem = f"{text!r} names no entity or record type"
    if problem:
        return [problem]
    return _check_scalar_marks(field, text, parsed)


def load_catalogs(model):
    """Read catalogs/*.amx2 and check them against the model. Sets model.catalogs and model.catalog_index."""
    issues = model.issues
    folder = model.folder / "catalogs"
    if not folder.is_dir():
        return
    data_files, text_files = OrderedDict(), OrderedDict()
    for path in sorted(folder.iterdir()):
        if path.suffix != ".amx2":
            continue
        stem = path.name[:-len(".amx2")]
        is_text = stem.endswith(TEXT_SUFFIX)
        name = stem[:-len(TEXT_SUFFIX)] if is_text else stem
        text = read_text_file(path, issues, "catalog")
        if text is None:
            continue
        parsed, found = parse_catalog_file(text, str(path), is_text)
        issues.extend(found)
        if parsed.catalog is not None and parsed.catalog != name:
            issues.append(Issue("catalog_bad_file", place(path, 1, 2), f"the first line of {path.name} must be ${name}"))
        (text_files if is_text else data_files)[name] = parsed
    for name in text_files:
        if name not in data_files:
            issues.append(Issue("catalog_bad_file", text_files[name].source, f"{name}{TEXT_SUFFIX}.amx2 has no data file {name}.amx2"))
    for name, data in data_files.items():
        model.catalogs[name] = {"data": data, "text": text_files.get(name)}
    index = CatalogIndex()
    model.catalog_index = index
    findings = []
    # 1. types: entities, then record types declared by data tables
    for name, entity in model.entities.items():
        index.types[name] = TypeInfo(name, entity)
    locals_by_table = {}
    for data in data_files.values():
        for table in data.tables:
            _declare(model, index, data, table, issues, locals_by_table)
    # 2. records of the data tables
    for data in data_files.values():
        for table in data.tables:
            _records(index, data, table, findings, locals_by_table)
    # 3. text tables: new record types, prose columns, values merged into the records of the data tables
    for text in text_files.values():
        for table in text.tables:
            _text_table(model, index, text, table, issues, findings, locals_by_table)
    # 4. every record against its type; uniqueness; references
    _check_records(model, index, findings, issues)
    issues.extend(_aggregate(findings))


def _declare(model, index, data, table, issues, locals_by_table):
    where = place(data.source, table.line)
    info = index.types.get(table.name)
    locals_ = []
    if info is not None and info.is_entity and info.entity.get("value"):
        issues.append(Issue("catalog_bad_header", place(data.source, table.line, 2), f"{table.name} is a value entity: it has no records of its own, so it has no table"))
        index.types.pop(table.name, None)
        return
    if info is not None and info.is_entity:
        for col in table.columns:
            if col.field is not None:
                issues.append(Issue("catalog_bad_header", place(data.source, table.line, col.column), f"@{table.name} is an entity, so its columns take their type from the entity; write {col.name} without a type"))
            elif col.name not in info.columns:
                locals_.append(col.name)
            elif info.columns[col.name].get("derived"):
                issues.append(Issue("catalog_bad_header", place(data.source, table.line, col.column), f"{table.name}.{col.name} is derived, so a table does not give it"))
        locals_by_table[(data.source, table.line)] = locals_
        _check_locals(table, locals_, data.source, issues)
        return
    if not ENTITY_NAME_RE.match(table.name):
        issues.append(Issue("catalog_bad_header", place(data.source, table.line, 2), f"a record type name starts with a capital letter; found {table.name}"))
    declared = OrderedDict()
    for col in table.columns:
        if col.field is None:
            if col.name == "id":
                declared["id"] = _implied_id_field()
            else:
                locals_.append(col.name)
            continue
        if col.field.get("derived"):
            issues.append(Issue("catalog_bad_header", place(data.source, table.line, col.column), f"a column of a record type is never derived: {col.name}"))
        if col.name == "id" and col.field["parsed_type"] != prim("id"):
            issues.append(Issue("catalog_bad_header", place(data.source, table.line, col.column), "a column named id has type id: write id id or id id readable"))
        declared[col.name] = col.field
    locals_by_table[(data.source, table.line)] = locals_
    _check_locals(table, locals_, data.source, issues)
    if info is None:
        info = TypeInfo(table.name)
        info.columns = declared
        info.declared_at = where
        index.types[table.name] = info
        _check_column_marks(model, index, table.name, table.columns, data.source, table.line, issues)
    elif [(n, field_to_amx2(f)) for n, f in info.columns.items()] != [(n, field_to_amx2(f)) for n, f in declared.items()]:
        issues.append(Issue("catalog_column_conflict", where, f"record type {table.name} is declared again with other columns; the first declaration is at {info.declared_at}"))


def _check_column_marks(model, index, type_name, columns, source, table_line, issues):
    """Named checks of typed columns now; units and reference targets once every table is read."""
    defined = None if model.checks is None else {row.name for row in model.checks.rows}
    for col in columns:
        f = col.field
        if f is None:
            continue
        where = place(source, table_line, col.column)
        label = f"{type_name}.{col.name}"
        names = list(f.get("checks", [])) + (["unique"] if f.get("unique") else [])
        index.used_checks.update(names)
        issues.extend(check_named_checks(names, f, label, where, defined))
        if f.get("unit") is not None:
            index.pending_units.append((f["unit"], where, label))
        for target in [t["target"] for t in _walk(f["parsed_type"]) if t["kind"] == "reference"]:
            index.pending_targets.append((target, where, label))


def _walk(parsed):
    yield parsed
    for a in parsed.get("args", []):
        yield from _walk(a)


def _check_locals(table, locals_, source, issues):
    used = set()
    for col in table.columns:
        if col.constant is not None:
            used.update(TEMPLATE_RE.findall(col.constant))
    for row in table.rows:
        for value in row.values:
            if value is not None:
                used.update(TEMPLATE_RE.findall(value))
    for name in locals_:
        if name not in used:
            col = next(c for c in table.columns if c.name == name)
            issues.append(Issue("catalog_unused_local", place(source, table.line, col.column), f"{name} is not a column of {table.name}, so it is a local name, "
                                f"but no {{{name}}} uses it; check the spelling of the column"))


def _records(index, data, table, findings, locals_by_table):
    info = index.types.get(table.name)
    if info is None:
        return
    value_columns = table.value_columns()
    for row in table.rows:
        raw = OrderedDict()
        columns = {}
        for col in table.columns:
            if col.is_constant:
                raw[col.name] = col.constant
                columns[col.name] = None
        for col, value, column in zip(value_columns, row.values, row.columns):
            raw[col.name] = value
            columns[col.name] = column
        values, problems = _expand(raw, table.name)
        for name, message in problems:
            findings.append(Finding("catalog_template", data.source, row.line, columns.get(name), (table.line, name, "template"), message))
        for name in locals_by_table.get((data.source, table.line), []):
            values.pop(name, None)
        record = Record(table.name, values, data.source, row.line, columns, table.line)
        info.records.append(record)


def _text_table(model, index, text, table, issues, findings, locals_by_table):
    info = index.types.get(table.name)
    first = table.columns[0]
    if info is None:
        # a record type that only a text file has: every value column is typed, the first one is its key
        if first.field is None:
            issues.append(Issue("catalog_bad_header", place(text.source, table.line, first.column), f"@{table.name} is no entity and no record type of the data files, "
                                "so this table declares a new record type: give every column a type, as in 'kind text unique'"))
            return
        _declare(model, index, text, table, issues, locals_by_table)
        info = index.types.get(table.name)
        key = first.name
        if not (key == "id" or info.columns[key].get("unique")):
            issues.append(Issue("catalog_bad_header", place(text.source, table.line, first.column), f"the first column of a text table is the key of the record: id or a unique column; {key} is neither"))
        _records(index, text, table, findings, locals_by_table)
        return
    if first.field is not None or first.is_constant:
        issues.append(Issue("catalog_bad_header", place(text.source, table.line, first.column), f"the first column of a text table names the key of the record of @{table.name}, without a type and without '='"))
        return
    key = first.name
    if key not in info.single_unique_columns():
        issues.append(Issue("catalog_bad_header", place(text.source, table.line, first.column), f"the first column of a text table is the key of the record: "
                            f"{' or '.join(info.single_unique_columns()) or 'a unique column'} for {table.name}; found {key}"))
        return
    locals_ = []
    data_columns = set()
    for r in info.records:
        data_columns.update(n for n, v in r.values.items() if v is not None)
    for col in table.columns[1:]:
        where = place(text.source, table.line, col.column)
        if info.is_entity:
            if col.field is not None:
                issues.append(Issue("catalog_bad_header", where, f"@{table.name} is an entity, so its columns take their type from the entity; write {col.name} without a type"))
            elif col.name not in info.columns:
                locals_.append(col.name)
            continue
        if col.field is None:
            locals_.append(col.name)
            continue
        if col.name in info.columns:
            issues.append(Issue("catalog_column_conflict", where, f"{table.name}.{col.name} is a column of the data table already; a text table adds other columns"))
            continue
        info.columns[col.name] = col.field
        _check_column_marks(model, index, table.name, [col], text.source, table.line, issues)
    _check_locals(table, locals_, text.source, issues)
    by_key = {}
    for r in info.records:
        if r.values.get(key) is not None:
            by_key.setdefault(r.values[key], r)
    value_columns = table.value_columns()
    for row in table.rows:
        raw = OrderedDict((c.name, c.constant) for c in table.columns if c.is_constant)
        columns = {c.name: None for c in table.columns if c.is_constant}
        for col, value, column in zip(value_columns, row.values, row.columns):
            raw[col.name] = value
            columns[col.name] = column
        values, problems = _expand(raw, table.name)
        for name, message in problems:
            findings.append(Finding("catalog_template", text.source, row.line, columns.get(name), (table.line, name, "template"), message))
        record = by_key.get(values.get(key))
        if record is None:
            findings.append(Finding("catalog_text_unknown_record", text.source, row.line, columns.get(key), (table.line, key, "unknown"),
                                    f"no record of {table.name} in the data tables has {key} {values.get(key)!r}"))
            continue
        for name, value in values.items():
            if name == key or name in locals_:
                continue
            if record.values.get(name) is not None:
                findings.append(Finding("catalog_column_conflict", text.source, row.line, columns.get(name), (table.line, name, "conflict"),
                                        f"{table.name}.{name} has a value in the data table already (line {record.line} of {record.source})"))
                continue
            record.values[name] = value
            record.columns[name] = columns.get(name)
            record.text_places = getattr(record, "text_places", {})
            record.text_places[name] = (text.source, row.line, table.line)


def _place_of(record, name):
    """(source, line, column, table line) of the value of column `name` of a record."""
    places = getattr(record, "text_places", {})
    if name in places:
        source, line, table_line = places[name]
        return source, line, record.columns.get(name), table_line
    return record.source, record.line, record.columns.get(name), record.table_line


def _check_records(model, index, findings, issues):
    references = []
    units = index.ids_of("Unit")
    for target, where, label in index.pending_targets:
        if target not in index.types:
            issues.append(Issue("unknown_reference", where, f"{label} refers to {target}, which is no entity and no record type"))
    for unit, where, label in index.pending_units:
        if units is None or unit not in units:
            issues.append(Issue("unknown_unit", where, f"{label} is 'in {unit}', which is not an identifier of the Unit table"))
    for info in index.types.values():
        if not info.records:
            continue
        for record in info.records:
            for name, f in info.columns.items():
                value = record.values.get(name)
                source, line, column, table_line = _place_of(record, name)
                group = (info.name, name)
                if value is None and info.is_entity and "default" in f and name not in record.values:
                    continue   # the field takes its default
                if value is None:
                    if f["required"] and not f.get("derived") and name in info.columns:
                        findings.append(Finding("catalog_missing_value", record.source, record.line, 1, (info.name, name, "missing"),
                                                f"{info.name}.{name} is required, but the record has no value for it"
                                                + (" and the field has no default" if info.is_entity else "")))
                    continue
                refs = []
                field = f
                if name == "id" and info.is_entity and info.entity["fields"] and info.entity["fields"][0]["name"] == "id":
                    field = info.entity["fields"][0]
                for message in check_value(field, value, index.types, refs):
                    kind = re.sub(r"'[^']*'|\"[^\"]*\"|-?[0-9][0-9.]*", "", message)
                    findings.append(Finding("catalog_bad_value", source, line, column, group + (kind,), f"{info.name}.{name}: {message}"))
                for target, item in refs:
                    references.append((target, item, source, line, column, group, f"{info.name}.{name}"))
        _check_unique(info, findings)
    # references
    ids = {}
    for target, item, source, line, column, group, label in references:
        info = index.types.get(target)
        if info is None:
            continue
        if target not in ids:
            ids[target] = None if info.id_column() is None else {r.values.get("id") for r in info.records}
        known = ids[target]
        if known is None:
            findings.append(Finding("catalog_unresolved_reference", source, line, column, group + ("nokey",),
                                    f"{label} refers to {target}, whose records have no id, so a value cannot name one"))
        elif not info.records:
            findings.append(Finding("catalog_unresolved_reference", source, line, column, group + ("norecords",),
                                    f"{label} refers to {target} {item!r}, but the catalogs hold no record of {target}"))
        elif item not in known:
            findings.append(Finding("catalog_unresolved_reference", source, line, column, group + ("missing",),
                                    f"{label} refers to {target} {item!r}, which no record of {target} has as its id"))


def _check_unique(info, findings):
    key = info.key_columns()
    groups = []
    if key:
        groups.append(("catalog_duplicate_record", key))
    for name, f in info.columns.items():
        if f.get("unique") and [name] != key:
            groups.append(("catalog_duplicate_value", [name]))
    if info.entity is not None:
        for g in info.entity.get("unique_groups", []):
            groups.append(("catalog_duplicate_value", list(g)))
    for code, names in groups:
        seen = {}
        for record in info.records:
            values = tuple(record.values.get(n) for n in names)
            if any(v is None for v in values):
                continue
            if values in seen:
                first = seen[values]
                what = "identifier" if code == "catalog_duplicate_record" else ("value of " + ", ".join(names))
                findings.append(Finding(code, record.source, record.line, record.columns.get(names[0]), (info.name, ",".join(names), code),
                                        f"two records of {info.name} have the same {what} {', '.join(values)} (also line {first.line} of {first.source})"))
            else:
                seen[values] = record


# --------------------------------------------------------------------------
# For context slices
# --------------------------------------------------------------------------

def tables_of(model, names):
    """The data and text tables whose name is one of `names`, as text grouped by catalog file:
    [(file label, text)]. Also returns the data legend features that the tables use."""
    out, features = [], {"always"}
    for catalog, files in model.catalogs.items():
        for kind, f in (("data", files["data"]), ("text", files["text"])):
            if f is None:
                continue
            chosen = [t for t in f.tables if t.name in names]
            if not chosen:
                continue
            if kind == "text":
                features.add("text_table")
            text = "$" + catalog + "\n"
            for t in chosen:
                text += header_text(t) + "\n" + "".join(", ".join(cell_text(v) for v in r.values) + "\n" for r in t.rows)
                if any(c.is_constant for c in t.columns):
                    features.add("constant_template_or_local")
                if any(v is not None and TEMPLATE_RE.search(v) for r in t.rows for v in r.values):
                    features.add("constant_template_or_local")
                entity = model.entities.get(t.name)
                if entity is not None:
                    given = {c.name for c in t.columns}
                    if any(c.name not in {f["name"] for f in entity["fields"]} for c in t.columns):
                        features.add("constant_template_or_local")
                    if kind == "data" and any(f["name"] not in given for f in entity["fields"]):
                        features.add("omitted_field")
            out.append((f"{catalog}{'.text' if kind == 'text' else ''}.amx2", text))
    return out, features
