# Restrict `click.Path` to a set of file extensions

Command-line tools often take a file that must be of a certain kind: a `.json` config, a `.csv`
export, a `.tar.gz` backup. Today a Click command has to check the file name itself after
parsing. Add this check to `click.Path` so a wrong file is reported as a normal usage error.

## What to build

Add a keyword argument `extensions` to `click.Path`, after the existing arguments, defaulting to
`None`.

- `None` (the default) means no extension check, exactly as today.
- Otherwise it is an iterable of strings. Each entry is normalised: surrounding whitespace is
  removed, it is lower-cased, and a leading `.` is added if missing (`"json"`, `".JSON"` and
  `" json "` all become `".json"`). The normalised entries are stored, in the given order, as a
  tuple on the type's `extensions` attribute.
- Raise `ValueError` when constructing the type if the iterable is empty, or if any entry is
  empty once normalised (for example `""`, `"."` or `"  "`).

## How values are checked

- A value is accepted when its file name (the last path component), lower-cased, ends with one of
  the extensions **and** is longer than that extension. So `.tar.gz` accepts `backup.tar.gz` but
  not `backup.gz`, and a file named just `.json` is rejected for `.json`.
- The check applies whether or not the path exists. A path that does not exist and is allowed to
  not exist (`exists=False`) is still checked.
- An existing directory is never checked.
- The value `-`, when accepted because of `allow_dash=True`, is never checked.
- The check runs after the existing checks (exists, file or directory, readable, writable,
  executable), so their errors keep priority.
- A rejected value fails like the other `Path` checks, with exit code 2 and this message, where
  `{name}` is the type's name in title case (`Path`, `File` or `Directory`, as in the existing
  messages), `{filename}` is the value as given, and the extensions are the normalised ones joined
  with `", "`:

  ```
  {name} '{filename}' must end with one of: .json, .yaml.
  ```

The accepted value is converted exactly as before (`path_type`, `resolve_path` and so on are
unchanged). `Path.to_info_dict()` is unchanged. Existing behaviour and tests must keep working.

## Example

```python
@click.command()
@click.argument("config", type=click.Path(exists=True, extensions=["json", "yaml"]))
def cli(config):
    ...
```

`cli notes.txt` (an existing file) exits with code 2 and prints
`Error: Invalid value for 'CONFIG': Path 'notes.txt' must end with one of: .json, .yaml.`
