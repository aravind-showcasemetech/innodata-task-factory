# Add a `click.Duration` parameter type

Many command-line tools take a length of time: a timeout, a retry interval, a cache lifetime.
Today a Click command has to accept a string or an integer and parse it itself, usually with a
hand-written regex callback. Add a built-in parameter type so users can type `--timeout 1h30m`
and the command receives a `datetime.timedelta`.

## What to build

Add a new parameter type class `Duration` to `src/click/types.py` and export it from the
`click` package, so it is available as `click.Duration`.

- Signature: `Duration(min=None, max=None)`. Both arguments are optional; each is either
  `None` (no bound) or a `datetime.timedelta`. They are stored unchanged on the instance as the
  attributes `min` and `max`.
- It is a `click.ParamType` subclass whose `name` is `"duration"`.
- `repr(click.Duration())` is `"DURATION"`.
- `Duration(...).to_info_dict()` returns the usual parameter type info (so it contains
  `"param_type": "Duration"` and `"name": "duration"`) plus the keys `"min"` and `"max"`, holding
  the bounds given to the constructor (or `None`).

## Accepted values

`convert` turns a string into a `datetime.timedelta`:

- A value is one or more *parts* written directly one after another. Each part is a
  non-negative integer (ASCII digits `0`-`9`, leading zeros allowed) immediately followed by
  one unit letter:
  - `d`: days
  - `h`: hours
  - `m`: minutes
  - `s`: seconds
- Unit letters are case-insensitive (`"1H30M"` is the same as `"1h30m"`).
- Each unit may appear at most once, and units must appear in the order `d`, `h`, `m`, `s`
  (any unit may be left out).
- The result is the sum of the parts. Examples:
  - `"1h30m"` -> `timedelta(hours=1, minutes=30)`
  - `"45s"` -> `timedelta(seconds=45)`
  - `"2d3h"` -> `timedelta(days=2, hours=3)`
  - `"1d2h3m4s"` -> `timedelta(days=1, hours=2, minutes=3, seconds=4)`
  - `"0s"` -> `timedelta(0)`
  - `"90m"` -> `timedelta(minutes=90)` (values are not limited to a unit's normal range)
- A bare non-negative integer with no unit is a number of seconds: `"90"` ->
  `timedelta(seconds=90)`.
- If the value passed to `convert` is already a `datetime.timedelta` (for example a Python
  `default=timedelta(minutes=5)`), it is returned unchanged.

## Invalid values

Anything else fails the conversion (via `self.fail`, so it raises `click.BadParameter` and,
on the command line, exits with code 2) with the message, where `{value!r}` is the `repr` of the
value as given:

```
{value!r} is not a valid duration.
```

This includes, among others: units out of order (`"5m1h"`), a repeated unit (`"1h1h"`), the
empty string `""`, an unknown unit (`"1x"`), a sign (`"-5s"`, `"+5s"`), a decimal number
(`"1.5h"`), a unit without a number (`"h"`), any whitespace (`"1h 30m"`, `" 1h"`), and a value
too large to be represented by `timedelta`. Example message: `'5m1h' is not a valid duration.`

## Bounds

After a successful parse, the result is checked against the bounds. Bounds are inclusive (a
result equal to `min` or `max` is accepted).

- If `min` is set and the result is smaller than `min`, conversion fails with
  `{value!r} is shorter than the minimum duration {min}.`
- If `max` is set and the result is larger than `max`, conversion fails with
  `{value!r} is longer than the maximum duration {max}.`

Here `{value!r}` is the `repr` of the value as given and `{min}` / `{max}` is `str()` of the
bound timedelta. For example, with `min=timedelta(minutes=1)` the value `"30s"` fails with
`'30s' is shorter than the minimum duration 0:01:00.`, and with `max=timedelta(hours=1)` the
value `"2h"` fails with `'2h' is longer than the maximum duration 1:00:00.`

## Example

```python
@click.command()
@click.option("--timeout", type=click.Duration())
def cli(timeout):
    click.echo(repr(timeout))
```

- `cli --timeout 1h` passes `timedelta(hours=1)` to the callback.
- `cli --timeout abc` exits with code 2 and the output contains
  `Invalid value for '--timeout': 'abc' is not a valid duration.`

Add the new type to the documentation and changelog alongside the other parameter types.
Existing behaviour and existing tests must keep working.
