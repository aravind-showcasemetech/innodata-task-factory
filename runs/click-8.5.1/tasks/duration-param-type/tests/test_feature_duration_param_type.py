from datetime import timedelta

import pytest

import click
from click.testing import CliRunner


def make_cli(**duration_kwargs):
    seen = {}

    @click.command()
    @click.option("--timeout", type=click.Duration(**duration_kwargs))
    def cli(timeout):
        seen["timeout"] = timeout
        click.echo("ok")

    return cli, seen


def test_exported_name_and_repr():
    t = click.Duration()
    assert isinstance(t, click.ParamType)
    assert t.name == "duration"
    assert repr(t) == "DURATION"
    assert t.min is None and t.max is None


def test_option_end_to_end():
    cli, seen = make_cli()
    result = CliRunner().invoke(cli, ["--timeout", "1h"])
    assert result.exit_code == 0, result.output
    assert seen["timeout"] == timedelta(hours=1)
    assert isinstance(seen["timeout"], timedelta)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("1h30m", timedelta(hours=1, minutes=30)),
        ("45s", timedelta(seconds=45)),
        ("2d3h", timedelta(days=2, hours=3)),
        ("1d2h3m4s", timedelta(days=1, hours=2, minutes=3, seconds=4)),
        ("90m", timedelta(minutes=90)),
        ("0s", timedelta(0)),
        ("007m", timedelta(minutes=7)),
    ],
)
def test_valid_values_cli(value, expected):
    cli, seen = make_cli()
    result = CliRunner().invoke(cli, ["--timeout", value])
    assert result.exit_code == 0, result.output
    assert seen["timeout"] == expected


def test_units_are_case_insensitive():
    t = click.Duration()
    assert t.convert("1H30M", None, None) == timedelta(hours=1, minutes=30)
    assert t.convert("2D5S", None, None) == timedelta(days=2, seconds=5)


def test_bare_integer_is_seconds():
    cli, seen = make_cli()
    result = CliRunner().invoke(cli, ["--timeout", "90"])
    assert result.exit_code == 0, result.output
    assert seen["timeout"] == timedelta(seconds=90)
    assert click.Duration().convert("0", None, None) == timedelta(0)


@pytest.mark.parametrize(
    "value",
    [
        "5m1h",
        "1h1h",
        "",
        "1x",
        "-5s",
        "+5s",
        "1.5h",
        "h",
        "1h 30m",
        " 1h",
        "abc",
        "99999999999999d",
    ],
)
def test_invalid_values_raise_bad_parameter(value):
    with pytest.raises(click.BadParameter) as exc_info:
        click.Duration().convert(value, None, None)
    assert exc_info.value.message == f"{value!r} is not a valid duration."


def test_invalid_value_cli_message_and_exit_code():
    cli, seen = make_cli()
    result = CliRunner().invoke(cli, ["--timeout", "abc"])
    assert result.exit_code == 2
    assert "Invalid value for '--timeout': 'abc' is not a valid duration." in (
        result.output
    )
    assert "timeout" not in seen


def test_out_of_order_cli_message():
    cli, _ = make_cli()
    result = CliRunner().invoke(cli, ["--timeout", "5m1h"])
    assert result.exit_code == 2
    assert "'5m1h' is not a valid duration." in result.output


def test_timedelta_is_returned_unchanged():
    value = timedelta(minutes=5, microseconds=3)
    assert click.Duration().convert(value, None, None) is value

    seen = {}

    @click.command()
    @click.option("--timeout", type=click.Duration(), default=timedelta(minutes=5))
    def cli(timeout):
        seen["timeout"] = timeout

    result = CliRunner().invoke(cli, [])
    assert result.exit_code == 0, result.output
    assert seen["timeout"] == timedelta(minutes=5)


def test_minimum_bound():
    cli, seen = make_cli(min=timedelta(minutes=1))
    result = CliRunner().invoke(cli, ["--timeout", "30s"])
    assert result.exit_code == 2
    assert "'30s' is shorter than the minimum duration 0:01:00." in result.output

    result = CliRunner().invoke(cli, ["--timeout", "60s"])
    assert result.exit_code == 0, result.output
    assert seen["timeout"] == timedelta(minutes=1)


def test_maximum_bound():
    cli, seen = make_cli(max=timedelta(hours=1))
    result = CliRunner().invoke(cli, ["--timeout", "2h"])
    assert result.exit_code == 2
    assert "'2h' is longer than the maximum duration 1:00:00." in result.output

    result = CliRunner().invoke(cli, ["--timeout", "1h"])
    assert result.exit_code == 0, result.output
    assert seen["timeout"] == timedelta(hours=1)


def test_bound_messages_direct():
    t = click.Duration(min=timedelta(days=1), max=timedelta(days=2, hours=12))
    with pytest.raises(click.BadParameter) as exc_info:
        t.convert("23h", None, None)
    assert exc_info.value.message == (
        "'23h' is shorter than the minimum duration 1 day, 0:00:00."
    )
    with pytest.raises(click.BadParameter) as exc_info:
        t.convert("3d", None, None)
    assert exc_info.value.message == (
        "'3d' is longer than the maximum duration 2 days, 12:00:00."
    )
    assert t.convert("1d", None, None) == timedelta(days=1)
    assert t.convert("2d12h", None, None) == timedelta(days=2, hours=12)


def test_info_dict():
    info = click.Duration().to_info_dict()
    assert info["param_type"] == "Duration"
    assert info["name"] == "duration"
    assert info["min"] is None
    assert info["max"] is None

    lo, hi = timedelta(seconds=5), timedelta(hours=2)
    info = click.Duration(min=lo, max=hi).to_info_dict()
    assert info["min"] == lo
    assert info["max"] == hi
    assert info["param_type"] == "Duration"
