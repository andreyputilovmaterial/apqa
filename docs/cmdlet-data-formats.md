# Cmdlet data formats

> Status: **agreed specification.** The runner (`src/rule_runner.py`), the cmdlet
> registry, and the comparison ops are implemented and follow this spec. The
> value-type *taxonomy* is a self-contained library
> (`src/cmdlets/value_types/`): a root `Value` base type, `SysMissing` (the
> `sysmissing` singleton), `Scalar`/`Compound` ABC base types, the per-scalar
> wrapper classes (`Text`, `Integer`, `Real`, `Boolean`, `PathValue`, `DateTime`,
> and the categorical placeholders), and the runtime `Block`/`Collection` classes.
> **Every value that flows through the pipe is an instance of a `Value`** — never a
> raw Python primitive: a scalar is a wrapper exposing its raw payload via
> ``.value``, `sysmissing` is a first-class value (not `None`), a plain `list` /
> `dict` **never** flows through the pipe (every compound sequence is a
> `Collection`, every block is a `Block`). A `literal` value is stored in a rule as
> a typed wrapper (`{'type': ..., 'value': ...}` / `{'type': 'sysmissing'}`).
> Full *runtime* value objects for categoricals are **not yet implemented**.
> Source readers and the full cmdlet set are built on top of this spec.


## Goal

Cmdlets pass a single value down the pipe, and the comparison op consumes two of
those values. So that any cmdlet can follow any other — regardless of the source
data (Excel, CSV, SPSS, a database, …) — we use a **small, uniform, closed set of
value formats**. A generic cmdlet such as "select a field" therefore works
identically on a sheet, a table, a query result, etc.

The same design applies to the DB storage format, the UI, and the values that
flow through the pipe.

## How to read this document

Sections fall into two groups:

- **Data formats** — the values cmdlets operate on and return: `Scalar types`,
  `sysmissing`, `Compound types`, the `Worked example`, `Comparison semantics`,
  `Row & column names (missing or duplicate)`, `Representation`, and
  `Dates & time`.
- **Cmdlet behaviour** — what individual cmdlets (and the editor around them) do:
  `Cmdlet naming`, `Validation cmdlets`, `Predicate cmdlets`, `Standard scalar
  cmdlets`, `Text cleaning cmdlets`, `Text extraction cmdlets`,
  `Shape-changing operations`, `Source readers`, `Network cmdlets`,
  `Editor metadata`, and `Folder aliases`.

So the "names" in `Row & column names (missing or duplicate)` are the
**row/column (field/record) names inside the data**, not cmdlet names.

## Scalar types

A cmdlet may produce/accept these scalar values:

