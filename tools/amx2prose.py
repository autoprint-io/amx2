#!/usr/bin/env python3
"""AMX/2 prose and table files: part of the AMX/2 library (see amx2lib.py).

The files are tab-separated, one record per line, UTF-8 with LF line breaks:

    meaning.tsv              entity meanings, in one of two forms (see EntityMeaningFile)
    meaning/<module>.tsv     field meanings of one module:      Entity.field  sentence  review
    meaning/shared.tsv       field meanings shared by entities: *.field       sentence  review
    rules/<module>.tsv       prose rules:  id  scope  title  text
    decisions.tsv            decisions:    id  status  scope  text
    checks.tsv               named checks: name  definition
    basis.tsv                field basis:  Entity.field  basis

A cell never holds a tab or a line break, and there is no escape sequence: a backslash is an ordinary
character. A cell has no space at its start or end. Only the scope of a decision can be empty.

Each `parse_*` function returns (file object, issues); each `*_text` function writes the canonical text.
"""
from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass, field as dc_field
from pathlib import Path
import re

from amx2lib import (IDENT, REVIEW_STATES, MEANING_HEADER, RESERVED_MARK_WORDS, CHECK_NAME_RE,
                     Issue, place, read_text_file, _lines)

ENTITY_RE = re.compile(r"[A-Z][A-Za-z0-9_]*\Z")
FIELD_KEY_RE = re.compile(r"([A-Z][A-Za-z0-9_]*|\*)\.(" + IDENT + r")\Z")
SCOPE_ITEM_RE = re.compile(r"([A-Z][A-Za-z0-9_]*)(?:\.(" + IDENT + r"))?\Z")
RULE_ID_RE = re.compile(r"[a-z][a-z0-9_]*\Z")
DECISION_ID_RE = re.compile(r"D[0-9]{3}\Z")
DECISION_STATES = ("agreed", "proposed")
BASIS_RE = re.compile(r"[a-z][a-z0-9_]*\Z")
SHARED_MEANING_FILE = "shared"


# --------------------------------------------------------------------------
# In-memory records
# --------------------------------------------------------------------------

@dataclass
class MeaningRow:
    key: str           # entity name, Entity.field or *.field
    text: str
    review: str
    line: int = dc_field(default=0, compare=False)


@dataclass
class EntityMeaningFile:
    """meaning.tsv. Form "base": a header line `entity<TAB>review<TAB>meaning`, then rows in that column
    order (the base form). Form "extended": no header, rows `entity<TAB>meaning<TAB>review`
    (the same column order as the field meaning files)."""
    form: str
    rows: list
    source: str = dc_field(default="meaning.tsv", compare=False)


@dataclass
class FieldMeaningFile:
    name: str          # module name, or "shared"
    rows: list
    source: str = dc_field(default="", compare=False)


@dataclass
class RuleRow:
    id: str
    scope: list
    title: str
    text: str
    line: int = dc_field(default=0, compare=False)


@dataclass
class RuleFile:
    module: str
    rows: list
    source: str = dc_field(default="", compare=False)


@dataclass
class DecisionRow:
    id: str
    status: str
    scope: list
    text: str
    line: int = dc_field(default=0, compare=False)


@dataclass
class DecisionFile:
    rows: list
    source: str = dc_field(default="decisions.tsv", compare=False)


@dataclass
class CheckRow:
    name: str
    definition: str
    line: int = dc_field(default=0, compare=False)


@dataclass
class CheckFile:
    rows: list
    source: str = dc_field(default="checks.tsv", compare=False)


@dataclass
class BasisRow:
    key: str           # Entity.field
    basis: str
    line: int = dc_field(default=0, compare=False)


@dataclass
class BasisFile:
    rows: list
    source: str = dc_field(default="basis.tsv", compare=False)


# --------------------------------------------------------------------------
# Tab-separated lines
# --------------------------------------------------------------------------

