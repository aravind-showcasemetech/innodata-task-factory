import pytest

import click
from click.testing import CliRunner


def make_prompt_cli(**prompt_kwargs):
    @click.command()
    def cli():
        value = click.prompt("Value", **prompt_kwargs)
        click.echo(f"got:{value!r}")

    return cli


def test_valid_answer_after_failures_is_returned():
    cli = make_prompt_cli(type=int, max_attempts=3)
    result = CliRunner().invoke(cli, input="a\nb\n7\n")
    assert result.exit_code == 0, result.output
    assert "got:7" in result.output
    assert result.output.count("is not a valid integer.") == 2
    assert "Too many invalid attempts." not in result.output


def test_aborts_after_max_attempts_conversion_errors():
    cli = make_prompt_cli(type=int, max_attempts=3)
    result = CliRunner().invoke(cli, input="a\nb\nc\n7\n")
    assert result.exit_code == 1
    assert "Error: 'a' is not a valid integer." in result.output
    assert "Error: 'b' is not a valid integer." in result.output
    assert "Error: 'c' is not a valid integer." in result.output
    assert "Error: Too many invalid attempts." in result.output
    assert "Aborted!" in result.output
    assert "got:" not in result.output
    # The final message comes after the last conversion error.
    assert result.output.index("'c' is not a valid integer.") < result.output.index(
        "Too many invalid attempts."
    )
    # The prompt is not shown a fourth time.
    assert result.output.count("Value: ") == 3


def test_max_attempts_one_aborts_on_first_failure():
    cli = make_prompt_cli(type=int, max_attempts=1)
    result = CliRunner().invoke(cli, input="x\n5\n")
    assert result.exit_code == 1
    assert "Error: 'x' is not a valid integer." in result.output
    assert "Error: Too many invalid attempts." in result.output
    assert result.output.count("Value: ") == 1


def test_direct_prompt_raises_abort(monkeypatch):
    answers = iter(["a", "b"])
    monkeypatch.setattr(click.termui, "visible_prompt_func", lambda _: next(answers))
    echoed = []
    monkeypatch.setattr(
        click.termui, "echo", lambda message=None, **kw: echoed.append(message)
    )
    with pytest.raises(click.Abort):
        click.prompt("Number", type=int, max_attempts=2)
    assert echoed[-1] == "Error: Too many invalid attempts."
    assert echoed[-2] == "Error: 'b' is not a valid integer."


@pytest.mark.parametrize("bad", [0, -1])
def test_max_attempts_below_one_raises_value_error(monkeypatch, bad):
    def fail_prompt(_):
        raise AssertionError("prompted")

    monkeypatch.setattr(click.termui, "visible_prompt_func", fail_prompt)
    with pytest.raises(ValueError) as exc_info:
        click.prompt("Number", type=int, max_attempts=bad)
    assert str(exc_info.value) == "'max_attempts' must be at least 1."


def test_value_error_before_prompt_text_shown():
    cli = make_prompt_cli(max_attempts=0)
    result = CliRunner().invoke(cli, input="x\n")
    assert isinstance(result.exception, ValueError)
    assert str(result.exception) == "'max_attempts' must be at least 1."
    assert "Value" not in result.output


def test_empty_input_does_not_count():
    cli = make_prompt_cli(type=int, max_attempts=2)
    result = CliRunner().invoke(cli, input="\n\n\nx\n\n\n4\n")
    assert result.exit_code == 0, result.output
    assert "got:4" in result.output
    assert "Too many invalid attempts." not in result.output


def test_invalid_default_counts_as_attempt():
    cli = make_prompt_cli(type=int, default="nope", max_attempts=2)
    result = CliRunner().invoke(cli, input="\n\n")
    assert result.exit_code == 1
    assert result.output.count("'nope' is not a valid integer.") == 2
    assert "Error: Too many invalid attempts." in result.output


def test_confirmation_mismatch_counts():
    cli = make_prompt_cli(confirmation_prompt=True, max_attempts=2)
    result = CliRunner().invoke(cli, input="a\nb\nc\nd\ne\ne\n")
    assert result.exit_code == 1
    assert result.output.count("Error: The two entered values do not match.") == 2
    assert "Error: Too many invalid attempts." in result.output
    assert "got:" not in result.output


def test_conversion_and_confirmation_failures_combine():
    cli = make_prompt_cli(type=int, confirmation_prompt=True, max_attempts=2)
    result = CliRunner().invoke(cli, input="x\n1\n2\n3\n3\n")
    assert result.exit_code == 1
    assert "Error: 'x' is not a valid integer." in result.output
    assert "Error: The two entered values do not match." in result.output
    assert "Error: Too many invalid attempts." in result.output


def test_confirmation_success_on_last_attempt():
    cli = make_prompt_cli(confirmation_prompt=True, max_attempts=2)
    result = CliRunner().invoke(cli, input="a\nb\nc\nc\n")
    assert result.exit_code == 0, result.output
    assert "got:'c'" in result.output
    assert "Too many invalid attempts." not in result.output


def test_err_true_writes_message_to_stderr():
    cli = make_prompt_cli(type=int, max_attempts=1, err=True)
    result = CliRunner().invoke(cli, input="x\n")
    assert result.exit_code == 1
    assert "Error: Too many invalid attempts." in result.stderr
    assert "Too many invalid attempts." not in result.stdout


def test_none_is_unlimited_by_default(monkeypatch):
    answers = iter(["x"] * 25 + ["9"])
    monkeypatch.setattr(click.termui, "visible_prompt_func", lambda _: next(answers))
    monkeypatch.setattr(click.termui, "echo", lambda *a, **kw: None)
    assert click.prompt("Number", type=int, max_attempts=None) == 9
    answers = iter(["x"] * 25 + ["9"])
    assert click.prompt("Number", type=int) == 9


def test_option_prompt_max_attempts_aborts():
    @click.command()
    @click.option("--count", type=int, prompt=True, prompt_max_attempts=3)
    def cli(count):
        click.echo(f"count={count}")

    result = CliRunner().invoke(cli, input="a\nb\nc\n5\n")
    assert result.exit_code == 1
    assert result.output.count("is not a valid integer.") == 3
    assert "Too many invalid attempts." in result.output
    assert "Aborted!" in result.output
    assert "count=" not in result.output


def test_option_prompt_max_attempts_valid_last_answer():
    @click.command()
    @click.option("--count", type=int, prompt=True, prompt_max_attempts=3)
    def cli(count):
        click.echo(f"count={count}")

    result = CliRunner().invoke(cli, input="a\nb\n5\n")
    assert result.exit_code == 0, result.output
    assert "count=5" in result.output


def test_option_attribute_and_default():
    opt = click.Option(["--x"], prompt=True, prompt_max_attempts=2)
    assert opt.prompt_max_attempts == 2
    assert click.Option(["--x"], prompt=True).prompt_max_attempts is None
