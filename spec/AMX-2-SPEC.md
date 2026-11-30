# AMX/2 specification

AMX/2 is a compact text notation for data models. It lists entities, their fields, the type of each field, and the references between entities. The extended notation adds identity keys, value entities, combined unique constraints, units, bounds, named checks, derived fields, readable identifiers, catalog data tables, and separate prose files for meanings, rules and decisions. Its main readers are LLMs and AI agents, so it is made to cost few tokens and to be read without mistakes. Its second readers are tools: every file has one exact grammar and one canonical text.

The notation name is `AMX/2`. Section 12 gives the reasons for its design. The notation and its tools are written in English, and so are the models written in it. The reference implementation is the library `tools/amx2lib.py` with its two modules `tools/amx2prose.py` (prose and table files) and `tools/amx2data.py` (catalog data). Every tool uses this library; no tool has its own parser.

How to read the grammars. They use EBNF: `=` defines a rule, `|` separates alternatives, `[ x ]` is optional, `{ x }` is zero or more, `"x"` is literal text, `(* *)` is a comment. `SP` is one space, `TAB` one tab, `LF` one line break (U+000A). A grammar gives the canonical form: one space where it shows one, no other spaces. Section 4.3 says which other spellings the parser accepts and the normalizer repairs. Examples in blocks marked `examples` are run by the unit tests: `accept KIND: TEXT` must be read with no finding and written back unchanged; `reject KIND CODE: TEXT` must give the error `CODE`. `<TAB>` and `<LF>` stand for a tab and a line break.

## 1. Legends

### 1.1 Base legend

Send a legend to every reader, before any AMX/2 text. The base legend is stored in `spec/legend-amx2.txt`. It has 134 tokens. Its limit is 150 tokens, measured in o200k_base (section 12.3).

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

When the text is a context slice (section 10) with stub lines, add this line. It is stored in `spec/legend-amx2-slice-note.txt` (13 tokens).

```
Name: ... is an entity whose fields are left out here.
```

Notes on this legend:

- The first line shows `id id` because every entity with an identifier starts with that field (section 4.2, rule 3). A writer who copies the pattern writes a valid line.
- The legend has no sentence about the `id` field. The field is written on every line, so the legend needs no rule for it (section 12.1, decision 7).
- The base legend does not explain the one-value enum. The base spelling `|standard` and the extended spelling `(standard)` are both valid (section 12.2, point 7). The extended legend explains `(a)`.

### 1.2 Extended legend

A model that uses the extension is read with the extended legend, stored in `spec/legend-amx2-extended.txt`. Its first eight lines are the base legend, unchanged. It has 252 tokens; its limit is 265 tokens (section 12.3).

```
AMX/2. One entity per line: Name: id id, field type, field type, ...
Lowercase types are primitives: id text int decimal bool instant hash json quantity type_ref local_date duration uri.
A Capitalized type is a reference to that entity.
Words joined by | are enum values, never types: json|pdf|text.
T[] or (a|b)[] is a list, set[T] a set, map[K,V] a map, oneof[A,B] either type.
A trailing ? marks an optional field; all others are required.
unique: no duplicates; = v: default.
$x starts module x.
In place of id id: key(a,b) makes those fields the key; value marks a value with no identity, embedded whole where it is used as a type.
unique(a,b): the combination has no duplicates.
After a type: in u is the unit; > 0 or <= 100 is a bound; a lowercase word is a named check, such as nonempty.
/field is derived: computed from other data, never stored.
(a) is an enum with one value. On id, readable marks a readable text code; an id without it is a generated identifier.
```

### 1.3 Data legend

A reader that receives catalog tables (section 9) also gets the data legend, stored in `spec/legend-amx2-data.txt`. It has 215 tokens; its limit is 226 tokens.

```
AMX/2 data. @Name: a, b starts a table; each line after it is one record, with its values of a, b in that order.
If Name is an entity, a and b are fields of it. If not, the header gives each column a type (a text, b int) and Name is a catalog record type.
In a header, a = v gives every record that value; {b} inside a value stands for the record's value of b; a name that is not a field is local, for use in {} only.
A field that is not in the header takes its default, or has no value.
Values: - is no value, a|b a list, k=v|k=v a map, [] an empty list, {} an empty map; a reference is the id of the record; text that holds a comma goes in "double quotes".
A file <catalog>.text.amx2 has the same tables with the names and descriptions; its first column is the key of the record.
```

### 1.4 Only the lines a text needs

`tools/extract_context.py --legend` sends only the legend lines that a slice needs. Each line has one condition:

| Line of the extended legend | Sent when the slice has |
|---|---|
| 1 `AMX/2. One entity per line` and 8 `$x starts module x.` | always |
| 2 primitives | a primitive type |
| 3 references | a reference |
| 4 `Words joined by \|` | an enum written with bars (two or more values, or `\|a`) |
| 5 lists, sets, maps, oneof | a list, set, map or oneof |
| 6 `?` | an optional field |
| 7 `unique`, `= v` | a field marked `unique` or with a default |
| 9 `key(a,b)`, `value` | an entity with `key(...)` or `value` |
| 10 `unique(a,b)` | an entity with `unique(...)` |
| 11 unit, bound, named check | a field with `in u`, a bound or a named check other than `unique` |
| 12 `/field` | a derived field |
| 13 `(a)`, `readable` | a one-value enum written `(a)` or the check `readable` |
| slice note | a stub line |
| data legend 1, 2 and 5 | catalog tables |
| data legend 3 | a constant, a `{name}` or a local name in a table |
| data legend 4 | an entity table that leaves out a field |
| data legend 6 | a table of a text file |

## 2. Examples

```
$commercial
Quote: id id, customer Organization, request CustomerRequest?, status draft|sent|accepted|rejected|expired, current_revision QuoteRevision
QuoteRevision: id id, quote Quote, revision int, created_at instant, lines QuoteLine[], currency text, total decimal, valid_until local_date?
```

Read it like this. `Quote` is an entity in module `commercial`. It has five fields: `id` (the identifier of a record, of primitive type `id`), then `customer` (a required reference to entity `Organization`), `request` (an optional reference to `CustomerRequest`), `status` (a required enum with five values) and `current_revision` (a required reference to `QuoteRevision`). In `QuoteRevision`, `lines` is a required list of references to `QuoteLine`.

An example of the extension:

```
$company
SeriesCounter: key(series,period), series DocumentSeries, period int >= 2000 <= 9999, last_number int >= 0 = 0
$partners
PartyRole: id id, party Party, role customer|supplier|carrier, since local_date?, unique(party,role)
PartySnapshot: value, name text, tax_id text?, contact ContactSnapshot?, address AddressSnapshot
$inventory
StockUnit: id id, material Material, location StockLocation, quantity decimal >= 0, received_at local_date, /value decimal >= 0
$catalog
Material: id id readable, name text nonempty, thickness_mm decimal? in mm > 0, width_mm decimal in mm > 0, weight decimal? in g/m2 > 0, manufacturer text?
```

`SeriesCounter` has no `id`: the pair `series` and `period` identifies a record. `PartyRole` has an identifier, and no two records have the same `party` and `role`. `PartySnapshot` is a value: it has no identity, and a field whose type is `PartySnapshot` holds a copy of it. In `StockUnit`, `value` is computed, never stored. In `Material`, the identifier is a readable code such as `vinyl-matte`, `width_mm` is a decimal in millimetres above 0, and `name` must not be empty.

The folder `examples/` has two complete models: `examples/trade/` (registered, base notation) and `examples/shop/` (unregistered, extended notation with catalogs and prose files).

## 3. Files of a model

A model is a folder. Structure, meaning, rules and data are in separate files, so that an agent loads only what a task needs. The files are layers of one model: they must agree (section 13).

