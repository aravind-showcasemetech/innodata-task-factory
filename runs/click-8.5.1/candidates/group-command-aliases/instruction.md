# Support alternative names (aliases) for subcommands in a `Group`

CLI authors often want short forms of subcommands: `mytool rm` for `mytool remove`, `mytool ls`
for `mytool list`. Today the only way to get this in Click is to register the same command a
second time under another name (and hide it), which duplicates entries, breaks the help listing
and makes "did you mean" suggestions confusing. Add first-class aliases to commands, which a
`Group` understands when dispatching, completing and printing help.

## What to build

### `Command(aliases=...)`

`click.Command.__init__` accepts a new keyword argument `aliases: Sequence[str] | None = None`,
added after the existing arguments.

- The value is stored as a tuple on the `aliases` attribute, in the given order. `None` (the
  default) is stored as the empty tuple `()`.
- Because `Group` and the `@command` / `@group` decorators pass extra keyword arguments through
  to the class, `@cli.command("remove", aliases=["rm", "del"])`, `@click.command(aliases=...)`
  and `click.Group("name", aliases=...)` all work.
- `Command.to_info_dict()` is unchanged (it does not report aliases).

### Resolving aliases in a `Group`

- `Group.get_command(ctx, name)` first looks `name` up in `group.commands` exactly as today. If
  that finds nothing, it returns the registered command (a value of `group.commands`) whose
  `aliases` contain `name`, or `None` if there is none. So `get_command(ctx, "rm")` returns the
  very same `Command` object as `get_command(ctx, "remove")`.
- Invoking the group with an alias runs the command exactly as its primary name would (same
  callback, same parameters, works in `chain=True` groups and with `token_normalize_func` as a
  primary name does).
- In the sub-context created for the command, `ctx.info_name` is the name the user typed (the
  alias), so the subcommand's usage line reads e.g. `Usage: cli rm [OPTIONS] ...`, while
  `ctx.command.name` stays the primary name (e.g. `"remove"`). The parent's
  `ctx.invoked_subcommand` is likewise the name as typed.
- `Group.list_commands(ctx)` is unchanged: it returns only the keys of `group.commands`
  (primary names), sorted. Aliases are never separate entries.
- `Group.commands` keeps only the primary names as keys; aliases are not inserted into it.

### Help listing

In the group's help page, in the "Commands" section, a command that has aliases is shown as its
listed name followed by a space and its aliases, in declared order, separated by `", "` and
wrapped in parentheses:

```
Commands:
  list              List items.
  remove (rm, del)  Remove an item.
```

(i.e. the first column for that row is exactly `remove (rm, del)`; column alignment follows the
normal help formatter.) Commands without aliases are shown as before. Hidden commands remain
completely absent from the listing, including their aliases.

### Duplicate names

`Group.add_command(cmd, name=None)` (and therefore the `@group.command()` / `@group.group()`
decorators) checks the name the command is being registered under and every alias of `cmd`
against the names already in use in the group. A name is "in use" if it is a key of
`group.commands` or an alias of any command registered in the group. If there is a clash, it
raises:

```
ValueError("Command name or alias {name!r} is already used in group {group!r}.")
```

where `{name}` is the first clashing name (checking the registration name first, then the aliases
in declared order) and `{group}` is the group's `name` attribute (so for a group named `cli`
the message is `Command name or alias 'rm' is already used in group 'cli'.`). Nothing is
registered when the error is raised.

Rules for the check:

- Registering a command under a name that is already a key of `group.commands` still simply
  replaces that entry, as today. The entry being replaced (and its aliases) is not considered
  "in use" for the check, so re-adding a command (with its aliases) under its own name works.
- It is an error if the registration name equals an alias of another registered command, or if
  any alias of the new command equals a key or alias of another registered command.
- It is also an error if the new command's own names repeat: an alias equal to the registration
  name, or the same alias listed twice. The message names the repeated value.
- Groups built with the `commands=` constructor argument, or by assigning into `group.commands`
  directly, are not checked; lookup still follows the rules above (a primary name wins over an
  alias).

### Shell completion

When completing a subcommand name of a group, the candidates are, for each visible (not hidden)
command in `list_commands` order, its listed name followed by its aliases in declared order,
keeping only those that start with the incomplete value. Each alias completion item carries the
same help text as the command's primary item. Hidden commands offer neither their name nor their
aliases. The same applies to completing the next command in a chained group.

### Unknown commands

A name that is neither a command name nor an alias still fails with exit code 2 and
`Error: No such command 'x'.`. The "Did you mean ..." suggestion (computed as today with `difflib.get_close_matches`)
considers aliases as well as primary names as possibilities, so typing `rmm` when `rm` is an alias
of `remove` (and no other name is close) prints `Error: No such command 'rmm'. Did you mean 'rm'?`.

Existing behaviour and existing tests must keep working.

## Example

```python
@click.group()
def cli():
    pass

@cli.command("remove", aliases=["rm", "del"])
@click.argument("item")
def remove(item):
    """Remove an item."""
    click.echo(f"removed {item}")
```

`cli rm foo` prints `removed foo`; `cli rm --help` starts with `Usage: cli rm [OPTIONS] ITEM`;
`cli --help` lists `remove (rm, del)  Remove an item.`; adding another command named `del` to
`cli` raises `ValueError: Command name or alias 'del' is already used in group 'cli'.`