| Type | Notes |
| --- | --- |
| text | |
| integer | |
| real / floating-point | |
| boolean | |
| path | a filesystem path; two paths may be equal even when spelled differently (e.g. Windows `\` vs `/`, a UNC share vs a mapped drive) when they resolve to the same location |
| date/time | always timezone-aware, stored in UTC; naive datetimes are not allowed; the UI shows local time |
| categorical (single-punch) | carries the set of available options |
| categorical (multi-punch) | carries the list of available punches |

Every scalar type may additionally be **`sysmissing`** — the value is allowed to
be "missing" for any type (like `NULL` in a database column), not only for
types that are conventionally nullable.

## `sysmissing`

`sysmissing` is a first-class value — a singleton instance of `SysMissing`
(`src/cmdlets/value_types/base.py`) — like SQL `NULL` / JSON `null`. It is **not**
Python `None`. `is_sysmissing(value)` is `isinstance(value, SysMissing)`; `None`
is also accepted as a convenience when raw data is normalized via `from_plain`.

`sysmissing` is deliberately distinct from *empty* values: an empty collection (`[]`), an
empty block (`{}`), a nothing-punched multi-punch, an empty string (`""`), zero,
and `False` are all real values, and none of them equals `sysmissing`.

In comparison, `sysmissing` is undefined/uncertain:

- `cmp-eq`: `None` equals only `None`; `None` vs anything else → `false`.
- `cmp-ne`: `None` vs `None` → `false`; `None` vs anything else → `true`.
- ordering (`cmp-lt`, `cmp-le`, `cmp-gt`, `cmp-ge`) with `None` on either side → `false`.
- `cmp-contains` with `None` on either side → `false`.

## Compound types

Two compound types, which may nest (a field may itself be scalar or compound):

1. **block** — the fields of an object. Each field has a name and a value of any
   scalar or compound type. Fields are selected by name (like
   `record.field["state"]`). Field order is **not** significant: two blocks are
   equal when they have the same field names with equal values, regardless of
   order. Python representation: `Block` — a `dict` subclass (which preserves
   insertion order, so a field can also be read by position via `child_at` — a
   positional convenience that never affects equality).

2. **collection** — an ordered sequence of elements (a block repeated per
   iteration). Every element is addressable **both** by zero-based index and by
   a **unique name**:

   - by index: `coll[i]` — 0-based, negative counts from the end;
   - by name: `coll.by_name[name]` — the element name is unique within the
     collection, so the lookup is unambiguous. An element whose source gives it
     no name gets a provisional name per "Row & column names".

   Order is significant by default: two collections are equal only when their
   elements are equal in the same positions. A comparison op opts out via its
   `unordered_arrays` argument (or the `cmp-eq-unordered` op). Python
   representation: `Collection` — a `list` subclass that also carries the
   per-element `names` and a `name → index` map (`by_name`).

A block and a collection are **different kinds** and are never equal to each
other in comparison, even when their contents look similar (see "Comparison
semantics").

## Worked example: an Excel workbook

- The workbook is a **block** keyed by **sheet name** (Python dict insertion
  order preserves sheet order, so a sheet is addressable by name and by
  position).
- Each sheet is a **collection of rows**; each iteration (row) is a block with an
  implicit index (and an optional name read from an "index" column — see
  "Row & column names (missing or duplicate)" for the fallback when it does not exist).
- Each row is a **block** whose fields are the sheet's columns (column names from
  row 1, made unique).
- `record.field["Title Details"]` reads the sheet by name; reading a column from
  that sheet (e.g. `select-field "B"`) has no ambiguity from multiple "B"
  columns because the field names were made unique.

## Cmdlet naming

Names are shape-agnostic and mirror PowerShell, so they read the same whether the
collection is a workbook, a sheet, a table, or a query result:

| PowerShell | Meaning | Cmdlet |
| --- | --- | --- |
| `obj.field` (JS-style) / `Select-Object -ExpandProperty Name` | extract one field from a block, or one field from every iteration → flat list | `select-field` |
| `Select-Object -First/-Last/-Skip/-Index` | pick one element by index, or a sub-range | `select-item`, `select-range` |
| `ForEach-Object { … }` | map/transform each item of a collection | `foreach-item` |
| — | map/transform each own field of a block (no recursion) | `foreach-field` |
| — | map/transform each scalar leaf, traversing the whole tree | `foreach-deep-node` |
| `Sort-Object [-Property X]` | order iterations (optionally by a field) | `sort` |
| — | remove the direct children of a block/collection whose key/index matches a rule | `exclude-child` |
| — | recursively remove nodes whose data path (relative to the received value) matches a rule | `exclude-deep-node` |
| — | keep only the direct children of a block/collection whose key/index matches a rule | `include-child` |
| — | keep only nodes whose data path (relative to the received value) matches a rule, plus their scaffolding | `include-deep-node` |

> **Naming note (unsettled).** `select-field` is a deliberately provisional name
> for "read one field" — the verb (`select-` vs `get-`/`read-`) and the noun
> (`field` vs `property`) are still being felt out and may change. Likewise
> `foreach-item` is the spec name for ForEach-Object;
> `map` was the earlier name for ForEach-Object and has been folded into
> `foreach-item`. The former path-removal cmdlet `filter` was split into the
> `exclude-*` / `include-*` pairs (see "Excluding / including nodes by path");
> the `exclude-` / `include-` prefixes are still provisional. Treat these as
> placeholders, not a final API.

## Excluding / including nodes by path (`exclude-*`, `include-*`)

The `exclude-*` and `include-*` families remove or keep nodes of the piped value
by matching their **data path** — the `format_path` notation used by diagnostic
notes: block keys joined with `.`, collection indices as `[i]`, non-identifier keys
quoted (`['None of the above']`). A collection element may also be addressed by
its **element name** — `.Elements[2]` and `.Elements.<Name>` name the same item
when the collection carries names (an unnamed element falls back to its index).

- `exclude-child` / `include-child` — **shallow** processors acting only on the
  direct children of the received block/collection: `exclude-child` removes the
  matching children, `include-child` keeps the matching children and drops the
  rest. Neither recurses.
- `exclude-deep-node` / `include-deep-node` — **recursive** processors:
  `exclude-deep-node` removes every node whose path matches a rule;
  `include-deep-node` keeps a node whose path matches a rule (with its whole
  subtree) plus every ancestor needed to reach it, and drops everything else.

All four take a `rules` argument — a list of rule mappings (see
`src/cmdlets/path_rules.py`):

    get-content-mdd path=… -> include-deep-node rules=[{type: endswith, pattern: .Label}] -> validate-xml-compatible cmp-eq literal(True)

- `pattern` (required) — the text matched against the rendered path.
- `type` (default `eq`) — `eq` (full exact match), `startswith`, `endswith`,
  `contains`, or `regex` (`re.search`).
- `case_insensitive` (default `false`) — folds case for the literal modes and
  adds `re.IGNORECASE` for `regex`.
- `name` (optional) — a display label, falling back to `pattern`.

Matching is **relative**: each rule is written against whatever the cmdlet
receives, not the root, so all four cmdlets are pure functions of their input
and can sit anywhere in a chain. `include-*` returns `sysmissing` (`None`) when
nothing is kept.

## Validation cmdlets

A **validation** cmdlet is a terminal cmdlet that answers a yes/no question about
the piped value instead of producing a value for comparison. The common prefix is
`validate-`:

- `validate-xml-compatible` — check whether the value can be embedded in an XML
  document unchanged. Only `text` values are actually checked (wrapped in a dummy
  root element and parsed); every other scalar (`sysmissing`, booleans, numbers,
  dates, paths) is not XML markup and simply passes. A bare `&` or an unbalanced
  tag in a text value yields `false`. Compound values (blocks/collections) validate
  every field/item and combine the results with a logical `AND` (an empty compound
  is vacuously valid). Uses the stdlib `xml.etree.ElementTree`, guarded as an
  optional dependency (see `docs/development.md` "Optional dependencies").

- `validate-text-matches` — check whether every `text` leaf of the value matches
  `args['pattern']` (a case-sensitive literal substring by default; `regex: true`
  treats it as a regular expression with `re.search`, and `case_insensitive: true`
  folds case). Every other scalar (`sysmissing`, booleans, numbers, dates, paths)
  has no text to match and simply passes. Compound values (blocks/collections) validate
  every field/item and combine the results with a logical `AND` (an empty compound
  is vacuously valid). A failing text leaf records a diagnostic note pointing at
  its data path (see `docs/qc-results-reporting.md`).

- `validate-network-request-result` — check whether a network result is
  successful. It expects the block produced by `get-content-network-fetch`
  (`status` integer, `body` text, `headers` block); a differently-shaped value
  raises. Returns `true` when `status` is in `200..299` (the same condition as
  `response.ok`), and `false` otherwise.

## Predicate cmdlets

A **predicate** cmdlet is a terminal cmdlet that answers a simple yes/no question
about the piped value and returns a boolean. The common prefix is `is-` (distinct
from the `validate-` prefix used for validation *actions*):

- `is-sysmissing` — `true` iff the value is `sysmissing` (Python `None`). It does
  not recurse: an empty value (`""`, `{}`, `[]`, `0`, `false`) and a compound
  whose fields/items are all `sysmissing` are real values, so they return
  `false`.

## Standard scalar cmdlets

A set of small, standard cmdlets working on scalar values.

Type conversions use the `as-` prefix and delegate to Python's natural
conversion (native errors propagate):

| Cmdlet | Meaning |
| --- | --- |
| `as-text` | `str(value)`; `sysmissing` becomes `""` |
| `as-integer` | `int(value)` |
| `as-real` | `float(value)` |
| `as-boolean` | `bool(value)` — `sysmissing`/empty/zero → `false`, a stored non-empty value → `true` |
| `as-path` | `pathlib.Path(value)` |
| `as-date` | timezone-aware `datetime`; uses `args['tz']` (IANA name or UTC offset) for naive/date-only text, else fails |

Logical operators coerce operands to boolean and always return a boolean:

- `logical-not` — unary over the piped value; `logical-not sysmissing` is `true`.
- `logical-and` / `logical-or` — combine operand cmdlet chains in `args['operands']` (each chain
  starts with a source reader and does not depend on the piped value); a
  `sysmissing` operand counts as `false`.
- `logical-any` / `logical-all` — reduce the piped value's **scalar leaves** to a
  boolean, traversing blocks and collections recursively; a scalar value counts as a
  single leaf. `logical-all` is `true` when every leaf is truthy (an empty block
  or collection is vacuously `true`); `logical-any` is `true` when at least one leaf
  is truthy (empty compounds are `false`).

The `logical-tristate-*` variants mirror these with SQL three-valued logic, so
`sysmissing` is *unknown* rather than `false` and the result may itself be
`sysmissing`:

- `logical-tristate-not` — `not true` is `false`, `not false` is `true`, and
  `not sysmissing` is `sysmissing`.
- `logical-tristate-and` / `logical-tristate-or` — combine operand cmdlet chains
  in `args['operands']`; the result is the dominant truth value when one
  dominates (`false` for AND, `true` for OR), otherwise `sysmissing` when any
  operand is `sysmissing`, otherwise the remaining value.
- `logical-tristate-any` / `logical-tristate-all` — reduce the piped value's
  scalar leaves with the same OR / AND three-valued rules.

Bitwise operators require integer operands (bool excluded) and use
`args['operands']` for the binary/n-ary ones: `bitwise-not` (unary), `bitwise-and`,
`bitwise-or`, `bitwise-xor`, `bitwise-lshift`, `bitwise-rshift`.

String helpers: `transform-text-count-chars` returns the number of characters in
a text value (its optional `strip_whitespace` flag strips leading and trailing
whitespace first); `transform-text-regex` replaces every regex match of
`args['pattern']` with `args['replacement']` (Python's `re.sub`, so replacement
backreferences like `\1` work), with optional `case_insensitive` and `count`
(maximum number of replacements; `0` replaces all). Text matching as a yes/no
validation is `validate-text-matches` (see "Validation cmdlets").

## Text cleaning cmdlets

A **text cleaning** cmdlet turns text into plainer text by removing one kind of
markup/formatting. The common prefix is `transform-` (see
`docs/roadmap.md`):

- `transform-strip-html` — remove HTML tags, leaving the text content. Uses
  `BeautifulSoup(..., "html.parser")`, so misformatted/unbalanced markup is
  handled best-effort rather than rejected. `sysmissing` becomes `""`; a block or
  collection is processed recursively and returned in the same shape; any other scalar
  (number, boolean, date/time, path, …) is converted with `as-text`.
  `beautifulsoup4` is an optional dependency (see the cmdlet's `requirements.txt`);
  the cmdlet is always registered and only raises its import error when run
  without it.

## Text extraction cmdlets

A **text extraction** cmdlet pulls structured pieces out of a text value (the
common prefix is `transform-text-`, shared with the text cleaning family):

- `transform-text-code-grab-assignments-mrs` — scan a text value line by line
  for Basic-style assignment statements (`NAME = VALUE`, where a `'` single
  quote starts an inline comment) and return a **collection** of the captured
  `VALUE` strings, one element per matching line. `args['variable_name']` is the
  variable name to look for, matched literally (not as a regular expression).
  The per-line match is

      ^\s*<variable_name>\s*=\s*([^\n]*?)\s*(?:'[^\n]*?)?\s*?$

  applied with `re.MULTILINE`; the captured value is kept verbatim (so a quoted
  value stays `"aaa"`), and lines that do not match contribute nothing. A
  non-text value (including `sysmissing`) raises.

## Shape-changing operations

On a **block** (object) or a **collection**:

- `select-field` (read one field) — on a block → the field's value; on a collection →
  a collection of that field's value per element (names preserved; like
  `items.map(x => x.field)`). A missing field raises; with `args.missing_ok:
  true` it returns `sysmissing` instead (per element on a collection) — the JS
  `obj.missing === undefined` behaviour. Nesting is by chaining
  (`select-field "a" | select-field "b"`).