| File | Content | Required | Section |
|---|---|---|---|
| `index.txt` | One line per entity with its module; for a registered model also the name, version and status | yes | 5 |
| `modules/<module>.amx2` | The structure: one file per module, one line per entity | yes | 4 |
| `meaning.tsv` | One short English phrase per entity, with a review state | yes | 6.1 |
| `meaning/<module>.tsv`, `meaning/shared.tsv` | Field meanings | no | 6.2 |
| `provenance.txt` | Permanent identifiers of the entities (a registered model only) | for a registered model | 7 |
| `rules.proposal.txt` | Predicate rules (invariants a tool can type-check) | no | 8.1 |
| `rules/<module>.tsv` | Prose rules, each with the scope it constrains | no | 8.2 |
| `decisions.tsv` | Design decisions | no | 8.3 |
| `checks.tsv` | Definitions of the named checks | when a field uses a named check other than `unique` | 8.4 |
| `basis.tsv` | Fields whose design rests on a standard or an outside proposal | no | 8.5 |
| `catalogs/<catalog>.amx2`, `catalogs/<catalog>.text.amx2` | Catalog data and its names and descriptions | no | 9 |
| `legend.txt`, `legend-data.txt` | Copies of the legends, for a reader who gets the folder | no | 1 |

A model is **registered** when its index starts with the header lines (name, version, status) and it has `provenance.txt`. A model is **unregistered** when it has neither: its entities have no permanent identifiers yet. Having only one of the two is an error (`bad_header`). An entity gets a permanent identifier only once the model is registered, and an identifier is never used again.

All files are UTF-8 text with LF line breaks. Every file ends with a line break and has no empty line. `tools/normalize_model_folder.py` rewrites every file of a folder in canonical form; a second run changes nothing.

## 4. Structure text

A structure text is a module file, several module files joined, or a context slice.

### 4.1 Grammar

```
module-file    = module-line LF { entity-line LF } ;
text           = { ( module-line | entity-line | stub-line ) LF } ;
module-line    = "$" name ;
stub-line      = entity-name ": ..." ;                     (* context slices only *)
entity-line    = entity-name ": " identity { ", " field } { ", " unique-group } ;
identity       = id-field | key | "value" ;
id-field       = "id id" [ " readable" ] ;
key            = "key(" field-name { "," field-name } ")" ;
unique-group   = "unique(" field-name "," field-name { "," field-name } ")" ;
field          = [ "/" ] field-name SP type [ "?" ] [ " in " unit ] [ SP bounds ] { SP check-name } [ " = " default ] ;
bounds         = lower [ SP upper ] | upper ;
lower          = ( ">" | ">=" ) SP number ;
upper          = ( "<" | "<=" ) SP number ;
type           = element { "[]" } ;
element        = primitive | entity-name | enum | "(" enum ")" | one-value-enum
               | "set[" type "]" | "map[" type "," type "]" | "oneof[" type "," type { "," type } "]" ;
enum           = value "|" value { "|" value } ;
one-value-enum = "(" value ")" | "|" value ;
default        = number | quoted-string | value ;
number         = [ "-" ] ( "0" | nonzero-digit { digit } ) [ "." { digit } nonzero-digit ] ;
unit           = unit-start { unit-char } ;
unit-start     = letter | "_" | "%" | "°" ;
unit-char      = letter | digit | "_" | "/" | "%" | "°" ;
check-name     = lowercase-letter { lowercase-letter | digit | "_" } ;      (* not the word in *)
primitive      = "id" | "text" | "int" | "decimal" | "bool" | "instant" | "hash" | "json"
               | "quantity" | "type_ref" | "local_date" | "duration" | "uri" ;
entity-name    = capital-letter { ascii-letter | digit | "_" } ;
name           = ( ascii-letter | "_" ) { ascii-letter | digit | "_" } ;
field-name     = name ;
value          = name ;
quoted-string  = '"' { character | escape } '"' ;          (* a JSON string *)
```

`letter` in a unit is any Unicode letter (`°C` and `µm` are units). `ascii-letter` is A to Z and a to z.

### 4.2 Rules

1. **Module.** `$name` starts a module. Every entity line belongs to the last module line before it. A module name appears once in a text.
2. **One entity per line.** The whole entity is on one line. A search for `^Quote:` returns the whole entity, a diff shows one changed line per changed entity, and an agent can replace one entity without touching another.
3. **Identity.** The first item of a line states the identity of the entity, in one of three ways:
   - `id id`: the field named `id`, of primitive type `id`, required, holds a **generated identifier** (a UUID). `id id readable`: the same field holds a **readable code** that is assigned, composed or imported, such as `poster@1`. A readable code is never empty. A line without one of the three forms first is an error (`missing_id_field`). A first field named `id` with another type, with `?`, a default or a mark other than `readable` is an error (`bad_id_field`). No other field may be named `id` (`duplicate_field`). The v0.3.1 model has 1,902 fields; 290 of them are these `id` fields.
   - `key(a,b)`: the listed fields together identify a record, in place of an `id` field. `key(a)` with one field is allowed. Each key field is a field of the same line, required, not derived, of primitive, reference or enum type, and not an embedded value (`bad_key`). The entity has no field `id` (`bad_key`).
   - `value`: a **value entity** has no identity. A field of another entity whose type is its name holds a copy of it (it is embedded), not a reference. A value entity has no field `id`, no `key(...)`, no `unique(...)` and no field marked `unique` (`bad_value_entity`). Its fields refer only to other value entities (`bad_value_entity`), and value entities do not embed each other in a cycle (`value_cycle`).
4. **Entity names start with a capital letter.** This is what tells a reference from a primitive.
5. **Types.**
   - A lowercase word that stands alone is a primitive. A word that is not in the primitive list is an error (`unknown_primitive`).
   - A capitalized word that stands alone is a reference to the entity with that name, or an embedding when the entity is a value entity. The entity must exist in the model (`unknown_reference`). A module file cannot refer to a catalog record type (section 9); a field that holds the identifier of a catalog record has type `text`.
   - Words joined by `|` are the values of an enum. Inside an enum every word is a value and never a type, whatever its spelling. `json|pdf|text` is an enum with three values. `GET|POST` is an enum with two values. A value appears once in an enum (`duplicate_enum_option`).
   - An enum with one value is written `(a)`. This works when `a` starts with a lowercase letter or `_` and is not a primitive or `set`, `map`, `oneof`: `(half_up)`. Any other value is written `|a`: `|text`, `|GET`. The base spelling `|a` is valid for every value and means the same; the validator gives a warning (`one_value_enum_bar`) where `(a)` could be used.
   - `T[]` is a list of T. `set[T]` is a set of T. `map[K,V]` is a map from K to V. `oneof[A,B,...]` accepts a value of any one of the listed types. These forms nest: `text[][]`, `set[a|b][]`, `map[text,Quote[]]`, `oneof[Quote,text]`. An enum of two or more values that is the element of a list is in parentheses: `(a|b)[]`. A bare `a|b[]` is an error (`malformed_collection`), because a reader could take it as "a, or a list of b".
