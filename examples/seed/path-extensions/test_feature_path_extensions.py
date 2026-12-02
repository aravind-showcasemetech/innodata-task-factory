import os

import pytest

import click
from click.testing import CliRunner


def make_cli(**path_kwargs):
    @click.command()
    @click.argument("target", type=click.Path(**path_kwargs))
    def cli(target):
        click.echo(f"ok:{target}")

    return cli


def test_matching_extension_is_accepted(tmp_path):
    f = tmp_path / "data.json"
    f.write_text("{}")
    result = CliRunner().invoke(make_cli(extensions=[".json"]), [str(f)])
    assert result.exit_code == 0, result.output
    assert result.output == f"ok:{f}\n"


def test_other_extension_is_rejected_with_message(tmp_path):
    f = tmp_path / "data.txt"
    f.write_text("x")
    result = CliRunner().invoke(make_cli(extensions=[".json", ".yaml"]), [str(f)])
    assert result.exit_code == 2
    assert f"Path '{f}' must end with one of: .json, .yaml." in result.output


def test_comparison_ignores_case(tmp_path):
    f = tmp_path / "REPORT.JSON"
    f.write_text("{}")
    result = CliRunner().invoke(make_cli(extensions=["Json"]), [str(f)])
    assert result.exit_code == 0, result.output


def test_leading_dot_is_optional_and_extensions_are_normalized():
    t = click.Path(extensions=["json", ".YAML", " toml "])
    assert t.extensions == (".json", ".yaml", ".toml")


def test_default_is_no_check(tmp_path):
    t = click.Path()
    assert t.extensions is None
    f = tmp_path / "anything.bin"
    f.write_text("x")
    result = CliRunner().invoke(make_cli(), [str(f)])
    assert result.exit_code == 0


def test_multi_part_extension(tmp_path):
    good = tmp_path / "backup.tar.gz"
    good.write_text("x")
    bad = tmp_path / "backup.gz"
    bad.write_text("x")
    cli = make_cli(extensions=[".tar.gz"])
    assert CliRunner().invoke(cli, [str(good)]).exit_code == 0
    assert CliRunner().invoke(cli, [str(bad)]).exit_code == 2


def test_name_equal_to_extension_is_rejected(tmp_path):
    f = tmp_path / ".json"
    f.write_text("{}")
    result = CliRunner().invoke(make_cli(extensions=[".json"]), [str(f)])
    assert result.exit_code == 2


def test_missing_path_is_still_checked(tmp_path):
    cli = make_cli(extensions=[".csv"])
    assert CliRunner().invoke(cli, [str(tmp_path / "out.csv")]).exit_code == 0
    result = CliRunner().invoke(cli, [str(tmp_path / "out.xlsx")])
    assert result.exit_code == 2
    assert "must end with one of: .csv." in result.output


def test_existing_directory_is_not_checked(tmp_path):
    d = tmp_path / "folder"
    d.mkdir()
    result = CliRunner().invoke(make_cli(extensions=[".json"]), [str(d)])
    assert result.exit_code == 0, result.output


def test_dash_is_not_checked_when_allowed():
    cli = make_cli(extensions=[".json"], allow_dash=True)
    result = CliRunner().invoke(cli, ["-"])
    assert result.exit_code == 0
    assert result.output == "ok:-\n"


def test_file_type_name_used_in_message(tmp_path):
    f = tmp_path / "notes.md"
    f.write_text("x")
    cli = make_cli(extensions=[".txt"], dir_okay=False)
    result = CliRunner().invoke(cli, [str(f)])
    assert result.exit_code == 2
    assert f"File '{f}' must end with one of: .txt." in result.output


@pytest.mark.parametrize("bad", [[], [""], ["."], ["  "]])
def test_empty_extension_list_or_entry_is_an_error(bad):
    with pytest.raises(ValueError):
        click.Path(extensions=bad)


def test_works_with_path_type(tmp_path):
    import pathlib

    seen = {}

    @click.command()
    @click.option(
        "--out", type=click.Path(path_type=pathlib.Path, extensions=[".log"])
    )
    def cli(out):
        seen["out"] = out

    target = tmp_path / "run.log"
    result = CliRunner().invoke(cli, ["--out", os.fspath(target)])
    assert result.exit_code == 0, result.output
    assert seen["out"] == target
    assert isinstance(seen["out"], pathlib.Path)
