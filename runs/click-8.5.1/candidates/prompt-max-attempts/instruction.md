# Limit the number of invalid answers accepted by `click.prompt`

`click.prompt` re-asks forever when the answer cannot be converted (for example `abc` for an
integer) or when the confirmation value does not match. When input is piped from a broken
script that keeps sending bad lines, the command never ends. CLI authors want a prompt to give
up after a fixed number of bad answers and abort, as if the user had pressed Ctrl+C.

## What to build

### `click.prompt`

Add a keyword argument `max_attempts: int | None = None` to `click.prompt` (in
`src/click/termui.py`, including its typing overloads), after the existing arguments.

- `None` (the default) keeps today's behaviour: the prompt is repeated without limit.
- A value less than 1 (for example `0` or `-1`) raises
  `ValueError("'max_attempts' must be at least 1.")` immediately, before any prompt text is
  shown or any input is read.
- Otherwise it is the maximum number of **failed attempts** allowed.

An attempt is **failed** when either:

- converting the entered value (through `type` or `value_proc`) raises `click.UsageError`
  (this includes `click.BadParameter`), or
- `confirmation_prompt` is enabled and the confirmation value does not match the first value.

Empty input that is simply asked again because there is no default is **not** an attempt and
does not count. (When there is a default, empty input uses the default as today; if converting
that default fails, that counts as a failed attempt like any other conversion error.)

After each failed attempt the existing error message is still echoed exactly as today, for
example `Error: 'x' is not a valid integer.` or
`Error: The two entered values do not match.` (with the same hidden-input masking as today).

When the number of failed attempts reaches `max_attempts`, the prompt does not ask again.
Instead it echoes the line

```
Error: Too many invalid attempts.
```

(to stderr when `err=True`, otherwise to stdout, like the other prompt error messages) and
raises `click.Abort`. The message is echoed after the error message of the last failed attempt.

A valid answer given on the last allowed attempt is returned normally. With `max_attempts=1`,
a single failed attempt aborts.

### `click.Option`

Add a keyword argument `prompt_max_attempts: int | None = None` to `click.Option` (and so to
`@click.option`). Store it on the option as the attribute `prompt_max_attempts`. When the option
prompts for its value with `click.prompt`, pass it as `max_attempts`. The default `None` keeps
today's behaviour. Boolean flags that prompt with a yes/no confirmation are unaffected.
`Option.to_info_dict()` is unchanged.

When the prompt aborts inside a command run through `Command.main` (or `CliRunner.invoke`), the
usual abort handling applies: `Aborted!` is printed to stderr and the exit code is 1.

Existing behaviour and existing tests must keep working.

## Example

```python
@click.command()
@click.option("--count", type=int, prompt=True, prompt_max_attempts=3)
def cli(count):
    click.echo(count)
```

Piping the three lines `a`, `b`, `c` into `cli` prints `Error: 'a' is not a valid integer.`,
`Error: 'b' is not a valid integer.`, `Error: 'c' is not a valid integer.`, then
`Error: Too many invalid attempts.` and `Aborted!`, and exits with code 1.
