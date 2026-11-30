# AMX/2

AMX/2 is a compact text format for data models, made to be read and written by LLMs and AI agents. A model is a folder of small text files: the structure (one line per entity), the meanings, the rules, the decisions and the catalog data are in separate files, so an agent loads only what a task needs. Every file has one exact grammar and one canonical text, so tools can check a model completely.

This repository holds the format and its tools. It holds no model of any real system: the two models in `examples/` are invented and exist to show and test every construct.

## Contents

| Folder | Content |
|---|---|
| `spec/` | `AMX-2-SPEC.md`, the specification (grammar of every file, canonical form, validation, decisions), and the legends a reader gets: `legend-amx2.txt` (base), `legend-amx2-extended.txt` (extended), `legend-amx2-data.txt` (catalog data), `legend-amx2-slice-note.txt` (stub lines) |
| `tools/` | Command line tools, Python standard library only. The library is `amx2lib.py` with `amx2prose.py` (prose and table files) and `amx2data.py` (catalog data); every tool uses it |
| `examples/trade/` | A registered model in the base notation: index header, permanent identifiers, predicate rules |
| `examples/shop/` | An unregistered model in the extended notation: keys, value entities, units, bounds, named checks, derived fields, prose files and catalogs |
| `test/unit/` | Unit tests |
| `skills/amx2/SKILL.md` | The skill that teaches an agent to read, write and validate AMX/2 |

## A first look

```
$commercial
Quote: id id, customer Organization, request CustomerRequest?, status draft|sent|accepted|rejected|expired, current_revision QuoteRevision
```

`Quote` is an entity of module `commercial`. `customer` is a required reference to `Organization`, `request` an optional one, `status` an enum with five values.

## Commands, in the order of use

Run every command from this folder. Tools that take a model folder use the current folder when none is given.

1. `python3 tools/normalize_amx2_text.py FILE` — prints one file in canonical form and lists each repair; use it on text that a model or a person wrote.
2. `python3 tools/normalize_model_folder.py FOLDER` — rewrites every file of a model folder in canonical form (`--check` only reports).
3. `python3 tools/rebuild_index.py FOLDER` — rewrites `index.txt` from the module files after you add, remove or move entity lines.
4. `python3 tools/register_new_entities.py FOLDER` — gives each new entity of a registered model its permanent identifier.
5. `python3 tools/retire_entity.py NAME --model FOLDER` — retires the identifier of a deleted entity, so that it is never given again.
6. `python3 tools/validate_model.py FOLDER` — validates a whole model folder: grammar, canonical form and every link between files. `--previous OLD_PROVENANCE` also checks that no identifier was removed or reused; `--text FILE` validates one text, such as a slice.
7. `python3 tools/check_rules.py FOLDER` — type-checks the predicate rules against the model.
8. `python3 tools/extract_context.py NAME --model FOLDER [--depth N] [--referrers N] [--meaning] [--rules] [--decisions] [--catalogs] [--legend]` — prints the smallest self-contained slice for some entities, with only the legend lines it needs.
9. `python3 tools/count_tokens.py FILE ...` — counts o200k_base tokens.
10. `python3 tools/run_all_checks.py` — runs every check of this repository; expected: `5 of 5 checks pass`.

`count_tokens.py` and check 5 need a token counter: `pip install tiktoken`, or `npm install` once in `tools/node_o200k`.

## Writing a model

- Use English for every name and every text. The format is always English.
- Start from the example that fits: `examples/trade/` for a registered model, `examples/shop/` for the extended notation.
- After every change: `python3 tools/rebuild_index.py FOLDER`, then `python3 tools/validate_model.py FOLDER`. A change is finished only when the validator passes.
- A model folder can have a known-errors file next to it, `<folder name>.known-model-errors.tsv`, for a real error that must stay for a while; each line names one error, so the validator stays strict for everything else.