6. **Optional.** A `?` directly after the type marks the field as optional. A field with no `?` is required. The `?` belongs to the field, not to the items of a list: `Material[]?` is an optional list.
7. **Unit.** `in u` gives the unit of a number. The field has type `int` or `decimal`, or a list or set of them (`bad_unit`). `u` is the identifier of a record of the record type `Unit` of the catalogs, not one of its aliases (`unknown_unit`). `quantity` stays what it was: a value that carries its own unit.
8. **Bounds.** `> n`, `>= n`, `< n` and `<= n` limit a number. A field has at most one lower bound (`>` or `>=`) and one upper bound (`<` or `<=`), written lower first. The field has type `int` or `decimal`, or a list or set of them; a bound of an `int` is a whole number; the two bounds leave at least one value (`bad_bound`). On a list, a bound holds for every item.
9. **Named checks.** A lowercase word after the type is a named check. `unique` and `readable` have a fixed meaning (rules 3 and 10). Every other named check is defined in `checks.tsv` (`unknown_check`, section 8.4). A check is written once per field (`duplicate_check`). The tools know the type that these checks apply to (`bad_check_type`): `nonempty` (text-like types and collections), `iso_3166_1`, `iso_4217`, `bcp_47`, `iana_time_zone`, `iana_media_type` (text, or a list or set of text), `currency_scale` (decimal, or a list or set of decimal). `readable` is only on the `id` field (`bad_readable`).
10. **Unique.** The check `unique` says that no two records have the same value in this field. It is allowed on primitive, reference and enum types (`bad_unique`). `unique(a,b)` after the last field says that no two records have the same values in all the listed fields together. It names two fields or more, each once, each a field of the line of primitive, reference or enum type, and not derived (`bad_unique`, `bad_derived`). The same set of fields is not unique twice, and is not the key (`duplicate_unique`).
11. **Default.** `= v` gives the default value. It is the last mark of a field. The value must fit the type: an enum value for an enum, `true` or `false` for `bool`, a whole number for `int`, a number for `decimal`, a quoted string for the other primitives; a number is inside the bounds. References and collections have no default (`bad_default`).
12. **Derived.** A `/` before the field name marks a derived field: its value is computed from other data and never stored. The type gives the cardinality: `Material` for exactly one, `Material?` for none or one, `set[StockLocation]` for many. A derived field has no default and no `unique`, and it is not in the key or in `unique(...)` (`bad_derived`). It has a field meaning that says where its value comes from (`derived_without_meaning`, section 6.2).
13. **Order matters.** The order of modules, of entities in a module and of fields in an entity is part of the model.

### 4.3 Canonical form

A model file must be in canonical form. The validator rejects any other spelling (`non_canonical`). Canonical form means:

- one space after `:` and after each `,` between items; one space between a field name and its type; no space inside a type, a `key(...)` or a `unique(...)`;
- the identity first, then the fields, then the `unique(...)` items;
- the marks of a field in this order: type, `?`, `in u`, the bounds (lower first), the named checks in alphabetical order (`unique` and `readable` among them), `= v`;
- numbers with no `+`, no leading zero, no zero at the end after a decimal point, no point without digits after it, and no `-0`: `1.5`, not `1.50`;
- parentheses only around an enum that is the element of a list, and around the value of a one-value enum `(a)`;
- no empty lines, no comments, no spaces at the end of a line.

One model has exactly one text, so two tools or two agents that write the same model produce the same bytes.

The parser itself accepts more: extra spaces, needless parentheses, marks in another order, a number such as `1.50`. `tools/normalize_amx2_text.py` uses this to turn loosely written lines into canonical form. It repairs only slips that cannot change the meaning: extra spaces, needless parentheses, a colon after a field name, marks in another order, numbers, a missing `id id` field (it adds it, unless the line has `key(...)` or `value`), an identity item that is not in first place (it moves it) and `unique(...)` items before a field (it moves them to the end). It prints every repair. It stops on anything else, with the line and column.

### 4.4 Examples

```examples
accept type: (a|b)[]
accept type: (half_up)
accept type: (half_up)[]
accept type: |text
accept type: map[text,a|b]
reject type malformed_collection: a|b[]
reject type unknown_primitive: half_up
reject type non_canonical: (text)
reject type non_canonical: set[(a|b)]
accept field: thickness_mm decimal? in mm > 0
accept field: min_temperature_c decimal? in °C >= -273.15
accept field: amount_per_hour decimal in currency/h >= 0
accept field: open_area_pct decimal? in % >= 0 < 100
accept field: code text nonempty unique
accept field: net_total decimal >= 0 currency_scale
accept field: revision int >= 1 = 1
accept field: /locations set[StockLocation]
accept field: weights decimal[] in kg > 0
reject field bad_unit: name text in mm
reject field bad_unit: width decimal in 3mm
reject field bad_bound: count int > 1.5
reject field bad_bound: share decimal > 5 < 5
reject field bad_bound: share decimal >= 0 >= 1
reject field bad_bound: name text > 0
reject field bad_bound: share decimal >=0
reject field duplicate_check: code text nonempty nonempty
reject field bad_default: revision int >= 1 = 0
reject field bad_derived: /material Material = x
reject field bad_derived: /code text unique
reject field syntax_error: name text = "a" nonempty
reject field syntax_error: name text nonempty?
reject field non_canonical: code text unique nonempty
reject field non_canonical: width decimal > 0 in mm
reject field non_canonical: share decimal <= 1 >= 0
reject field non_canonical: share decimal >= 0.50
accept entity: Party: id id, code text nonempty unique, name text nonempty
accept entity: IssueCode: id id readable
accept entity: DocumentSeriesCounter: key(series,period), series DocumentSeries, period text nonempty, last_number int >= 0
accept entity: AddressSnapshot: value, label text, city text, country text iso_3166_1
accept entity: PartyRole: id id, party Party, role customer|supplier, unique(party,role)
accept entity: Holder: id id, unique (a|b)[]
reject entity missing_id_field: Party: code text, name text
reject entity bad_id_field: Party: id id unique, name text
reject entity bad_id_field: Party: id text, name text
reject entity bad_readable: Party: id id, code text readable
reject entity bad_key: Counter: key(series,missing), series Series
reject entity bad_key: Counter: key(series), series Series?
reject entity bad_key: Counter: key(series), id id, series Series
reject entity bad_key: Counter: key(series), /series Series
reject entity bad_value_entity: Snapshot: value, code text unique
reject entity bad_value_entity: Snapshot: value, code text, unique(code,code)
reject entity bad_unique: Role: id id, party Party, unique(party)
reject entity bad_unique: Role: id id, party Party, unique(party,other)
reject entity bad_unique: Role: id id, party Party, tags text[], unique(party,tags)
reject entity duplicate_unique: Role: id id, party Party, role text, unique(party,role), unique(role,party)
reject entity duplicate_unique: Counter: key(a,b), a text, b text, unique(b,a)
reject entity bad_derived: Unit: id id, /material Material, code text, unique(material,code)
reject entity syntax_error: Role: id id, unique(party,role), party Party, role text
reject entity syntax_error: Role: id id, value, party Party
reject entity non_canonical: Role: id id,  party Party
accept structure: $m<LF>A: id id, b B<LF>B: value, name text<LF>
reject structure bad_value_entity: $m<LF>A: value, b B<LF>B: id id<LF>
reject structure value_cycle: $m<LF>A: value, b B<LF>B: value, a A?<LF>
reject structure unknown_reference: $m<LF>A: id id, b B<LF>
reject structure entity_outside_module: A: id id<LF>
reject structure duplicate_entity: $m<LF>A: id id<LF>A: id id<LF>
```

## 5. Index (`index.txt`)

```
index-file   = [ index-header ] { entity-name SP module-name LF } ;
index-header = "AMX/2 index" LF "%catalog=" word LF "%version=" word LF "%status=" word LF ;
module-name  = name ;
word         = non-space-character { non-space-character } ;
```

Example of a registered model:

```
AMX/2 index
%catalog=example.trade
%version=1.0
%status=proposal
Organization partners
PostalAddress partners
...
```

An unregistered model has no header lines; its index starts with the first entity line. The lines are in model order: all entities of the first module, then all of the second, and so on. The order of entities inside a module is the order in the module file. The index must agree exactly with the module files: the validator rejects an index line for an entity that no module file defines (`index_missing_entity`), an entity that the index does not list (`entity_not_in_index`), an entity listed twice (`duplicate_index_entry`), a module in two blocks (`index_module_split`) and another order (`index_order_mismatch`). `tools/rebuild_index.py` rewrites the index from the module files and keeps its header, or its lack of one.

```examples
accept index: AMX/2 index<LF>%catalog=c<LF>%version=1<LF>%status=proposal<LF>Party partners<LF>
accept index: Party partners<LF>Contact partners<LF>
reject index syntax_error: Party  partners<LF>
reject index bad_header: AMX/2 index<LF>%version=1<LF>Party partners<LF>
```

