import pytest

import click
from click.testing import CliRunner


def make_cli(**group_kwargs):
    @click.group(**group_kwargs)
    def cli():
        pass

    @cli.command("remove", aliases=["rm", "del"])
    @click.argument("item")
    def remove(item):
        """Remove an item."""
        ctx = click.get_current_context()
        click.echo(f"removed {item} as {ctx.info_name} ({ctx.command.name})")
        return f"removed {item}"

    @cli.command("list")
    def list_():
        """List items."""
        click.echo("listing")
        return "listed"

    return cli


def completions(cli, args, incomplete):
    from click.shell_completion import ShellComplete

    comp = ShellComplete(cli, {}, cli.name, "_CLICK_COMPLETE")
    return [(c.value, c.help) for c in comp.get_completions(args, incomplete)]


def test_aliases_attribute_default_and_tuple():
    assert click.Command("plain").aliases == ()
    assert click.Command("plain", aliases=None).aliases == ()
    cmd = click.Command("remove", aliases=["rm", "del"])
    assert cmd.aliases == ("rm", "del")
    assert isinstance(cmd.aliases, tuple)
    assert click.Group("g", aliases=["gg"]).aliases == ("gg",)


def test_decorator_passes_aliases():
    cli = make_cli()
    assert cli.commands["remove"].aliases == ("rm", "del")
    assert cli.commands["list"].aliases == ()


@pytest.mark.parametrize("name", ["remove", "rm", "del"])
def test_invoke_by_primary_name_or_alias(name):
    result = CliRunner().invoke(make_cli(), [name, "foo"])
    assert result.exit_code == 0, result.output
    assert result.output == f"removed foo as {name} (remove)\n"


def test_get_command_returns_same_object():
    cli = make_cli()
    ctx = click.Context(cli)
    primary = cli.get_command(ctx, "remove")
    assert primary is not None
    assert cli.get_command(ctx, "rm") is primary
    assert cli.get_command(ctx, "del") is primary
    assert cli.get_command(ctx, "nope") is None


def test_list_commands_only_primary_names():
    cli = make_cli()
    assert cli.list_commands(click.Context(cli)) == ["list", "remove"]
    assert sorted(cli.commands) == ["list", "remove"]


def test_usage_uses_alias_as_info_name():
    result = CliRunner().invoke(make_cli(), ["rm", "--help"])
    assert result.exit_code == 0, result.output
    assert result.output.startswith("Usage: cli rm [OPTIONS] ITEM\n")


def test_help_lists_aliases_in_parentheses():
    result = CliRunner().invoke(make_cli(), ["--help"])
    assert result.exit_code == 0, result.output
    assert "Commands:\n" in result.output
    assert "  remove (rm, del)  Remove an item.\n" in result.output
    assert "  list              List items.\n" in result.output
    # aliases are not listed as their own rows
    lines = [line.strip() for line in result.output.splitlines()]
    assert not any(line.startswith(("rm ", "del ")) for line in lines)


def test_hidden_command_aliases_not_in_help():
    @click.group()
    def cli():
        pass

    @cli.command("secret", aliases=["sss"], hidden=True)
    def secret():
        click.echo("secret ran")

    @cli.command("shown")
    def shown():
        pass

    result = CliRunner().invoke(cli, ["--help"])
    assert result.exit_code == 0
    assert "secret" not in result.output
    assert "sss" not in result.output
    # still invocable by alias
    result = CliRunner().invoke(cli, ["sss"])
    assert result.exit_code == 0
    assert result.output == "secret ran\n"


def test_duplicate_alias_of_existing_name_raises():
    cli = make_cli()

    with pytest.raises(ValueError) as exc_info:

        @cli.command("lst", aliases=["ls", "list"])
        def lst():
            pass

    assert str(exc_info.value) == (
        "Command name or alias 'list' is already used in group 'cli'."
    )
    assert "lst" not in cli.commands
    assert cli.get_command(click.Context(cli), "ls") is None


def test_duplicate_name_equal_to_existing_alias_raises():
    cli = make_cli()

    with pytest.raises(ValueError) as exc_info:
        cli.add_command(click.Command("delete"), "del")

    assert str(exc_info.value) == (
        "Command name or alias 'del' is already used in group 'cli'."
    )
    assert "del" not in cli.commands


def test_duplicate_alias_of_existing_alias_raises():
    cli = make_cli()

    with pytest.raises(ValueError) as exc_info:
        cli.add_command(click.Command("erase", aliases=["er", "rm"]))

    assert str(exc_info.value) == (
        "Command name or alias 'rm' is already used in group 'cli'."
    )
    assert "erase" not in cli.commands


def test_repeated_names_within_one_command_raise():
    group = click.Group("tool")

    with pytest.raises(ValueError) as exc_info:
        group.add_command(click.Command("go", aliases=["g", "go"]))
    assert str(exc_info.value) == (
        "Command name or alias 'go' is already used in group 'tool'."
    )

    with pytest.raises(ValueError) as exc_info:
        group.add_command(click.Command("run", aliases=["r", "r"]))
    assert str(exc_info.value) == (
        "Command name or alias 'r' is already used in group 'tool'."
    )
    assert group.commands == {}


def test_replacing_same_name_is_still_allowed():
    group = click.Group("tool")
    first = click.Command("remove", aliases=["rm"])
    group.add_command(first)
    group.add_command(first)
    second = click.Command("remove", aliases=["rm", "del"])
    group.add_command(second)
    ctx = click.Context(group)
    assert group.commands == {"remove": second}
    assert group.get_command(ctx, "del") is second
    assert group.get_command(ctx, "rm") is second


def test_shell_completion_offers_aliases():
    cli = make_cli()
    assert completions(cli, [], "") == [
        ("list", "List items."),
        ("remove", "Remove an item."),
        ("rm", "Remove an item."),
        ("del", "Remove an item."),
    ]
    assert completions(cli, [], "r") == [
        ("remove", "Remove an item."),
        ("rm", "Remove an item."),
    ]
    assert completions(cli, [], "d") == [("del", "Remove an item.")]


def test_shell_completion_hides_hidden_aliases():
    @click.group()
    def cli():
        pass

    cli.add_command(click.Command("secret", aliases=["sx"], hidden=True))
    cli.add_command(click.Command("show", aliases=["sh"]))
    assert [v for v, _ in completions(cli, [], "s")] == ["show", "sh"]


def test_unknown_command_suggests_alias():
    result = CliRunner().invoke(make_cli(), ["rmm"])
    assert result.exit_code == 2
    assert "Error: No such command 'rmm'. Did you mean 'rm'?" in result.output

    result = CliRunner().invoke(make_cli(), ["zzz"])
    assert result.exit_code == 2
    assert "Error: No such command 'zzz'.\n" in result.output


def test_alias_in_chained_group():
    cli = make_cli(chain=True)
    result = CliRunner().invoke(cli, ["rm", "a", "list", "del", "b"])
    assert result.exit_code == 0, result.output
    assert result.output == (
        "removed a as rm (remove)\nlisting\nremoved b as del (remove)\n"
    )
