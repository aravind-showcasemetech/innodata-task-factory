import pytest

import click
from click.testing import CliRunner


def make_cli(json_kwargs=None, csv_kwargs=None, json_first=True):
    json_opt = click.option(
        "--json", "json_output", is_flag=True, **(json_kwargs or {})
    )
    csv_opt = click.option("--csv", is_flag=True, **(csv_kwargs or {}))

    def cb(json_output, csv):
        click.echo(f"json={json_output} csv={csv}")

    if json_first:
        cb = json_opt(csv_opt(cb))
    else:
        cb = csv_opt(json_opt(cb))

    return click.command()(cb)


MESSAGE = "Error: Option '--json' cannot be used together with '--csv'."


def test_attribute_is_tuple_and_defaults_to_empty():
    assert click.Option(["--a"], conflicts_with=["b", "c"]).conflicts_with == (
        "b",
        "c",
    )
    assert click.Option(["--a"]).conflicts_with == ()


def test_each_option_alone_is_accepted():
    cli = make_cli(json_kwargs={"conflicts_with": ["csv"]})
    runner = CliRunner()
    result = runner.invoke(cli, ["--json"])
    assert result.exit_code == 0, result.output
    assert result.output == "json=True csv=False\n"
    result = runner.invoke(cli, ["--csv"])
    assert result.exit_code == 0, result.output
    assert result.output == "json=False csv=True\n"


@pytest.mark.parametrize("json_first", [True, False])
@pytest.mark.parametrize("args", [["--json", "--csv"], ["--csv", "--json"]])
def test_conflict_any_order(json_first, args):
    cli = make_cli(json_kwargs={"conflicts_with": ["csv"]}, json_first=json_first)
    result = CliRunner().invoke(cli, args)
    assert result.exit_code == 2
    assert MESSAGE in result.output
    assert "json=" not in result.output


def test_declared_on_other_option_only():
    cli = make_cli(csv_kwargs={"conflicts_with": ["json_output"]})
    result = CliRunner().invoke(cli, ["--json", "--csv"])
    assert result.exit_code == 2
    assert "Error: Option '--csv' cannot be used together with '--json'." in (
        result.output
    )


def test_declared_on_both_reports_one_error():
    cli = make_cli(
        json_kwargs={"conflicts_with": ["csv"]},
        csv_kwargs={"conflicts_with": ["json_output"]},
    )
    result = CliRunner().invoke(cli, ["--csv", "--json"])
    assert result.exit_code == 2
    assert result.output.count("cannot be used together") == 1
    assert MESSAGE in result.output


def test_raises_usage_error():
    cli = make_cli(json_kwargs={"conflicts_with": ["csv"]})
    with pytest.raises(click.UsageError) as exc_info:
        cli.main(["--json", "--csv"], standalone_mode=False)
    assert exc_info.value.format_message() == (
        "Option '--json' cannot be used together with '--csv'."
    )


def test_environment_variable_counts():
    cli = make_cli(
        json_kwargs={"conflicts_with": ["csv"], "envvar": "T_JSON"},
        csv_kwargs={"envvar": "T_CSV"},
    )
    runner = CliRunner()
    result = runner.invoke(cli, ["--json"], env={"T_CSV": "1"})
    assert result.exit_code == 2
    assert MESSAGE in result.output
    result = runner.invoke(cli, [], env={"T_CSV": "1", "T_JSON": "1"})
    assert result.exit_code == 2
    assert MESSAGE in result.output


def test_default_and_default_map_do_not_conflict():
    cli = make_cli(
        json_kwargs={"conflicts_with": ["csv"]}, csv_kwargs={"default": True}
    )
    result = CliRunner().invoke(cli, ["--json"])
    assert result.exit_code == 0, result.output
    assert result.output == "json=True csv=True\n"

    cli = make_cli(json_kwargs={"conflicts_with": ["csv"]})
    result = CliRunner().invoke(cli, ["--csv"], default_map={"json_output": True})
    assert result.exit_code == 0, result.output
    assert result.output == "json=True csv=True\n"


def test_prompt_does_not_conflict():
    @click.command()
    @click.option("--name", prompt=True, conflicts_with=["verbose"])
    @click.option("--verbose", is_flag=True)
    def cli(name, verbose):
        click.echo(f"name={name} verbose={verbose}")

    result = CliRunner().invoke(cli, ["--verbose"], input="bob\n")
    assert result.exit_code == 0, result.output
    assert "name=bob verbose=True" in result.output


def test_first_conflicting_name_reported_and_argument_target():
    @click.command()
    @click.option("-a", "--alpha", is_flag=True, conflicts_with=["beta", "src"])
    @click.option("--beta", is_flag=True)
    @click.argument("src")
    def cli(alpha, beta, src):
        click.echo("ran")

    runner = CliRunner()
    result = runner.invoke(cli, ["-a", "--beta", "file"])
    assert result.exit_code == 2
    assert "Error: Option '-a' / '--alpha' cannot be used together with '--beta'." in (
        result.output
    )
    result = runner.invoke(cli, ["--alpha", "file"])
    assert result.exit_code == 2
    assert "Error: Option '-a' / '--alpha' cannot be used together with 'SRC'." in (
        result.output
    )


def test_unknown_parameter_raises_type_error():
    cli = make_cli(json_kwargs={"conflicts_with": ["csv", "nope"]})
    result = CliRunner().invoke(cli, [])
    assert isinstance(result.exception, TypeError)
    assert str(result.exception) == (
        "Option '--json' conflicts with unknown parameter 'nope'."
    )


def test_flag_name_is_not_a_parameter_name():
    cli = make_cli(json_kwargs={"conflicts_with": ["--csv"]})
    result = CliRunner().invoke(cli, ["--json"])
    assert isinstance(result.exception, TypeError)
    assert "unknown parameter '--csv'" in str(result.exception)


def test_skipped_during_resilient_parsing():
    cli = make_cli(json_kwargs={"conflicts_with": ["csv", "nope"]})
    ctx = cli.make_context("cli", ["--json", "--csv"], resilient_parsing=True)
    assert ctx.params == {"json_output": True, "csv": True}


def test_help_unchanged_and_info_dict():
    plain = make_cli()
    conflicting = make_cli(json_kwargs={"conflicts_with": ["csv"]})
    runner = CliRunner()
    assert (
        runner.invoke(conflicting, ["--help"]).output
        == runner.invoke(plain, ["--help"]).output
    )

    opt = click.Option(["--json"], is_flag=True, conflicts_with=("csv", "xml"))
    info = opt.to_info_dict()
    assert info["conflicts_with"] == ["csv", "xml"]
    assert "conflicts_with" not in click.Option(["--json"]).to_info_dict()
