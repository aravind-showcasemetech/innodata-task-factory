# Declare mutually exclusive options with `conflicts_with`

CLI authors often have options that must not be combined, such as `--json` and `--csv`
output formats. Today they write a callback that looks at other parameters, and that
callback depends on the order in which parameters are processed. Add a `conflicts_with`
argument to `click.Option` so the conflict is declared in the decorator and Click reports
it as a normal usage error.

## What to build

Add a keyword argument `conflicts_with: Sequence[str] | None = None` to `click.Option`
(and so to `@click.option`).

- It is a sequence of parameter **names**: the Python identifiers that the parameters are
  stored under in `ctx.params` (for example `"csv"` or `"json_output"`), not flags such as
  `"--csv"`.
- The value is stored as a tuple on the option's `conflicts_with` attribute, in the given
  order. `None` (the default) is stored as an empty tuple `()`.
- An option with an empty `conflicts_with` behaves exactly as today.

## When a conflict is reported

The check runs while the command parses its arguments, **after all parameters of the
command have been processed** (after their values were converted and their callbacks ran).
So it works whatever the declaration order of the options and whatever the order in which
they appear on the command line. Errors from individual parameter values are therefore
reported before any conflict.

For a parameter, "explicitly given" means that `ctx.get_parameter_source(name)` is
`ParameterSource.COMMANDLINE` or `ParameterSource.ENVIRONMENT`. Values that come from
`DEFAULT`, `DEFAULT_MAP` or `PROMPT` (or a parameter with no source) never cause a conflict.

The options of the command are checked one after another in the order of
`command.get_params(ctx)` (the order of the decorators, top to bottom). For each option
with a non-empty `conflicts_with`:

1. Every name in `conflicts_with` must be the name of a parameter of the same command
   (an option or an argument). If a name is not, raise
   `TypeError("Option {this} conflicts with unknown parameter '{name}'.")`. This happens
   whenever the command is invoked (parsed), whether or not any option was given.
2. If the option itself was explicitly given, go through `conflicts_with` in its declared
   order and stop at the first parameter that was also explicitly given. Fail with a
   `click.UsageError` (exit code 2 when run in standalone mode) with this message:

   ```
   Option {this} cannot be used together with {other}.
   ```

Only the first conflict found is reported, so declaring the conflict on both options
(`--json` lists `csv` and `--csv` lists `json`) still produces exactly one error, the one
for the option that comes first in `command.get_params(ctx)`. Declaring it on only one of
the two options is enough to reject the combination in any command-line order.

`{this}` and `{other}` are the parameters' display names exactly as Click shows them in
other error messages, which is the return value of `param.get_error_hint(ctx)`. For an
option declared as `--json` that is `'--json'` (with the quotes), so the message is:

```
Error: Option '--json' cannot be used together with '--csv'.
```

For an option with several flags, such as `-j/--json`, it is `'-j' / '--json'`.

When `ctx.resilient_parsing` is true (for example during shell completion), the whole
check is skipped, including the unknown-name `TypeError`.

## Other details

- Help output is unchanged.
- `Option.to_info_dict()` includes the key `"conflicts_with"` with the names as a **list**
  when `conflicts_with` is not empty. When it is empty the key is absent, so the info dict
  of existing options is unchanged.

Existing behaviour and existing tests must keep working.

## Example

```python
@click.command()
@click.option("--json", "json_output", is_flag=True, conflicts_with=["csv"])
@click.option("--csv", is_flag=True, envvar="OUT_CSV")
def export(json_output, csv):
    ...
```

- `export --json` and `export --csv` work.
- `export --csv --json` exits with code 2 and prints
  `Error: Option '--json' cannot be used together with '--csv'.`
- `OUT_CSV=1 export --json` fails the same way.