## 6. Meaning layers

### 6.1 Entity meanings (`meaning.tsv`)

One short factual English phrase per entity, with a review state. The meaning layer never changes the structure, and the structure files never hold descriptions. The file is required and holds exactly one phrase for every entity of the model. It has one of two forms; the first line tells which.

```
entity-meaning-file = base-meaning-file | extended-meaning-file ;
base-meaning-file   = "entity" TAB "review" TAB "meaning" LF { entity-name TAB review TAB cell LF } ;
extended-meaning-file = { entity-name TAB cell TAB review LF } ;
review              = "unreviewed" | "reviewed" ;
cell                = cell-start [ { cell-character } cell-start ] ;
cell-start          = (* any character except TAB, LF, CR and space *) ;
cell-character      = (* any character except TAB, LF and CR *) ;
```

There are two forms, and the first line tells which. The base form has a header line, then entity, review state, phrase. The extended form has no header line, then entity, phrase, review state; it has the same column order as the field meaning files. The validator rejects a phrase for an entity that does not exist (`meaning_unknown_entity`), an entity with no phrase (`meaning_missing_entity`), a second phrase for the same entity (`duplicate_meaning`), another review state (`bad_review_state`) and a missing file (`missing_file`). A new entity therefore needs a phrase, marked `unreviewed`, before the model is valid again.

**All tab-separated files** (this section and section 8) follow the same rules. A line has exactly the cells of its grammar, separated by single tabs (`syntax_error`). A cell has no space at its start or end (`non_canonical`) and is not empty, except where a grammar allows it. A cell never holds a tab or a line break, and there is no escape sequence: a backslash is an ordinary character. A text that needs two lines is written as two sentences on one line.

```examples
accept entity_meaning: Party<TAB>A person or an organization.<TAB>unreviewed<LF>
accept entity_meaning: entity<TAB>review<TAB>meaning<LF>Party<TAB>reviewed<TAB>A person or an organization.<LF>
reject entity_meaning bad_review_state: Party<TAB>A person or an organization.<TAB>accepted<LF>
reject entity_meaning syntax_error: Party<TAB>A person or an organization.<LF>
reject entity_meaning non_canonical: Party<TAB>A person or an organization. <TAB>unreviewed<LF>
reject entity_meaning bad_header: entity<TAB>meaning<TAB>review<LF>Party<TAB>A person.<TAB>unreviewed<LF>
```

### 6.2 Field meanings (`meaning/<module>.tsv`, `meaning/shared.tsv`)

```
field-meaning-file = { field-key TAB cell TAB review LF } ;
field-key          = entity-name "." field-name | "*." field-name ;
```

A field has a line only when the sentence adds information. The key of a derived field is written without the slash: `StockUnit.material`. The file `meaning/<module>.tsv` holds the fields of the entities of that module. A meaning that is the same for a field name in every entity is written once in `meaning/shared.tsv`, with `*` in place of the entity: `*.active`. That file holds only such lines. A line for a specific field takes the place of the shared line for that field.

The validator rejects a key that names no field (`field_meaning_unknown_field`), a line in the file of another module or a file named after no module (`field_meaning_wrong_module`), a key written twice (`duplicate_meaning`) and another review state (`bad_review_state`). Every derived field needs its own line (`derived_without_meaning`): the sentence says where the value comes from.

```examples
accept field_meaning: StockUnit.material<TAB>The material of its format.<TAB>unreviewed<LF>
accept field_meaning: *.active<TAB>False keeps the record for history.<TAB>unreviewed<LF>
reject field_meaning syntax_error: StockUnit/material<TAB>The material of its format.<TAB>unreviewed<LF>
reject field_meaning bad_review_state: StockUnit.material<TAB>The material of its format.<TAB>maybe<LF>
```

## 7. Provenance and identity (`provenance.txt`)

```
provenance-file = "AMX/2 provenance" LF "%last_uid=" uid LF { provenance-line LF } ;
provenance-line = uid SP entity-name | uid " - retired:" name ;
uid             = "E" digit digit digit digit { digit } ;
```

```
AMX/2 provenance
%last_uid=E0014
E0001 Organization
E0002 PostalAddress
...
```

Only a registered model has this file (section 3). Each line after the header is `identifier EntityName`, or `identifier - retired:LastName` for a retired identifier. The file has one line for every identifier that was ever assigned, in ascending order.

The identifier is the permanent identity of the entity. It is the letter `E` and a number with at least four digits: `E0001`, `E0290`, `E10000`.

### 7.1 How identifiers are assigned

1. An entity gets its identifier once, when it is created. The identifier is the next number after `%last_uid`, and `%last_uid` moves up to it. `tools/register_new_entities.py` does this for every entity that has no provenance line.
2. `%last_uid` is the highest identifier that was ever assigned. It never goes down.
3. The identifier is stored only in this file. It does not depend on the name, the module or the position of the entity, and nothing computes it from them.
4. When an entity is deleted, its line stays in the file as a retired line: `E0123 - retired:OldName`. The identifier is never assigned again. `tools/retire_entity.py` writes the retired line.
5. When a model is registered for the first time, its entities get `E0001` onwards once, in their order in the model.

So an entity that is deleted and later created again with the same name gets a new identifier. The old one stays retired.

| Change | What to do | Identifier |
|---|---|---|
| Reorder entities, or move one to another module | Move the line; run `tools/rebuild_index.py` | Unchanged; the provenance line is not touched |
| Rename an entity | Change the name in the module files (definition and every reference), in the index, in the meaning layers, in the rules, scopes and catalogs, and in the provenance line | Unchanged |
| Add an entity | Add its line to a module file and its phrase to the meaning layer; run `tools/rebuild_index.py`, then `tools/register_new_entities.py` | The next number |
| Delete an entity | Remove it from the module file and the meaning layers; run `tools/rebuild_index.py`, then `tools/retire_entity.py Name` | Retired; never assigned again |
| Create an entity with the name of a deleted one | The same steps as for a new entity | A new number; the old one stays retired |
| Split an entity in two | The entity that keeps the main role keeps its line; the other one is a new entity | One kept, one new |

A rename and "delete, then create" look alike in the module files. The difference is what you do in this file: change the name on the line (same entity, same identifier), or retire the line and register a new one (another entity).

### 7.2 What the validator checks

The validator rejects a model when:

- two lines have the same identifier (`duplicate_uid`), or one entity has two identifiers (`duplicate_provenance_entry`);
- an identifier is on a retired line and also on the line of an entity (`retired_uid_reused`);
- a number up to `%last_uid` has no line, so a line was deleted (`uid_missing`), or an identifier is higher than `%last_uid` (`uid_beyond_counter`);
- an entity of the model has no line (`provenance_missing_entity`), or a line names an entity that the model does not define (`provenance_unknown_entity`);
- the lines are not in ascending order (`non_canonical`), or a line or the header is malformed (`syntax_error`, `bad_header`).

One file alone cannot show two changes: a retired line that was rewritten as the line of a new entity, and lines cut off the end together with a lower `%last_uid`. To catch them, compare with an earlier version of the file, for example the last committed one:

```
python3 tools/validate_model.py --previous provenance-of-the-last-release.txt
```

This also rejects an identifier of the earlier file that is gone (`uid_removed`), a retired identifier that is active again (`retired_uid_reused`) and a counter that went down (`uid_counter_lowered`).

When two people add entities on two branches at the same time, both get the same next number. The merge then shows a conflict in this file (both changed the `%last_uid` line), and the validator rejects the duplicate. To repair it, delete the new lines of one branch and run `tools/register_new_entities.py` again.

## 8. Rules, decisions, named checks and basis

### 8.1 Predicate rules (`rules.proposal.txt`)