- `select-item` (pick one element of a collection) — `args.index` (0-based; negative
  counts from the end) → that element. An out-of-range index raises; with
  `args.missing_ok: true` it returns `sysmissing` instead — the JS
  `arr[i] === undefined` behaviour. Selecting by name is deferred until source
  readers implement record/row naming.
- `select-range` (sub-range of a collection) — `args.start` (inclusive) /
  `args.stop` (exclusive), both optional, Python-slice semantics, no step.
  Returns a collection with the sliced names. An out-of-range slice is empty
  (like JS `array.slice`), never an error.
- `foreach-item` (transform collection items) — `args.transform` is a **cmdlet chain**
  run once per item (the item is its piped input); returns a collection of the
  transformed values (any shape). This was formerly named `map`.
- `foreach-field` (transform block fields) — `args.transform` is a **cmdlet
  chain** run once per *own* field of a block (the field value is its piped
  input); returns a block with the same field names and the transformed values.
  It does not recurse.
- `foreach-deep-node` (transform every leaf) — `args.transform` is a **cmdlet
  chain** run once per *scalar leaf* (including `sysmissing`), traversing the
  whole block/collection tree; returns the same shape with the transformed leaves.
  This is the generic, chain-parameterized form of the recursive walk
  `transform-strip-html` does with a fixed operation.