def read_tsv(text, source, names, may_be_empty=()):
    """Split the lines of a tab-separated file. `names` are the column names (for messages).
    Returns ([(line number, [cell, ...], [column of each cell])], issues). A line with another number of
    cells is reported and skipped. Empty cells (except those in `may_be_empty`) and spaces at the start
    or end of a cell are reported."""
    issues, rows = [], []
    for number, line in enumerate(_lines(text), 1):
        if line == "":
            issues.append(Issue("non_canonical", place(source, number), "empty lines are not allowed"))
            continue
        cells = line.split("\t")
        columns, at = [], 1
        for cell in cells:
            columns.append(at)
            at += len(cell) + 1
        if len(cells) != len(names):
            issues.append(Issue("syntax_error", place(source, number, 1), f"a line has {len(names)} tab-separated cells ({', '.join(names)}); found {len(cells)}"))
            continue
        bad = False
        for i, cell in enumerate(cells):
            if cell == "" and i not in may_be_empty:
                issues.append(Issue("syntax_error", place(source, number, columns[i]), f"the cell {names[i]} is empty"))
                bad = True
            elif cell != cell.strip():
                issues.append(Issue("non_canonical", place(source, number, columns[i]), f"the cell {names[i]} has a space at its start or end"))
                cells[i] = cell.strip()
        if not bad:
            rows.append((number, cells, columns))
    return rows, issues


def tsv_line(cells):
    return "\t".join(cells)


def parse_scope(text, source, number, column):
    """A scope: names separated by ', '. Each name is Entity or Entity.field. Returns (names, issues)."""
    issues = []
    if text == "":
        return [], issues
    names = [n.strip() for n in text.split(",")]
    for name in names:
        if not SCOPE_ITEM_RE.match(name):
            issues.append(Issue("syntax_error", place(source, number, column), f"a scope lists names separated by ', '; each name is Entity or Entity.field; found {name!r}"))
    if ", ".join(names) != text and not issues:
        issues.append(Issue("non_canonical", place(source, number, column), f"the names of a scope are separated by a comma and one space; expected {', '.join(names)!r}"))
    if len(set(names)) != len(names):
        issues.append(Issue("non_canonical", place(source, number, column), "a scope names the same thing twice"))
    return names, issues


def scope_text(names):
    return ", ".join(names)


# --------------------------------------------------------------------------
# Parsers and writers, one per file type
# --------------------------------------------------------------------------

def parse_entity_meaning(text, source="meaning.tsv"):
    lines = _lines(text)
    if lines and lines[0] == MEANING_HEADER:
        body = "\n".join(lines[1:]) + ("\n" if len(lines) > 1 else "")
        rows, issues = read_tsv(body, source, ("entity", "review", "meaning"))
        out = [MeaningRow(cells[0], cells[2], cells[1], number + 1) for number, cells, _ in rows]
        issues = [_shift(i, source) for i in issues]
        form = "base"
        columns = {n + 1: c for n, _, c in rows}
        review_column = {n + 1: c[1] for n, _, c in rows}
    else:
        if lines and lines[0].lower().startswith("entity\t"):
            return EntityMeaningFile("base", [], source), [Issue("bad_header", place(source, 1), f"the first line must be the column names {MEANING_HEADER!r}, or the file has no header line")]
        rows, issues = read_tsv(text, source, ("entity", "meaning", "review"))
        out = [MeaningRow(cells[0], cells[1], cells[2], number) for number, cells, _ in rows]
        form = "extended"
        review_column = {n: c[2] for n, _, c in rows}
    for row in out:
        if row.review not in REVIEW_STATES:
            issues.append(Issue("bad_review_state", place(source, row.line, review_column.get(row.line)), f"review state must be one of {', '.join(REVIEW_STATES)}; found {row.review!r}"))
        if not ENTITY_RE.match(row.key):
            issues.append(Issue("syntax_error", place(source, row.line, 1), f"the first cell of a meaning line is an entity name; found {row.key!r}"))
    return EntityMeaningFile(form, out, source), issues


def _shift(issue, source):
    """Move an issue of the body of a file with a header line down by one line."""
    m = re.match(re.escape(str(source)) + r":([0-9]+)(.*)\Z", issue.where)
    if not m:
        return issue
    return Issue(issue.code, f"{source}:{int(m.group(1)) + 1}{m.group(2)}", issue.message, issue.severity)


def entity_meaning_text(meaning_file):
    if meaning_file.form == "base":
        return "\n".join([MEANING_HEADER] + [tsv_line([r.key, r.review, r.text]) for r in meaning_file.rows]) + "\n"
    return "".join(tsv_line([r.key, r.text, r.review]) + "\n" for r in meaning_file.rows)