```
rules-file = "AMX/2 rules" LF "%status=proposal" LF "%for=" word LF [ "%carried_from=" word LF ] { rule-line LF } ;
rule-line  = rule-name ": " predicate "(" argument { ", " argument } ")" ;
rule-name  = ascii-letter { ascii-letter | digit | "_" } ;
predicate  = "unique" | "positive" | "nonnegative" | "same" | "not_before" ;
argument   = entity-name | field-name | path ;
path       = entity-name "." field-name { "." field-name } ;
```

```
AMX/2 rules
%status=proposal
%for=example.trade@1.0
R001: unique(QuoteRevision, quote, revision)
R002: positive(QuoteRevision.revision)
R005: same(SalesOrder.customer, SalesOrder.quote.customer)
R006: not_before(Invoice.issued_at, Invoice.order.ordered_at)
```

A rule line is `RuleId: predicate(arguments)`. There are five predicates:

| Predicate | Arguments | Type check |
|---|---|---|
| `unique(Entity, field, ...)` | an entity and one or more of its fields | the entity and the fields exist |
| `positive(path)`, `nonnegative(path)` | one path | the path ends in `int`, `decimal` or `quantity` |
| `same(path, path)` | two paths that start at the same entity | both paths end in the same type |
| `not_before(path, path)` | two paths that start at the same entity | both end in `instant`, or both in `local_date` |

A path is `Entity.field.field...`. Every step except the last must be a reference field. The `id` field is a field like any other: `unique(Quote, id)` is valid. `%for` must name the catalogue and version of the model. The optional `%carried_from` line names the version that the rules were first written for. Every entity, field and path of a rule must resolve in the model; a rule that does not is an error, so a change of the model that breaks a rule is rejected. The type check looks at the model only, never at real data.

### 8.2 Prose rules (`rules/<module>.tsv`)

```
rule-file  = { rule-id TAB scope TAB cell TAB cell LF } ;          (* identifier, scope, title, text *)
rule-id    = lowercase-letter { lowercase-letter | digit | "_" } ;
scope      = scope-name { ", " scope-name } ;
scope-name = entity-name [ "." field-name ] ;
```

A prose rule is a rule that a tool cannot check, written as an English title and text. The scope lists the entities and fields that the rule constrains, so that a tool can give an agent "the rules that touch `Address`" without a text search. A scope name is an entity, `Entity.field`, a catalog record type or `RecordType.column` (`scope_unknown_name`); the scope is not empty (`scope_empty`). The rule is in the file of the module of the first entity of its scope (`rule_wrong_module`). Identifiers are unique in all rule files (`duplicate_rule`) and are lowercase words (`bad_rule_id`).

```examples
accept rules: party_role_unique<TAB>PartyRole, Party.code<TAB>Party roles<TAB>A party and role pair is unique.<LF>
reject rules bad_rule_id: PartyRoleUnique<TAB>PartyRole<TAB>Party roles<TAB>A party and role pair is unique.<LF>
reject rules syntax_error: party_role_unique<TAB><TAB>Party roles<TAB>A party and role pair is unique.<LF>
reject rules non_canonical: party_role_unique<TAB>PartyRole,Party<TAB>Party roles<TAB>A party and role pair is unique.<LF>
reject rules syntax_error: party_role_unique<TAB>party_role<TAB>Party roles<TAB>A party and role pair is unique.<LF>
```

### 8.3 Decisions (`decisions.tsv`)

```
decision-file = { decision-id TAB status TAB [ scope ] TAB cell LF } ;    (* identifier, status, scope, text *)
decision-id   = "D" digit digit digit ;
status        = "agreed" | "proposed" ;
```

The decisions are in ascending order of identifier (`decision_order`), each once (`duplicate_decision`). The identifier is `D` and three digits (`bad_decision_id`); the status is `agreed` or `proposed` (`bad_decision_status`). The scope can be empty; its names must exist (`scope_unknown_name`). A name of the model in the text is written in its AMX/2 form (`Contact.party`), so that a search finds it.

```examples
accept decisions: D001<TAB>agreed<TAB><TAB>The model is built in increments.<LF>
accept decisions: D003<TAB>proposed<TAB>Material, StockUnit<TAB>Separate specification and stock.<LF>
reject decisions bad_decision_id: D1<TAB>agreed<TAB><TAB>The model is built in increments.<LF>
reject decisions bad_decision_status: D001<TAB>approved<TAB><TAB>The model is built in increments.<LF>
reject decisions syntax_error: D001<TAB>agreed<TAB><TAB><LF>
```

### 8.4 Named checks (`checks.tsv`)

```
checks-file = { check-name TAB cell LF } ;          (* name, definition *)
```

Each line defines one named check (`duplicate_check_definition`). The name is a lowercase word and is not `in` (`bad_check_name`). Every named check that a field or catalog column uses, other than `unique`, must be defined here (`unknown_check`). A model without `checks.tsv` can use only `unique`. When the file exists it also defines `readable` if a field uses it. A defined check that nothing uses gives a warning (`unused_check`).

```examples
accept checks: nonempty<TAB>The text has at least one character that is not white space.<LF>
reject checks bad_check_name: NonEmpty<TAB>The text has at least one character that is not white space.<LF>
reject checks syntax_error: nonempty<LF>
```

### 8.5 Basis (`basis.tsv`)

```
basis-file = { entity-name "." field-name TAB basis LF } ;
basis      = lowercase-letter { lowercase-letter | digit | "_" } ;
```

One line for each field whose design is not the model's own, with a word that says where it comes from, such as `adapted_standard`. The model chooses its words; a word is lowercase snake_case. A field with no line is of the model's own design. The field must exist (`basis_unknown_field`), once (`duplicate_basis`), with a well-formed word (`bad_basis`).

```examples
accept basis: Material.thickness_mm<TAB>adapted_standard<LF>
reject basis bad_basis: Material.thickness_mm<TAB>Adapted standard<LF>
```

## 9. Catalog data files

A catalog holds fixed records: units, price policies, product options. It is one file `catalogs/<catalog>.amx2` with tables, and optionally a file `catalogs/<catalog>.text.amx2` with their names and descriptions. A text file has a data file with the same name (`catalog_bad_file`).

### 9.1 Grammar

```
catalog-file  = "$" catalog-name LF table { table } ;            (* catalog-name is the file name without .amx2 or .text.amx2 *)
table         = header LF record-line LF { record-line LF } ;
header        = "@" entity-name ": " column { ", " column } ;
column        = column-name [ " = " constant ]                     (* no type: a field of the entity, or a local name *)
              | column-def [ " = " constant ] ;                    (* a typed column of a catalog record type *)
column-def    = (* a field of section 4.1 with no "= default" *) ;
column-name   = name ;
constant      = bare-constant | quoted ;
bare-constant = constant-character { constant-character } ;       (* no white space, comma, double quote, ( ) [ ] *)
record-line   = cell-value { ", " cell-value } ;
cell-value    = "-" | bare-value | quoted ;
bare-value    = (* one or more characters, no comma and no double quote, no space at the start or end, not "-" alone *) ;
quoted        = '"' { (* any character except a double quote *) | '""' } '"' ;
template      = "{" name "}" ;                                     (* inside a constant or a value *)
```

A record line has one value for every column without `=`, in the order of the header (`catalog_value_count`). A table has at least one record (`catalog_empty_table`).

### 9.2 Two kinds of table

- **A table of an entity.** The name after `@` is an entity of the model. Each column is a field of the entity, written without a type: the type comes from the entity (`catalog_bad_header` for a typed column). A derived field and an embedded value are not columns (`catalog_bad_header`); a value entity has no table. A field that is not in the header takes its default, or has no value. Several tables of the same entity are allowed (one per product, for example); their records add up.
- **A table of a catalog record type.** The name is not an entity: the header declares a catalog record type, and each column has a type, in the field syntax of section 4.1 (`id id readable`, `units Unit[]`, `factor decimal?`, `min_count int >= 0`). A column written `id` without a type, as in `id = {contract}:{code}`, is the identifier, of type `id readable`. A record type is declared once; another table of it repeats the same columns (`catalog_column_conflict`). A record type exists only in the catalogs: a module file cannot refer to it, but catalog columns and scopes can.