- `sort` (reorder elements) → a collection again, same field shape. `args.by`
  (optional) sorts blocks by a field; without it a collection of scalars sorts
  naturally. `args.descending: true` reverses the order.

## Comparison semantics

`op` compares two values and returns `true`/`false` (never an error for a
*false comparison*). Coercion is minimal:

- `bool` is its own type: `False` ≠ `0`, `True` ≠ `1`, `False` ≠ `0.0`; a `bool`
  is never ordered against, or contained in, a non-`bool`.
- numbers unify: `1 == 1.0` → `true`.
- a numeric string coerces to a number: `"0" == 0` → `true`, `"3.14" == 3.14` →
  `true` (and likewise for ordering), because Excel/pandas auto-detection makes
  this hard to avoid.
- a non-numeric string vs a number → `false`.
- text vs text: exact (`cmp-eq`/`cmp-ne`), lexicographic (`cmp-lt`/`cmp-le`/`cmp-gt`/`cmp-ge`), substring
  (`cmp-contains`).
- date/time vs date/time: chronological (timezone-aware). A calendar date and a
  full timestamp are not directly comparable (Python raises); a naive datetime is
  invalid per "Dates & time".

Net effect: `0 == false` → `false`, while `"0" == 0` → `true`.

### Compound comparison (`cmp-eq` / `cmp-ne`)

