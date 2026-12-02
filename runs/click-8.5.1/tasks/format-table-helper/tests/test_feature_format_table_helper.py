import pytest

import click
from click.testing import CliRunner


def make_cli(rows, **kwargs):
    @click.command()
    def cli():
        click.echo(click.format_table(rows, **kwargs))

    return cli


def test_exported_and_returns_string_without_printing(capsys):
    from click.formatting import format_table

    assert click.format_table is format_table
    out = click.format_table([("a", "b")])
    assert out == "a  b"
    assert capsys.readouterr().out == ""


def test_headers_example_through_cli():
    cli = make_cli([("a", "10"), ("bbb", "2")], headers=("Name", "Size"))
    result = CliRunner().invoke(cli, [])
    assert result.exit_code == 0, result.output
    assert result.output == "Name  Size\n----  ----\na     10\nbbb   2\n"


def test_no_trailing_newline_and_cells_converted_with_str():
    out = click.format_table([(1, None), (2.5, True)])
    assert out == "1    None\n2.5  True"
    assert not out.endswith("\n")


def test_rows_may_be_a_generator():
    rows = ((str(i), "x" * i) for i in range(1, 4))
    assert click.format_table(rows, headers=["n", "xs"]) == (
        "n  xs\n-  ---\n1  x\n2  xx\n3  xxx"
    )


def test_column_width_includes_header():
    out = click.format_table([("a", "b")], headers=("LongHeader", "H"))
    assert out == "LongHeader  H\n----------  -\na           b"


def test_ansi_sequences_ignored_when_measuring():
    red = click.style("red", fg="red")
    out = click.format_table([(red, "1"), ("green", "2")])
    lines = out.split("\n")
    assert lines[0] == red + "    1"
    assert lines[1] == "green  2"
    assert click.unstyle(out) == "red    1\ngreen  2"


def test_custom_separator_through_cli():
    cli = make_cli([("a", "bb", "c"), ("ddd", "e", "f")], sep=" | ")
    result = CliRunner().invoke(cli, [])
    assert result.exit_code == 0, result.output
    assert result.output == "a   | bb | c\nddd | e  | f\n"


def test_trailing_whitespace_stripped_on_every_line():
    out = click.format_table([("a", ""), ("bbbb", "x  ")], headers=("h", ""), sep=" | ")
    assert out == "h    |\n---- | ---\na    |\nbbbb | x"
    assert all(line == line.rstrip() for line in out.split("\n"))


def test_right_alignment_applies_to_header():
    out = click.format_table(
        [("a", "5"), ("bb", "100")],
        headers=("Name", "N"),
        align=["left", "right"],
    )
    assert out == "Name    N\n----  ---\na       5\nbb    100"


def test_center_alignment_matches_str_center():
    out = click.format_table(
        [("a", "ab", "z"), ("dddd", "eeeee", "z")], align=("center", "center")
    )
    assert out == " a      ab   z\ndddd  eeeee  z"


def test_center_alignment_with_ansi_cell():
    cell = click.style("ab", bold=True)
    out = click.format_table([(cell, "|"), ("ccccc", "|")], align=["center"])
    assert out.split("\n")[0] == "  " + cell + " " + "  |"


def test_short_rows_padded_and_missing_align_is_left():
    out = click.format_table([("1", "22", "333"), ("4",), ("55", "6")], align=["right"])
    assert out == " 1  22  333\n 4\n55  6"


def test_headers_shorter_or_longer_than_rows():
    assert click.format_table([("a", "b", "c")], headers=("H",)) == (
        "H\n-  -  -\na  b  c"
    )
    assert click.format_table([("a",)], headers=("H1", "H2")) == ("H1  H2\n--  --\na")


@pytest.mark.parametrize(
    ("align", "bad"),
    [(["up"], "'up'"), (["left", "Right"], "'Right'"), ([None], "None")],
)
def test_invalid_alignment_raises(align, bad):
    with pytest.raises(ValueError) as excinfo:
        click.format_table([("a", "b")], align=align)
    assert str(excinfo.value) == (
        f"Invalid alignment {bad}, expected 'left', 'right' or 'center'."
    )


def test_invalid_alignment_beyond_columns_raises_and_extra_ignored():
    assert click.format_table([("a", "b")], align=["right", "left", "center"]) == (
        "a  b"
    )
    with pytest.raises(ValueError, match="Invalid alignment 'middle'"):
        click.format_table([("a",)], align=["left", "middle"])


def test_empty_rows():
    assert click.format_table([]) == ""
    assert click.format_table(iter(())) == ""
    assert click.format_table([], headers=["ID", "Name"]) == "ID  Name\n--  ----"


def test_invalid_alignment_reported_from_command():
    cli = make_cli([("a",)], align=["diagonal"])
    result = CliRunner().invoke(cli, [])
    assert result.exit_code == 1
    assert isinstance(result.exception, ValueError)
    assert str(result.exception) == (
        "Invalid alignment 'diagonal', expected 'left', 'right' or 'center'."
    )
