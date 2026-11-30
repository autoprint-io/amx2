---
name: amx2
description: Read, write, edit and validate data models in the AMX/2 format (a compact text format for LLMs and agents): legends, canonical form, context slices, catalogs and the amx2 tools.
---

# AMX/2

AMX/2 is a compact text format for data models, made to be read and written by LLMs and AI agents. A model is a folder of small text files. Load only what a task needs, and let the tools, not your reading, decide what is correct. The format is always in English: names, meanings, rules and decisions.

## Where the format and tools are

Everything is in the GitHub repository `autoprint-io/amx2`: the specification `spec/AMX-2-SPEC.md` (formal grammar of every file type; section 12.2 lists the resolved ambiguities), the legends in `spec/`, the tools in `tools/` (Python standard library only), two invented example models in `examples/`, and the tests. Attach and clone it; do not rebuild the tools from memory. Run every command from the repository folder and pass the model folder as an argument. Token counts need `pip install tiktoken`.

Without the repository (for example in a chat with pasted lines), apply the rules of this skill, say that the result is not validated, and ask for it to be validated before it goes into a model.

## The legends

Every reader gets the base legend, `spec/legend-amx2.txt`:

```
AMX/2. One entity per line: Name: id id, field type, field type, ...
Lowercase types are primitives: id text int decimal bool instant hash json quantity type_ref local_date duration uri.
A Capitalized type is a reference to that entity.
Words joined by | are enum values, never types: json|pdf|text.
T[] or (a|b)[] is a list, set[T] a set, map[K,V] a map, oneof[A,B] either type.
A trailing ? marks an optional field; all others are required.
unique: no duplicates; = v: default.
$x starts module x.
```

A model that uses the extension is read with the extended legend, `spec/legend-amx2-extended.txt`: the base legend plus these lines:

```
In place of id id: key(a,b) makes those fields the key; value marks a value with no identity, embedded whole where it is used as a type.
unique(a,b): the combination has no duplicates.
After a type: in u is the unit; > 0 or <= 100 is a bound; a lowercase word is a named check, such as nonempty.
/field is derived: computed from other data, never stored.
(a) is an enum with one value. On id, readable marks a readable text code; an id without it is a generated identifier.
```

Catalog data is read with the data legend, `spec/legend-amx2-data.txt`:

```
AMX/2 data. @Name: a, b starts a table; each line after it is one record, with its values of a, b in that order.
If Name is an entity, a and b are fields of it. If not, the header gives each column a type (a text, b int) and Name is a catalog record type.
In a header, a = v gives every record that value; {b} inside a value stands for the record's value of b; a name that is not a field is local, for use in {} only.
A field that is not in the header takes its default, or has no value.
Values: - is no value, a|b a list, k=v|k=v a map, [] an empty list, {} an empty map; a reference is the id of the record; text that holds a comma goes in "double quotes".
A file <catalog>.text.amx2 has the same tables with the names and descriptions; its first column is the key of the record.
```

In a context slice, a line `Name: ...` is an entity whose fields are left out. Value entities always appear in full.

Example:

```
$commercial
Quote: id id, customer Organization, request CustomerRequest?, status draft|sent|accepted|rejected|expired, current_revision QuoteRevision
```

`Quote` is in module `commercial` and has five fields. `id id` is a real field and counts like any other.

## Files of a model folder

| File | Content |
|---|---|
| `index.txt` | One line per entity: `Name module`. A registered model starts it with `AMX/2 index` and `%catalog=`, `%version=`, `%status=` |
| `modules/<module>.amx2` | The structure, one line per entity |
| `meaning.tsv` | One phrase per entity with its review state (`unreviewed` or `reviewed`) |
| `meaning/<module>.tsv` | One line per field meaning; every derived field needs its own line |
| `provenance.txt` | Registered models only: permanent identifiers `E0001 Name`, retired ones `E0002 - retired:OldName`, and `%last_uid` |
| `rules.proposal.txt` | Predicate rules: `unique`, `positive`, `nonnegative`, `same`, `not_before` |
| `rules/<module>.tsv` | Prose rules with their scope |
| `decisions.tsv` | Decisions `D001`… in ascending order, `agreed` or `proposed` |
| `checks.tsv` | Definition of every named check that the model uses |
| `basis.tsv` | Fields whose design comes from elsewhere, with a snake_case word such as `adapted_standard` |
| `catalogs/<catalog>.amx2` and `.text.amx2` | Catalog data, and their names and descriptions |