`cmp-eq` and `cmp-ne` also compare compound values **deeply**: the comparison recurses
into fields/elements and re-applies the scalar rules above to each leaf. Two
compound values of different kinds are never equal (a block ≠ a collection ≠ a
scalar).

- **block vs block** — equal iff they have the same set of field names **and**
  each field's value compares equal by name. Field order does **not** matter:
  `{ Name, FullName }` equals `{ FullName, Name }`.
- **collection vs collection** — equal iff they have the same length and each
  element compares equal **in position order**. The same elements at different
  positions are **not** equal by default.

`cmp-lt`/`cmp-le`/`cmp-gt`/`cmp-ge` stay **scalar-only**: ordering has no meaning for a compound
value, so a compound value on either side returns `false` (they never recurse).
`cmp-contains` keeps its membership semantics (substring for text, membership for
collections) and does not deep-compare.

### Order-agnostic collections

Two collections that contain the same elements in a different order (e.g. two
workbooks listing the same US states, one alphabetically, one by zip) can be
compared as equal **sets** — strictly, as *multisets* (duplicates still matter).
Collection equality is strict-order by default; order-agnostic comparison is
opt-in, spelled in either of two equivalent ways:

- **an argument on the comparison** — `cmp-eq`/`cmp-ne` accept
  `args: { unordered_arrays: true }`, stored on the rule as
  `op_args: { unordered_arrays: true }`; or
- **a dedicated op** — `cmp-eq-unordered`, which is `cmp-eq` with
  `unordered_arrays: true` hard-wired.

The flag is recursive (nested collections inside blocks are also compared
order-agnostically) and has no effect on blocks or scalars. A `sort` cmdlet is
also available for the related but different job of *canonicalizing* a
collection's order before a strict comparison (see "Shape-changing operations").

## Row & column names (missing or duplicate)

When a source reader turns tabular input (an Excel sheet, a CSV file, a DB
table, …) into blocks and collections, it must give every **column** (a block
field) and every **row** (a collection element / record) a name. The input may
not always provide such names, or may provide them twice, so readers normalize
them as follows:

- **Column with no header** → use the source's native coordinate: Excel letters
  (`"A"`, `"B"`, …), CSV/DB positions (`"1"`, `"2"`, …).
- **Row with no index column** → generate a 1-based integer counter as the
  provisional name (any unique name works — only uniqueness matters).
- **Non-unique column names** → never drop or overwrite; deduplicate in order.
  First occurrence keeps the name, later duplicates get a numeric suffix:
  `state`, `state.1`, `state.2`, … (pandas' default `mangle_dupe_cols`
  behaviour; the underscore form `state_2` is the alternative). This happens at
  the source reader, producing unique field names in the block.
- **Non-unique row names** → same rule as columns: a collection element name
  must be unique within the collection, so duplicate record names are
  deduplicated in order. `Collection` enforces this (it raises on a duplicate
  name).

## Representation (Python / JSON / DB / UI)

- **Python**: scalar → native (`str`, `int`, `float`, `bool`, `datetime`, `date`);
  `sysmissing` → `None`; block → `Block` (a `dict` subclass); collection →
  `Collection` (a `list` subclass carrying per-element `names` and a
  `name → index` map); categorical → value object carrying `value` + `options`
  (to define when categoricals are implemented).
- **JSON / DB / UI**: scalars → JSON primitives; date/time → ISO-8601 (UTC);
  `sysmissing` → `null`; block → object; collection → array; categorical →
  `{ value, options }` (future).

## Dates & time

Date/time values are always timezone-aware and stored in UTC; **naive datetimes
are not allowed**. The frontend displays them in the browser's local timezone
(`new Date(isoString)` already converts).

## Source readers

Source readers are the first cmdlet in a chain (they ignore the piped value and
read their input from ``args``). Currently implemented:

- **`get-content-excel`** — reads an Excel workbook into a block keyed by sheet
  name; each sheet is a collection of row blocks (one block per data row, keyed by
  header cell; rows get provisional 1-based names). A rule must therefore address
  the sheet it wants by name, never by the workbook's active sheet. Optional
  dependency: ``openpyxl``.