In both kinds, `name = v` gives every record the value `v`, and the line has no value for that column. With a type, as in `required bool = true`, it is still a value for every record, not a default. A column without a type that is not a field of the entity (or, in a record type, any column without a type other than `id`) is a **local name**: it gives a value for use in `{name}` only, and it is not part of the record. A local name that no `{name}` uses is an error (`catalog_unused_local`), because it is most likely a misspelled field.

### 9.3 Values

A value is read by the type of its column. The same text means different things in different columns: `a|b` is a list in a column of type `text[]`, and the text `a|b` in a column of type `text`.

| Type of the column | Value | Example |
|---|---|---|
| any | `-` is no value | `-` |
| `text`, `json` | the text, as written | `cost * (1 + markup)` |
| `int` | a whole number with no `+` and no leading zero | `-3`, `0`, `120` |
| `decimal` | a number in the canonical form of section 4.3 | `0.001`, `-273.15` |
| `bool` | `true` or `false` | `true` |
| `id` without `readable` | a generated identifier: a UUID in lowercase | `0c39f31e-0039-55d5-9855-9c00558a12cf` |
| `id readable` | a readable code: no white space and no `\|` | `poster@1`, `°C` |
| `instant`, `local_date`, `duration`, `uri`, `hash`, `quantity` | ISO 8601 instant with offset; `YYYY-MM-DD`; ISO 8601 duration; a URI with a scheme; lowercase hexadecimal digits; a number, one space and a unit | `2026-11-30T15:30:00Z`, `PT30M` |
| an enum | one of its values | `machine` |
| a reference | the identifier of a record of the target (its `id`) | `poster@1` |
| `T[]`, `set[T]` | `[]` for an empty list, or items separated by single bars; an item is not empty and holds no `\|`; a set holds no item twice | `metre\|meter`, `[]` |
| `map[K,V]` | `{}` for an empty map, or `k=v` pairs separated by single bars; a key holds no `=` | `finish=matte\|size=a3`, `{}` |
| `oneof[A,B]` | a value of any one of the types | |

A value that does not fit its column is an error (`catalog_bad_value`). So is a value outside the bounds of its column, and a value that fails a named check the tools know (`nonempty`, `iso_3166_1` two capital letters, `iso_4217` three capital letters, `bcp_47`, `iana_time_zone`, `iana_media_type`). `currency_scale` depends on the currency of a document, so it cannot be checked on a catalog value alone; the tools do not check it there.

**Quotes.** A value is written bare unless it is empty, holds a comma or a double quote, starts or ends with a space, or is the text `-` itself; then it is in double quotes, and a double quote inside is written twice. There is no other escape. So `""` is the empty text, `"-"` is the text `-`, and `-` is no value. A header constant is bare unless it holds white space, a comma, a double quote, a bracket or a parenthesis.

**`{name}`.** In a constant or a value, `{name}` stands for the value of the column or local name `name` of the same record. The replacement is repeated until no `{name}` is left, so constants can build on each other: `option = {product}:{code}` and `id = {option}:{value}`. The order of the columns does not matter. A `{name}` that names no column of the header, that stands for a column with no value, or a chain of names that comes back to itself is an error (`catalog_template`). `{}` is not a template: it is the empty map, or the text `{}` in a text column. A literal `{word}` cannot be written in catalog data. The value is checked against its type after the replacement.

**Records.** A record of an entity table has every field of the entity: the value of its column, its default when the header has no column for it, or no value. A required field with no value is an error (`catalog_missing_value`); so is a required column of a record type. Two records of a type with the same identifier (or the same key) are an error (`catalog_duplicate_record`), and so are two records with the same value in a `unique` column or the same values in a `unique(...)` combination (`catalog_duplicate_value`). A reference finds a record of its target with that identifier in any catalog file (`catalog_unresolved_reference`); a target whose records have no `id` (an entity with `key(...)`, or a record type without an `id` column) cannot be referenced.

### 9.4 Text files

A text file `<catalog>.text.amx2` holds the names and descriptions of the records of the data file. It has the same syntax. Its tables are of three kinds:

1. **A table of an entity.** The first column, without a type, is the key that finds the record of the data tables: `id`, or a single unique field (`code`). The other columns are fields of the entity, without a type.
2. **A table of a record type of the data file.** The first column, without a type, is its key: `id` or a unique column. The other columns are new prose columns of the record type, with a type (`name text`). A column that the data table already has is an error (`catalog_column_conflict`).
3. **A table of a new record type**, which only the text file has (a glossary, say). Every column has a type; the first one is `id id readable` or a unique column.

The values of a record in the text file join the record with the same key in the data tables. A key that no data record has is an error (`catalog_text_unknown_record`). A value for a field that the data record already has is an error (`catalog_column_conflict`). After the join, a record must have every required field (`catalog_missing_value`).

### 9.5 Examples

```examples
accept catalog: $unit_catalog<LF>@Unit: id id readable, factor decimal?, aliases text[]<LF>m, 1, []<LF>m2, 1, square_metre|sqm<LF>
accept catalog: $c<LF>@T: id id readable, note text<LF>a, "Paper, film or board."<LF>b, ""<LF>c, "-"<LF>
accept catalog: $c<LF>@Step: product = poster@1, id = {product}:step:{code}, position, code<LF>1, check<LF>
accept catalog: $c<LF>@T: id id readable, note text = "Check before use, always."<LF>a<LF>
reject catalog non_canonical: $c<LF>@T: id id readable, note text<LF>a, "Price before tax."<LF>
reject catalog non_canonical: $c<LF>@T: id id readable,note text<LF>a, b<LF>
reject catalog catalog_value_count: $c<LF>@T: id id readable, note text<LF>a<LF>
reject catalog syntax_error: $c<LF>@T: id id readable, note text<LF>a, "not closed<LF>
reject catalog syntax_error: $c<LF>@T: id id readable, note text<LF>a, , b<LF>
reject catalog syntax_error: $c<LF>a, b<LF>
reject catalog catalog_empty_table: $c<LF>@T: id id readable<LF>
reject catalog catalog_bad_file: c<LF>@T: id id readable<LF>a<LF>
reject catalog syntax_error: $c<LF>@T: id id readable, note text = a b<LF>a<LF>
```

The checks against the model (types, references, required fields, text joins) need a model folder. The unit tests run them on small folders and on changes to a copy of `examples/shop/`. Some of them:

| Change to `examples/shop/` | Error |
|---|---|
| `mm, length, 0.001x, mm, []` in the table `@Unit` (`factor decimal?`) | `catalog_bad_value` |
| `Roll printer, painter, 1600` (`kind printer\|cutter\|laminator`) | `catalog_bad_value` |
| `EUR-line-half-up@1, Eur, 2, ...` (`currency text iso_4217`) | `catalog_bad_value` |
| `EUR-line-half-up@1, EUR, 9, ...` (`money_scale int >= 0 <= 6`) | `catalog_bad_value` |
| `area, m3` in `@UnitDimension` (`base_unit Unit`), with no `Unit` record `m3` | `catalog_unresolved_reference` |
| `material, 1, -, 1` in `@PriceBreak` (`min_quantity int >= 1` is required) | `catalog_missing_value` |
| a second `poster, poster@1` in `@Keyword` (`word text unique`) | `catalog_duplicate_value` |
| `id = {product}:{cod}` in a `@ProductOption` header | `catalog_template` |
| `@Product: id, code = {id}, material int, unit = piece` (a type in an entity table) | `catalog_bad_header` |
| `mmm, millimetre` in `@Unit` of the text file | `catalog_text_unknown_record` |
| `@Material: id, width_mm, manufacturer` in the text file (`width_mm` is in the data table) | `catalog_column_conflict` |
| `max_width decimal in furlong > 0` in a header | `unknown_unit` |