Every entity must appear in its module file, the index and the meaning layer (and provenance, when registered). The validator rejects the model until they agree.

## Reading

1. Find an entity in the index instead of opening modules: `grep -n '^Quote ' FOLDER/index.txt`.
2. Get only what the task needs with a context slice: `python3 tools/extract_context.py Quote --model FOLDER --depth 1 --legend`. Add `--referrers 1` for impact questions; `--meaning`, `--rules`, `--decisions` and `--catalogs` add the prose of the entities in full; `--module NAME --depth 0` gives a whole module.
3. Load a whole model only when the task really covers all of it.
4. For counts, long lists and "every entity that…" questions, use `grep` or a short script, not reading: readers most often miss an item of a long list or miscount.
5. Name modules without the `$` sign.

## Writing in canonical form

One entity per line, `Name: id id, field type, …`, one space after `:` and after each `,`, no comments, no empty lines.

- Names: entities in PascalCase, fields in snake_case, full English words. Abbreviations save no tokens and cost understanding.
- Use only the primitives of the legend: `string` → `text`, `datetime` or `timestamp` → `instant`, `date` → `local_date`, `float` or `money` → `decimal`, `boolean` → `bool`. `quantity` is a value with a unit.
- Field name and type are separated by a space, never by a colon.
- An enum that is the element of a list needs parentheses: `(json|pdf)[]`. An enum with one value is `(a)`.
- Order after a type: `?`, then `in u`, then the bounds (lower first), then the named checks in alphabetical order (`unique` and `readable` included), then `= v`. Example: `width decimal? in mm > 0 <= 5000`.
- A unit is the `id` of a record of the `Unit` catalog table, never an alias.
- A bound is a plain number: negative and decimal allowed, no `+`, no exponent, no trailing zeros.
- `id id` is a generated identifier (a UUID in catalog data). A readable code such as `poster@1` needs `id id readable`.
- `key(a,b)` and `unique(a,b)` have no space before the parenthesis. `unique(a,b)` takes only primitive, reference or enum fields.
- Every reference must name an entity that exists; check the index first, and search the index and the meanings for an entity that already covers the concept before you create one.
- In catalog data a value is read by the type of its column: `a|b` is a list only in a list column. `-` is no value; empty text is `""`; the text `-` is `"-"`. Quote a value only when it is empty, holds a comma or a quote, starts or ends with a space, or is `-`; write a quote inside as `""`. TSV cells hold no tab and no line break.

Pass lines written in a chat or by hand through the normalizer before they go into a model: `python3 tools/normalize_amx2_text.py FILE`. It repairs harmless slips, prints each repair, and stops on anything else. For a whole folder: `python3 tools/normalize_model_folder.py FOLDER`.

## Changing a model

- Add an entity: put its line in the right module file and its phrase in `meaning.tsv` as `unreviewed`; run `python3 tools/rebuild_index.py FOLDER`; in a registered model, then `python3 tools/register_new_entities.py FOLDER`.
- Delete an entity: remove its line and its phrase; in a registered model run `python3 tools/retire_entity.py Name --model FOLDER`; then `python3 tools/rebuild_index.py FOLDER`. A retired identifier is never used again.
- Rename an entity: change the name everywhere (lines, references, index, meanings, rules, scopes, catalogs) and on its provenance line. Register and retire nothing: the entity keeps its identifier.
- Never edit an identifier in `provenance.txt` and never delete a line there.

## Validate after every change

```bash
python3 tools/validate_model.py FOLDER
```

Every error gives file, line, column and what is expected. A change is finished only when this passes. For a registered model also compare with the last committed provenance: `python3 tools/validate_model.py FOLDER --previous OLD_PROVENANCE`. After a change to the tools themselves, run `python3 tools/run_all_checks.py` (expected: `5 of 5 checks pass`).

## Limits

- Phrases marked `unreviewed` are drafts; a person who knows the domain marks them `reviewed`, not you.
- Predicate rules are proposals until the model's owner accepts them.
- Work on a branch; ask before merging into `main` or deleting a file.