- **`get-content-text`** — reads a text file into a single text value. Args:
  ``path`` (required), ``encoding`` (optional text encoding, default
  ``"utf-8"``). Uses the stdlib ``pathlib.Path.read_text``; no pip dependency.

- **`get-content`** — a proxy/alias for `get-content-text`: same args, same
  result, kept so the familiar ``get-content`` name works for plain text files.

- **`get-filesystem-obj-info`** — stats a filesystem object into a small block;
  returns `sysmissing` when the path does not exist. Args: ``path`` (required).
  Fields: ``type`` (`"file"`, `"directory"`, or `"other"`), ``size`` (bytes), and
  ``mtime``/``ctime``/``birthtime`` (timezone-aware UTC date/times mapping
  one-to-one onto ``os.stat_result``; ``birthtime`` is `sysmissing` where the
  platform does not expose ``st_birthtime``). Stdlib only; no pip dependency.

- **`get-content-mdd`** — reads an MDD metadata document into a hierarchical
  block. Args: ``path`` (required), ``open_method`` (``"open"`` or ``"join"``),
  ``context`` (label context name, a single string, default ``"Analysis"``;
  properties are always read across every context and combined),
  ``categories_step_into`` (expand shared-list references; default ``true``).
  Optional dependency: ``pywin32`` (Windows only; reads via the
  ``MDM.Document`` COM API).

  Top-level fields: ``source_file``, ``Languages`` (collection of ``{Name, LongName}``),
  ``Types`` (block keyed by name), ``Fields`` (block keyed by name),
  ``Pages`` (block keyed by name), ``Routing`` (text). Every item block carries
  ``Name``/``Label``/``_Attrs``/``Labels``/``Script``/``Properties`` plus
  ``Elements`` (``None`` for scalars and classes/blocks; a named ``Collection`` of
  iteration blocks for arrays/grids, of response options for categorical scalars,
  and of category/entry blocks for shared lists and pages). Blocks that contain
  other fields (a class/block's sub-fields, and the columns of an array/grid)
  put them in a ``Fields`` block keyed by name. ``_Attrs`` mirrors the raw MDD
  object model (Pascal-cased COM properties such as ``ObjectTypeValue``,
  ``DataType``, ``IsSystem``, ``HasCaseData``, ``IsGrid``, ``MinValue``/
  ``MaxValue`` and, for shared-list references, ``IsReference``/``ReferenceName``).

- **`get-content-msmarkitdown`** — converts a file (Office documents, PDF, and
  other formats MarkItDown can read) into a single Markdown **text** value.
  Args: ``path`` (required). Optional dependency: ``markitdown`` with the
  document-format extras (``markitdown[pdf,xlsx,docx,pptx,xls,outlook]``).

- **`get-content-mrs-preprocessor`** — runs a small, intentionally-dumb
  C-style preprocessor over a file and returns a **block** of the definitions it
  found (one field per macro, each body stored verbatim as text). Args: ``path``
  (required), ``current_dir`` (optional; root directory for resolving
  ``#include`` paths, default = the starting file's directory), and
  ``case_insensitive`` (optional boolean, default ``false``). Supports
  ``#define``, ``#include "…"`` / ``#include <…>``, ``#if``/``#elif``/``#else``/
  ``#endif``, and ``#ifdef``/``#ifndef``; ``#if`` expressions support
  ``defined(NAME)`` / ``defined NAME``, comparisons, ``&& || !``, and basic
  integer arithmetic (no string comparison). Unknown directives, function-like
  macros and recursion are ignored/handled best-effort; unresolved or recursive
  ``#include`` fails loudly. Files are decoded by their byte-order mark (UTF-8,
  UTF-16 LE/BE and UTF-32 LE/BE; the BOM is stripped), and a file with no BOM is
  read as UTF-8. Stdlib only; no pip dependency.

- **`literal`** — put a fixed constant on one side of a rule. Args: ``value``
  (required; a typed constant — text, number, boolean, path, date, or raw JSON).
  A JSON array becomes a collection (with 1-based provisional names) via
  `from_plain`. The piped value is ignored.

- **`literal-from-json`** — parse an exact JSON string into an internal value.
  Args: ``value`` (required; the exact JSON text — a string, number, boolean,
  ``null``, array, or object). Parsed with the stdlib ``json.loads``, which maps
  JSON onto the internal runtime representation one-to-one (``null`` ->
  `sysmissing`, object -> block, array -> collection with 1-based provisional
  names, string/number/boolean -> their native forms); no pip dependency. The
  piped value is ignored.

## Network cmdlets

- **`get-content-network-fetch`** — fetch a URL taken from the **piped value** and
  return a block with `status` (integer), `body` (text), and `headers` (block keyed
  by header name; repeated values joined with `", "`). It is a *processor* (it
  needs a URL as its piped value), not a source reader. Args: `method` (default
  `"GET"`; any method string is accepted), `read_only` (bool, default `true` —
  only `GET`/`HEAD` are allowed and anything else raises), and `timeout` (number,
  default `30`, seconds). Only `http`/`https` URLs are accepted as a minimal
  safety guard. A non-2xx response is still returned as a block (via
  `urllib.error.HTTPError`) rather than raising, so a rule can assert on the
  status.

## Editor metadata (`kind` and arg schemas)

The rule *editor* needs more than the runtime knows: for each cmdlet, whether it
can be the first in a chain, and the shape of each argument. This is declared
next to each `@cmdlets.register(...)` / `@comparisons.register(...)` call and
served to the frontend by `GET /cmdlets/metadata` (see
`docs/development.md` "Cmdlet & comparison-op editor metadata"):

- a cmdlet carries a `kind` — `source` (needs no piped value, can be first),
  `processor` (transforms the piped value), or `terminal` (validation/predicate);
- an arg (and an op's `op_args`) carries `{ name, type, required, description }`
  plus optional `default` and `options`;
- a cmdlet also carries a `permissions` list — the permission groups it requires,
  sorted and de-duplicated. The groups come in two families: *capability* groups
  — `filesystem` (reads/touches physical files) and `network` (makes a network
  request) — and *dependency* groups describing which modules the cmdlet loads:
  `deps-stdlib-only` (only the standard library) or `deps-extended` plus a
  specific `deps-extended-<lib>` (e.g. `deps-extended-openpyxl`,
  `deps-extended-win32com`, `deps-extended-beautifulsoup4`). A cmdlet that
  declares no dependency group defaults to `deps-stdlib-only`. The non-stdlib
  libraries are lazy-imported — loaded only when the cmdlet actually runs, never
  at module import — so registering/listing a cmdlet never pulls in its
  dependency. The one exception is `get-content-mdd`: it imports
  `win32com.client` eagerly at module load, because `pythoncom` initializes COM
  on whichever thread imports it, and MDD reading must do that on the long-lived
  main thread rather than a short-lived request thread. It is enforced at run
  time by the chain runner against the
  session's in-memory `UserSettings` allow-list (`src/user_settings.py`): a
  cmdlet whose groups are not granted does not run. By default every group is
  granted, so all cmdlets run.

Arg `type`s: `text` (default), `number`, `boolean`, `path`, `options`, `list`,
`strings` (a list of strings with add/remove rows), `path-rules` (a list of
structured exclude rules — name / match type / pattern / case flag), `json`,
`literal-value` (the `literal` cmdlet's typed constant editor — see below),
`cmdlet-chains` (a list of cmdlet chains, e.g.
`logical-and`/`logical-or`/`bitwise-*` `operands`), and `cmdlet-chain` (a single
cmdlet chain, e.g. `foreach-item`'s `transform`).

`literal-value` (used only by `literal.value`) is a **composite editor**: a type
selector (`text` / `number` / `boolean` / `path` / `date` / `json`) plus the
matching typed input. The stored `value` stays a single JSON value — there is no
separate type field, so existing rules keep working. The selector is a view over
that value: inferred from its JSON type when the rule is opened (`path`/`date`
are string-shaped, so they open as `text` and are picked explicitly), and coerced
when the user changes it (text → stringified, `path`/`date` → stringified or
`sysmissing`, number → parsed or `sysmissing`, boolean → kept or `false`, json →
kept). A blank `literal.value` is `sysmissing` (`null`), like `json`.

### Display specs (`compact` / `full`)

A cmdlet or comparison op may also declare how the read-only rule list renders
it, separately for the collapsed (`compact`) and expanded (`full`) views. A
**display spec** is an ordered list of parts; each part is one of:

- a plain string — a literal text token;
- `{ text, role }` — a literal token with an optional **role** (a semantic label
  the frontend maps to a CSS class, e.g. `logo`, `symbol`);
- `{ arg: <name> }` — the value of that cmdlet arg, rendered by the arg's
  declared type (an optional `role` overrides the default `arg` role).

`None` means "no override" (the frontend falls back to the default rendering:
`name args` for a cmdlet, the raw name for an op); a single string is a
one-literal-part shorthand. For example `get-content-excel` declares
`compact: [{ text: '[xlsx]', role: 'logo' }, { arg: 'path' }]` so it reads
`[xlsx] /path/to/map.xlsx` (the logo's right margin provides the small gap)
instead of `get-content-excel path=/path/to/map.xlsx`, `cmp-eq` declares
`compact: [{ text: '=', role: 'symbol' }]`, and `select-field` declares
`compact: [{ text: '->', role: 'arrow' }, { arg: 'field' }]` so each field step
reads `-> fields`. The frontend never emits HTML from a spec — it only maps
roles to CSS classes (`.apqa-cmdlet-role-<role>`).

The operand-combining logical/bitwise cmdlets (`logical-and`, `logical-or`,
`logical-tristate-and`, `logical-tristate-or`, `bitwise-and`, `bitwise-or`,
`bitwise-xor`, `bitwise-lshift`, `bitwise-rshift`) declare a compact spec of the
form `[{'text': 'AND('}, {'arg': 'operands', 'role': 'operands'}, {'text': ')'}]`,
so an operand list reads `AND( chain1, chain2 )`; `logical-and` and
`logical-tristate-and` share the word `AND`, and the bitwise variants use
`BITAND` / `BITOR` / `BITXOR` / `BITLSHIFT` / `BITRSHIFT`. The `operands` role
does the spacing and layout work: it is `display: inline` (so the nested chains
flow and wrap as plain inline text with the surrounding keyword/paren text) with
a small horizontal margin for the space after `(` and before `)` (literal spaces
in spec text are not rendered), and it unboxes and baseline-aligns the nested
operand chips so every piece shares one text baseline.

### Arg values: `sysmissing` vs value

An argument is either a value of its declared type, or `sysmissing` (`null` in
the stored JSON/YAML). `sysmissing` is an allowed value for **every** arg type:
each arg editor carries a shared **"unset"** toggle that stores `null` regardless
of type; un-checking it restores the last non-`sysmissing` value. On top of that,
a *blank* input is stored as `sysmissing` for types whose empty form is not a
valid value — `number`, `path`, `date`, `options`, and the chain types
(`cmdlet-chain`, `cmdlet-chains`) — and as a real empty value for types whose
empty form is meaningful (`text` → `""`, `list` → `[]`), where the "unset"
toggle is the explicit opt-out. For `json`, `null` *is* `sysmissing` — there is
no way to store a JSON `null` value. A blank `path`/`number`/`date` therefore
never becomes a sentinel like `""` or `0`; it is stored as `sysmissing`, and a
date is always either a real date or `sysmissing` — never a placeholder like
`1970-01-01`.

`boolean` args are two-valued (`true`/`false`) and render as a `true`/`false`
drop-down; their `sysmissing` state is expressed through the same shared "unset"
toggle, not as a third drop-down value. Three-valued logic (true/false/unknown)
is deliberately **not** folded into `boolean` — it is a separate future cmdlet
family with its own naming prefix (see `docs/roadmap.md`).

Consequence for "unfinished": a *required* arg is considered missing when its
value is `sysmissing`, never when it is an empty-but-valid value. For example,
`select-field` with an empty field name is a complete rule — an empty string is
a valid `text` field name (Python `d[''] = 3` works) — and only an unset
(sysmissing) field name is missing.

## Folder aliases

A folder (group) may define aliases: `{ name, chain }` entries where `chain` is a
cmdlet chain whose output is the alias value. Aliases are inherited by sub-folders
(like a `with` statement): a rule inside a folder can see the aliases of every
ancestor folder, and the innermost definition wins.

A rule references an alias with the **`use-alias`** source cmdlet (short view
`@aliasname`), which emits the alias value — any scalar or compound value a
cmdlet can return, including `sysmissing`. `use-alias` can be the first cmdlet in
a chain (it produces a value with no piped input), so an alias can replace a
source reader, not just an argument value.

Aliases are resolved **lazily** — the first time a rule actually uses one — and
the result is cached under `(defining folder id, name)`, so every rule in the
folder (and its sub-folders) shares one value, and two sibling folders may define
an alias with the same name without colliding. An alias chain's own `use-alias`
references resolve against the *defining* folder's ancestors (lexical scoping),
so a chain of aliases runs outermost-first as needed.

## Remaining to implement

- Full *runtime* value objects for categoricals. The value-type *taxonomy* (names
  + a root `Value` base type + the scalar wrappers and the runtime
  `Block`/`Collection` classes) already exists as `src/cmdlets/value_types/`;
  until the categorical wrappers are added, categorical values flow as
  `Text`/`Collection` per the source readers.
- Source readers beyond `get-content-excel` and `get-content-mdd` (CSV, SPSS, DB,
  …) and the rest of the middle/terminal cmdlet set (`select-properties`,
  `to-string`, comparison-as-cmdlet `cmp-eq`/`cmp-ne`/…, …).
- Record/row naming in source readers (per "Row & column names") — required for
  name-based `select-item` on collections. `get-content-mdd` emits named
  collections; `get-content-excel` emits collections with provisional 1-based row
  names (no index-column detection yet); CSV/DB readers are not yet implemented.