def parse_field_meaning(text, source, name):
    rows, issues = read_tsv(text, source, ("field", "meaning", "review"))
    out = []
    for number, cells, columns in rows:
        row = MeaningRow(cells[0], cells[1], cells[2], number)
        if not FIELD_KEY_RE.match(row.key):
            issues.append(Issue("syntax_error", place(source, number, 1), f"the first cell of a field meaning is Entity.field (or *.field in {SHARED_MEANING_FILE}.tsv); found {row.key!r}"))
        if row.review not in REVIEW_STATES:
            issues.append(Issue("bad_review_state", place(source, number, columns[2]), f"review state must be one of {', '.join(REVIEW_STATES)}; found {row.review!r}"))
        out.append(row)
    return FieldMeaningFile(name, out, source), issues


def field_meaning_text(meaning_file):
    return "".join(tsv_line([r.key, r.text, r.review]) + "\n" for r in meaning_file.rows)


def parse_rule_file(text, source, module):
    rows, issues = read_tsv(text, source, ("id", "scope", "title", "text"))
    out = []
    for number, cells, columns in rows:
        if not RULE_ID_RE.match(cells[0]):
            issues.append(Issue("bad_rule_id", place(source, number, 1), f"a rule identifier is a lowercase word with digits and _, such as party_role_unique; found {cells[0]!r}"))
        scope, found = parse_scope(cells[1], source, number, columns[1])
        issues.extend(found)
        out.append(RuleRow(cells[0], scope, cells[2], cells[3], number))
    return RuleFile(module, out, source), issues


def rule_file_text(rule_file):
    return "".join(tsv_line([r.id, scope_text(r.scope), r.title, r.text]) + "\n" for r in rule_file.rows)


def parse_decisions(text, source="decisions.tsv"):
    rows, issues = read_tsv(text, source, ("id", "status", "scope", "text"), may_be_empty=(2,))
    out = []
    for number, cells, columns in rows:
        if not DECISION_ID_RE.match(cells[0]):
            issues.append(Issue("bad_decision_id", place(source, number, 1), f"a decision identifier is D and three digits, such as D001; found {cells[0]!r}"))
        if cells[1] not in DECISION_STATES:
            issues.append(Issue("bad_decision_status", place(source, number, columns[1]), f"a decision status is {' or '.join(DECISION_STATES)}; found {cells[1]!r}"))
        scope, found = parse_scope(cells[2], source, number, columns[2])
        issues.extend(found)
        out.append(DecisionRow(cells[0], cells[1], scope, cells[3], number))
    return DecisionFile(out, source), issues


def decisions_text(decision_file):
    return "".join(tsv_line([r.id, r.status, scope_text(r.scope), r.text]) + "\n" for r in decision_file.rows)


def parse_checks(text, source="checks.tsv"):
    rows, issues = read_tsv(text, source, ("name", "definition"))
    out = []
    for number, cells, _ in rows:
        if not CHECK_NAME_RE.match(cells[0]) or cells[0] in RESERVED_MARK_WORDS:
            issues.append(Issue("bad_check_name", place(source, number, 1), f"a named check is a lowercase word with digits and _ that is not {', '.join(RESERVED_MARK_WORDS)}; found {cells[0]!r}"))
        out.append(CheckRow(cells[0], cells[1], number))
    return CheckFile(out, source), issues


def checks_text(check_file):
    return "".join(tsv_line([r.name, r.definition]) + "\n" for r in check_file.rows)


def parse_basis(text, source="basis.tsv"):
    rows, issues = read_tsv(text, source, ("field", "basis"))
    out = []
    for number, cells, columns in rows:
        m = FIELD_KEY_RE.match(cells[0])
        if not m or m.group(1) == "*":
            issues.append(Issue("syntax_error", place(source, number, 1), f"the first cell of basis.tsv is Entity.field; found {cells[0]!r}"))
        if not BASIS_RE.match(cells[1]):
            issues.append(Issue("bad_basis", place(source, number, columns[1]), f"a basis is one lowercase word in snake_case, such as adapted_standard (a field of own design has no line); found {cells[1]!r}"))
        out.append(BasisRow(cells[0], cells[1], number))
    return BasisFile(out, source), issues


def basis_text(basis_file):
    return "".join(tsv_line([r.key, r.basis]) + "\n" for r in basis_file.rows)


