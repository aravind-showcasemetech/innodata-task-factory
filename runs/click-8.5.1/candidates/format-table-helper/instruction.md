# Add `click.format_table` to render rows as an aligned plain-text table

CLI tools often list resources (files, jobs, users) in columns. Click has no public helper
for this: `HelpFormatter` only lays out two-column definition lists for help pages, so
command authors either pull in a third-party table library or hand-pad strings, which breaks
as soon as a cell is coloured with `click.style`. Add a small built-in helper that renders
rows as an aligned plain-text table.

## What to build

Add a function `format_table` to `src/click/formatting.py` and export it from the top-level
package, so it is available as `click.format_table`:

```python
def format_table(
    rows: Iterable[Sequence[Any]],
    headers: Sequence[Any] | None = None,
    align: Sequence[str] | None = None,
    sep: str = "  ",
) -> str: ...
```

- `rows` is an iterable (it may be a one-shot iterator such as a generator) of sequences.
  `headers`, `align` and `sep` may be passed positionally or by keyword.
- Every cell (including header cells) is converted to text with `str()`, so numbers,
  `None` and other objects are accepted.
- The function **returns** the table as a string; it does not print anything. Lines are
  joined with `"\n"` and there is no trailing newline.

## Layout rules

- The number of columns is the length of the longest row, or the length of `headers` if
  that is longer. Rows (and headers) shorter than that are padded with empty cells `""`.
- Each column's width is the maximum *display length* of all its cells, including the header
  cell. Display length ignores ANSI escape sequences, i.e. it is the length of the text as
  `click.unstyle` would leave it. A cell keeps its escape sequences in the output; only the
  padding is computed from its display length.
- Each cell is padded with spaces to its column's width, then the cells of a line are joined
  with `sep`.
- After that, trailing whitespace is removed from the end of every line (as `str.rstrip()`
  does). This applies to the header line, the dash line and every row line.

## Headers

When `headers` is not `None`, the output starts with two extra lines:

1. the header cells, laid out exactly like a row (same widths, alignment and `sep`);
2. for each column, a run of `-` characters as long as that column's width, joined with
   `sep`.

Then the rows follow. Example:

```python
click.format_table([("a", "10"), ("bbb", "2")], headers=("Name", "Size"))
```

returns

```
"Name  Size\n----  ----\na     10\nbbb   2"
```

## Alignment

`align` is an optional sequence with one entry per column, each being `"left"`, `"right"` or
`"center"`:

- `"left"` (the default): the cell is followed by padding spaces.
- `"right"`: the padding spaces are placed before the cell.
- `"center"`: the cell is padded on both sides exactly as `str.center(width)` would pad a
  string whose length is the cell's display length. For example a 1-character cell in a
  column of width 4 gets 1 space before and 2 after (`"a".center(4) == " a  "`), and a
  2-character cell in a column of width 5 gets 2 spaces before and 1 after
  (`"ab".center(5) == "  ab "`).

The alignment of a column applies to the header cell too. If `align` has fewer entries than
there are columns, the remaining columns are left-aligned; extra entries are ignored.

Every entry of `align` is validated, even entries beyond the number of columns. Any value
other than the three strings above raises `ValueError` with this exact message, where
`{value!r}` is the `repr` of the offending entry:

```
Invalid alignment {value!r}, expected 'left', 'right' or 'center'.
```

For example `align=["up"]` raises `ValueError("Invalid alignment 'up', expected 'left', 'right' or 'center'.")`.

## Empty input

- `rows` empty and `headers` is `None`: return `""`.
- `rows` empty and `headers` given: return only the header line and the dash line, e.g.
  `click.format_table([], headers=["ID", "Name"])` returns `"ID  Name\n--  ----"`.

Existing behaviour and existing tests must keep working (including `HelpFormatter` and
`click.wrap_text`).