## 10. Context slices

A context slice is the smallest AMX/2 text that is complete in itself for some entities. `tools/extract_context.py` makes it.

- In full: the entities asked for; the entities they reference, up to `--depth` steps (default 1); with `--referrers N` the entities that reference the ones asked for, up to N steps back; and every value entity that a full line embeds, at any depth, because an embedded value is part of the structure of the line that embeds it.
- As stub lines `Name: ...`: every other entity that a full line refers to.

So every name used in a slice is defined in the slice, in full or as a stub, under its own `$module` line. A slice passes `tools/validate_model.py --text`. Stub lines are allowed only in slices; in a model folder they are an error (`stub_not_allowed`). The line `Name: id id` is a real entity that has only its `id`; it is not a stub.

After the structure a slice can carry, for the entities in full: their entity and field meanings (`--meaning`), the prose rules whose scope names them and the predicate rules that name them (`--rules`), the decisions whose scope names them (`--decisions`), and their catalog tables (`--catalogs`). With `--legend` the slice starts with only the legend lines it needs (section 1.4).

## 11. Base and extended notation

The extended notation is a superset of the base notation. Every text that is valid under the base notation is valid under the extended one and means the same. A model uses the extension as soon as one of its lines uses `key(...)`, `value`, `unique(...)`, `in u`, a bound, a named check, a derived field, `(a)` or `readable`, or as soon as the folder has catalogs or prose files. A reader of such a model gets the extended legend; a reader of catalog data also gets the data legend.

## 12. Decisions, resolved ambiguities and limits

### 12.1 Decisions of the base notation

Each decision names what was chosen, why, and what was rejected.

1. **How to tell an enum from a type: the `|` decides.** Words joined by `|` are values. A single word is a type. This needs no extra mark on any enum. Rejected: a wrapper such as `e(a|b|c)` (costs tokens on every enum); quotes around values that look like types (two spellings for the same thing, and the writer must know the primitive list); forbidding values such as `text` or `json` (would restrict models). The rule is in the legend with the example `json|pdf|text`.
2. **Enum with one value: `|a`.** A single bare word must stay a type, so a one-value enum needs a mark. A leading bar keeps "the bar makes the enum". It is the form TypeScript allows for a one-member union. Rejected: `a|` (looks like a line that was cut), `enum(a)` (a second enum syntax). The extension adds `(a)`; see section 12.2, point 7.
3. **List of enum values: `(a|b)[]`.** Without parentheses `a|b[]` has two readings. Parentheses are the usual way to group, and readers know the form from TypeScript. Rejected: `list[a|b]` (a second list syntax next to `T[]`).
4. **An enum inside a set, map or alternatives needs no parentheses**: `set[json|pdf|text]`, `map[text,a|b]`. The brackets already limit it.
5. **`oneof[A,B]` for alternatives.** It is rare, so a self-explaining word is worth more than a short sign. `A|B` cannot be used because `|` belongs to enums.
6. **Nested collections** follow from the grammar and need no special form: `text[][]`, `set[a|b][]`, `map[text,Quote[]]`.
7. **The `id` field is written.** Every entity line with an identifier starts with `id id`. When the field is left out to save tokens, readers count and list fields wrongly, and a legend sentence strong enough to repair reading makes writers add the field. Writing the field removes both problems at the cost of about three tokens per entity. Rejected: an unwritten field explained by the legend.
8. **Permanent identity: a number assigned at creation, kept in `provenance.txt`, never used again.** It survives reordering, moving and renaming because it depends on none of them. A deleted entity keeps its line as retired, so an entity that is created again with the same name gets a new identifier. Rejected: a hash of the first name (a deleted and recreated entity would get the same identifier again); the name itself (does not survive a rename); a random identifier (cannot be reproduced by a script); writing the identifier in the structure files (costs tokens for every reader). The cost of numbers: two branches that add entities at the same time get the same number; section 7.2 says how the merge shows it and how to repair it.
9. **Index: one line per entity, `Name module`.** A search for `^Quote ` gives the module. Rejected: one line per module with all its entities (cheaper, but a search for one entity returns a very long line). Section 12.3 notes the cost at large sizes.
10. **Model name, version and status are in the index header** of a registered model. A reader of the index learns which model and version it is.
11. **No comments and no empty lines in structure files.** Descriptions belong to the meaning layers. One canonical text per model makes diffs and merges exact.
12. **Stub lines `Name: ...` for slices.** A slice must define every name it uses, or it could not be validated on its own. The three dots say that fields are left out; a bare `Name:` would say that the entity has no fields.
13. **Meaning layer as a table with a review column.** The reviewer changes one word per line to accept a phrase. Tools can drop the column when they send phrases to a reader.
14. **The legend limits are measured in o200k_base.** Other tokenizers count more or fewer tokens for the same text; the limits do not change with them.
15. **Rules are typed predicates.** `rules.proposal.txt` holds rules of five predicates that a tool can type-check against the model; everything else is a prose rule.
16. **All layers must stay in sync.** The index, the meaning layers and the provenance file must each hold exactly the entities of the module files, and every rule must resolve. A layer that is behind is an error, not a warning, so a change cannot be finished in the structure and forgotten elsewhere. Optional files are checked when they are there.

### 12.2 Resolved ambiguities of the extension

Each point gives the choice and the reason.