# file kind -> (parser taking (text, source, name), writer)
FILE_KINDS = {
    "entity_meaning": (lambda text, source, name: parse_entity_meaning(text, source), entity_meaning_text),
    "field_meaning": (parse_field_meaning, field_meaning_text),
    "rules": (parse_rule_file, rule_file_text),
    "decisions": (lambda text, source, name: parse_decisions(text, source), decisions_text),
    "checks": (lambda text, source, name: parse_checks(text, source), checks_text),
    "basis": (lambda text, source, name: parse_basis(text, source), basis_text),
}


# --------------------------------------------------------------------------
# Loading and cross-file checks
# --------------------------------------------------------------------------

def _field_names(entity):
    return {f["name"] for f in entity["fields"]}


def load_meaning_layers(model):
    """meaning.tsv (required) and meaning/*.tsv (optional)."""
    issues = model.issues
    path = model.folder / "meaning.tsv"
    if not path.exists():
        issues.append(Issue("missing_file", str(path), "the meaning layer file is missing"))
    else:
        text = read_text_file(path, issues, "meaning")
        if text is not None:
            meaning_file, found = parse_entity_meaning(text, str(path))
            issues.extend(found)
            model.meaning_file = meaning_file
            for row in meaning_file.rows:
                where = place(path, row.line)
                if row.key in model.meaning:
                    issues.append(Issue("duplicate_meaning", where, f"entity {row.key} has more than one meaning line"))
                    continue
                if row.key not in model.entities:
                    issues.append(Issue("meaning_unknown_entity", where, f"the meaning layer describes {row.key}, which the model does not define"))
                    continue
                model.meaning[row.key] = {"review": row.review, "meaning": row.text}
        for name in model.entities:
            if name not in model.meaning:
                issues.append(Issue("meaning_missing_entity", str(path), f"entity {name} has no meaning phrase"))
    folder = model.folder / "meaning"
    if not folder.is_dir():
        return
    seen = {}
    for file_path in sorted(folder.iterdir()):
        if file_path.suffix != ".tsv":
            continue
        name = file_path.stem
        if name != SHARED_MEANING_FILE and name not in model.modules:
            issues.append(Issue("field_meaning_wrong_module", str(file_path), f"meaning/{file_path.name} is named after no module of the model; "
                                f"a field meaning file is meaning/<module>.tsv or meaning/{SHARED_MEANING_FILE}.tsv"))
            continue
        text = read_text_file(file_path, issues, "field meaning")
        if text is None:
            continue
        meaning_file, found = parse_field_meaning(text, str(file_path), name)
        issues.extend(found)
        model.field_meaning_files[name] = meaning_file
        for row in meaning_file.rows:
            where = place(file_path, row.line, 1)
            m = FIELD_KEY_RE.match(row.key)
            if not m:
                continue
            entity_name, field_name = m.groups()
            if row.key in seen:
                issues.append(Issue("duplicate_meaning", where, f"{row.key} has more than one meaning line (also at {seen[row.key]})"))
                continue
            seen[row.key] = where
            if entity_name == "*":
                if name != SHARED_MEANING_FILE:
                    issues.append(Issue("field_meaning_wrong_module", where, f"a shared meaning *.{field_name} belongs in meaning/{SHARED_MEANING_FILE}.tsv"))
                elif not any(field_name in _field_names(e) for e in model.entities.values()):
                    issues.append(Issue("field_meaning_unknown_field", where, f"no entity has a field {field_name}, so *.{field_name} describes nothing"))
                continue
            if name == SHARED_MEANING_FILE:
                issues.append(Issue("field_meaning_wrong_module", where, f"meaning/{SHARED_MEANING_FILE}.tsv holds only *.field lines; {row.key} belongs in the file of its module"))
                continue
            entity = model.entities.get(entity_name)
            if entity is None or field_name not in _field_names(entity):
                issues.append(Issue("field_meaning_unknown_field", where, f"{row.key} names a field that the model does not define"))
            elif entity["module"] != name:
                issues.append(Issue("field_meaning_wrong_module", where, f"{entity_name} is in module {entity['module']}, so {row.key} belongs in meaning/{entity['module']}.tsv"))