1. **Order of the marks after a type.** Type, `?`, `in u`, bounds, named checks, `= v`. Reason: one fixed order gives one canonical text, and it reads from the type outwards.
2. **Order of the named checks.** Alphabetical, with `unique` and `readable` among them: `nonempty unique`. Reason: alphabetical order needs no ranking table.
3. **Place of `?`.** Directly after the type, before any mark: `decimal? in mm > 0`. Reason: the base rule 6.
4. **Bounds.** At most one lower and one upper bound, lower first, a space between the operator and the number. Numbers can be negative and decimal (`>= -273.15`), never with `+`, an exponent, a leading zero or a zero at the end after the point. On an `int` a bound is whole; the bounds leave at least one value; a default is inside them; on a list a bound holds for each item. Reason: one spelling per number keeps one text per model.
5. **Units with `/`, `%` and other signs.** A unit is one token after `in`: it starts with a letter, `_`, `%` or `°` and goes on with letters, digits, `_`, `/`, `%` or `°`. So `currency/h`, `g/m2`, `%` and `°C` are units, and a unit can never be read as a bound, a check or a default. It must be an identifier of the `Unit` record type, not an alias (`m²` can be an alias of `m2`). Reason: aliases would give two spellings of one unit.
6. **`readable` is a named check, not a keyword.** It is written like a check after `id id` and is defined in `checks.tsv`, but its meaning is fixed and it is allowed only on the `id` field. It implies `nonempty`. Reason: this needs no new syntax.
7. **A one-value enum, a reference and a primitive.** `(half_up)` is a one-value enum when the word starts with a lowercase letter or `_` and is not a primitive or `set`, `map`, `oneof`. `(text)` is the primitive `text` in needless parentheses, and `(Quote)` is a reference in needless parentheses; both are non-canonical. A value that `(a)` cannot hold is written `|a`. The base spelling `|a` stays valid for every value with the same meaning, so that texts written under the base notation stay valid; the validator gives a warning where `(a)` could be used. Reason: a bare word must stay a type.
8. **A field named `key`, `unique` or `value`.** `key(` and `unique(` with no space before the parenthesis are the identity and the constraint. `unique (a|b)[]` is a field named `unique`. `value` alone is the identity; a field named `value` always has a type (`value text`). Reason: these are ordinary field names in many models.
9. **Values are read by the type of their column.** `a|b` is a list only in a list or set column, `k=v|k=v` a map only in a map column, `[]` and `{}` empty only there. In a `text` column they are text. Reason: a description can hold `|` or `=` without an escape; a one-item list `a` and the text `a` look the same, so only the column can decide. A text field that holds a list or a map is better typed as a list or a map.
10. **No value, empty text and `-`.** `-` is no value in every column. The empty text is `""`, the text `-` is `"-"`.
11. **Quotes.** A value is quoted only when it must be: empty, holding a comma or a double quote, starting or ending with a space, or the text `-`. Inside quotes a double quote is written twice; there is no backslash escape. A header constant is quoted when it holds white space, a comma, a double quote, a bracket or a parenthesis. Reason: one spelling per value.
12. **Commas.** Values are separated by a comma and one space. A comma inside a value needs quotes. Items of a list and entries of a map cannot hold `|`; a map key cannot hold `=`.
13. **How `{b}` expands.** In constants and values, repeatedly, until nothing is left; in any column order; before the type check. Unknown names, names without a value and cycles are errors. `{}` is never a template. Reason: identifiers are often built in several steps (`option = {product}:{code}`, then `id = {option}:{value}`).
14. **Columns without a type.** In an entity table: a field, or a local name. In a record-type table: `id` is the identifier, of type `id readable`; any other is a local name. A local name must be used by some `{name}`. Reason: a local name that nothing uses is a typing mistake.
15. **`= v` in a typed header column** (`required bool = true`) gives every record that value; it is not a default. Reason: a header constant means the same in every table.
16. **The first column of a text table** is the key of the record, written without a type: `id` or a single unique column. A text table of a name that the data file does not declare declares a text-only record type, with typed columns.
17. **Required fields of catalog records** are checked after the data and text tables are joined; a field outside the header takes its default. Reason: names usually live in the text file and codes in the data file.
18. **Identifier values.** A generated identifier (`id id`) holds a UUID in lowercase; a readable code (`id id readable`) holds no white space and no `|`. Reason: section 4.2, rule 3.
19. **References between catalog records** hold the target's `id` and resolve across all catalog files. A target without `id` cannot be referenced. A reference to an entity of which no catalog holds records is an error: the catalog would not be complete in itself.
20. **Scopes can name catalog record types** (`Unit`, `RecordType.column`). Reason: rules and decisions often constrain catalog data.
21. **Escaping in TSV prose.** None. A cell holds no tab and no line break; a backslash is an ordinary character. A cell has no space at its start or end.
22. **Two forms of `meaning.tsv`.** The base form (header line; entity, review, meaning) and the extended form (no header; entity, meaning, review). The first line tells which. The extended form has the column order of the field meaning files.
23. **Registered and unregistered models.** The index header and `provenance.txt` go together. Reason: a model that is still changing fast can wait for permanent identifiers.
24. **A derived field needs its own field meaning.** A shared `*.field` line does not count, because it cannot say where the value of this field comes from.
25. **Value entities in slices are always in full.** A stub `Name: ...` would hide that the type is embedded and not referenced.

### 12.3 Limits and notes for a larger model

- The base legend is 134 tokens in o200k_base, the tokenizer in which its limit of 150 tokens is measured. The extended legend is 252 tokens (limit 265) and the data legend 215 tokens (limit 226); each limit is the measured size plus 5 %, so that a later change of a legend is a conscious decision. Other tokenizers count differently; `tools/count_tokens.py` measures any file.
- The index grows by one line per entity. At several thousand entities an agent should not load the whole index for every task; it should search it. A short index of modules is a possible addition and does not change this notation.
- A check that compares two fields (`valid_until > valid_from`) is not part of the notation. Such rules are prose rules (section 8.2) or predicate rules (section 8.1).

## 13. Validation

`tools/validate_model.py` checks a model folder or one text. It reports every finding with a code, a place `file:line:column` and a message that says what is wrong and what is expected, and exits with code 1 when there is at least one error. A warning does not fail the validation. Findings about catalog values of the same kind in the same column are reported once, at the first record, with the lines of the others.

A model folder can have a known-errors file next to it, `<folder name>.known-model-errors.tsv`, with a header line `code<TAB>place<TAB>reason` and one line per known error (place: `file:line`, relative to the folder). Each line matches one error, which is then reported as known and does not fail the validation. A line that matches no error is itself an error (`known_error_not_found`), so the list stays exact and the validator stays strict for everything else.

The layers of a model folder must agree. "The model" here means the entity lines of the module files.

| Layer | It names something that the model does not have | It lacks something of the model |
|---|---|---|
| Index | `index_missing_entity` | `entity_not_in_index` |
| Entity meanings | `meaning_unknown_entity` | `meaning_missing_entity` |
| Field meanings | `field_meaning_unknown_field`, `field_meaning_wrong_module` | `derived_without_meaning` |
| Provenance | `provenance_unknown_entity` | `provenance_missing_entity` |
| Predicate rules | `rule_unknown_entity`, `rule_unknown_field`, `rule_bad_path` | does not apply |
| Prose rules and decisions | `scope_unknown_name`, `rule_wrong_module` | does not apply |
| Named checks | `unused_check` (a warning) | `unknown_check` |
| Basis | `basis_unknown_field` | does not apply |
| Catalogs | `catalog_text_unknown_record`, `catalog_unresolved_reference`, `unknown_unit` | `catalog_missing_value` |

All codes:

| Area | Codes |
|---|---|
| Lines and types | `syntax_error`, `bad_entity_name`, `unknown_primitive`, `malformed_collection`, `duplicate_enum_option`, `duplicate_field`, `missing_id_field`, `bad_id_field`, `bad_default`, `bad_unique`, `duplicate_unique`, `bad_key`, `bad_value_entity`, `value_cycle`, `bad_derived`, `bad_unit`, `unknown_unit`, `bad_bound`, `duplicate_check`, `unknown_check`, `bad_check_type`, `bad_readable`, `one_value_enum_bar` (a warning), `non_canonical` |
| Text | `entity_outside_module`, `duplicate_module`, `duplicate_entity`, `unknown_reference`, `stub_not_allowed` |
| Folder | `missing_file`, `bad_encoding`, `bad_header`, `duplicate_header`, `bad_module_file`, `module_not_in_index` |
| Index | `duplicate_index_entry`, `index_module_split`, `index_missing_entity`, `entity_not_in_index`, `index_order_mismatch` |
| Provenance and identity | `duplicate_uid`, `retired_uid_reused`, `uid_missing`, `uid_beyond_counter`, `duplicate_provenance_entry`, `provenance_unknown_entity`, `provenance_missing_entity`; with `--previous` also `uid_removed`, `uid_counter_lowered` |
| Meaning layers | `meaning_unknown_entity`, `meaning_missing_entity`, `duplicate_meaning`, `bad_review_state`, `field_meaning_unknown_field`, `field_meaning_wrong_module`, `derived_without_meaning` |
| Predicate rules | `rule_syntax`, `duplicate_rule`, `rule_bad_header`, `rule_unknown_predicate`, `rule_unknown_entity`, `rule_unknown_field`, `rule_bad_path`, `rule_bad_arguments`, `rule_type_mismatch` |
| Prose rules, decisions, named checks, basis | `bad_rule_id`, `duplicate_rule`, `scope_empty`, `scope_unknown_name`, `rule_wrong_module`, `bad_decision_id`, `bad_decision_status`, `duplicate_decision`, `decision_order`, `duplicate_check_definition`, `bad_check_name`, `unused_check` (a warning), `bad_basis`, `basis_unknown_field`, `duplicate_basis` |
| Catalogs | `catalog_bad_file`, `catalog_bad_header`, `catalog_empty_table`, `catalog_value_count`, `catalog_bad_value`, `catalog_missing_value`, `catalog_unresolved_reference`, `catalog_duplicate_record`, `catalog_duplicate_value`, `catalog_template`, `catalog_unused_local`, `catalog_text_unknown_record`, `catalog_column_conflict` |
| Known model errors | `known_error_not_found` |