def check_scope(model, names, where):
    """Every name of a scope is an entity, Entity.field, a catalog record type or RecordType.column."""
    out = []
    record_names = model.catalog_index.names() if model.catalog_index is not None else set()
    for name in names:
        m = SCOPE_ITEM_RE.match(name)
        if not m or name in record_names:
            continue
        entity = model.entities.get(m.group(1))
        if entity is None or (m.group(2) and m.group(2) not in _field_names(entity)):
            out.append(Issue("scope_unknown_name", where, f"the scope names {name}, which the model does not define"))
    return out


def load_checks(model):
    """checks.tsv (optional). It is read before the catalogs, whose columns can use named checks."""
    issues = model.issues
    path = model.folder / "checks.tsv"
    if path.exists():
        text = read_text_file(path, issues, "named checks")
        if text is not None:
            model.checks, found = parse_checks(text, str(path))
            issues.extend(found)
            seen = set()
            for row in model.checks.rows:
                if row.name in seen:
                    issues.append(Issue("duplicate_check_definition", place(path, row.line, 1), f"named check {row.name} is defined more than once"))
                seen.add(row.name)


def load_prose_files(model):
    """rules/*.tsv, decisions.tsv and basis.tsv: all optional. Read after the catalogs, because a scope can name a catalog record type."""
    issues = model.issues
    folder = model.folder / "rules"
    seen_rules = {}
    if folder.is_dir():
        for file_path in sorted(folder.iterdir()):
            if file_path.suffix != ".tsv":
                continue
            module = file_path.stem
            if module not in model.modules:
                issues.append(Issue("rule_wrong_module", str(file_path), f"rules/{file_path.name} is named after no module of the model; a rules file is rules/<module>.tsv"))
                continue
            text = read_text_file(file_path, issues, "rules")
            if text is None:
                continue
            rule_file, found = parse_rule_file(text, str(file_path), module)
            issues.extend(found)
            model.prose_rule_files[module] = rule_file
            for row in rule_file.rows:
                where = place(file_path, row.line)
                if row.id in seen_rules:
                    issues.append(Issue("duplicate_rule", place(file_path, row.line, 1), f"rule {row.id} is written more than once (also at {seen_rules[row.id]})"))
                seen_rules.setdefault(row.id, where)
                if not row.scope:
                    issues.append(Issue("scope_empty", where, f"rule {row.id} has an empty scope; the scope names the entities and fields that the rule constrains"))
                    continue
                issues.extend(check_scope(model, row.scope, where))
                first = SCOPE_ITEM_RE.match(row.scope[0])
                if first and first.group(1) in model.entities and model.entities[first.group(1)]["module"] != module:
                    issues.append(Issue("rule_wrong_module", where, f"the first name of the scope of rule {row.id} is {first.group(1)}, of module "
                                        f"{model.entities[first.group(1)]['module']}; the rule belongs in rules/{model.entities[first.group(1)]['module']}.tsv"))
    path = model.folder / "decisions.tsv"
    if path.exists():
        text = read_text_file(path, issues, "decisions")
        if text is not None:
            model.decisions, found = parse_decisions(text, str(path))
            issues.extend(found)
            seen, previous = set(), None
            for row in model.decisions.rows:
                where = place(path, row.line)
                if row.id in seen:
                    issues.append(Issue("duplicate_decision", where, f"decision {row.id} is written more than once"))
                elif previous is not None and row.id < previous:
                    issues.append(Issue("decision_order", where, f"decision {row.id} comes after {previous}; decisions are in ascending order"))
                seen.add(row.id)
                previous = max(previous or row.id, row.id)
                issues.extend(check_scope(model, row.scope, where))
    path = model.folder / "basis.tsv"
    if path.exists():
        text = read_text_file(path, issues, "basis")
        if text is not None:
            model.basis, found = parse_basis(text, str(path))
            issues.extend(found)
            seen = set()
            for row in model.basis.rows:
                where = place(path, row.line, 1)
                if row.key in seen:
                    issues.append(Issue("duplicate_basis", where, f"{row.key} has more than one basis line"))
                seen.add(row.key)
                m = FIELD_KEY_RE.match(row.key)
                if m and m.group(1) != "*":
                    entity = model.entities.get(m.group(1))
                    if entity is None or m.group(2) not in _field_names(entity):
                        issues.append(Issue("basis_unknown_field", where, f"basis.tsv names {row.key}, which the model does not define"))
