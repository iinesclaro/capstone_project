
"""The terminal: output piped on Windows, the order of what it prints, and its commands."""

import io
import sys

from capstone_project import cli, config, llm
from capstone_project.llm import Call, Reply


def run_cli(monkeypatch, ctx, model, typed):
    """Runs cli.main() with a scripted model, the test's own data and what the user 'types'."""
    monkeypatch.setattr(config, "API_KEY", "not-used")
    monkeypatch.setattr(llm, "make_model", lambda declarations: model)
    monkeypatch.setattr(cli, "make_context", lambda user_id: ctx)  # the test's user and data
    monkeypatch.setattr(sys, "stdin", io.StringIO(typed))
    return cli.main([])


def test_utf8_stdout_lets_an_emoji_through_a_cp1252_pipe(monkeypatch):
    raw = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(raw, encoding="cp1252"))  # Windows, piped

    cli.utf8_stdout()
    print("Saved. \U0001f600", flush=True)  # without utf8_stdout(): UnicodeEncodeError

    assert raw.getvalue().decode("utf-8").startswith("Saved. \U0001f600")


def test_the_y_n_question_comes_after_the_tool_line_before_it(monkeypatch, capsys, script, ctx):
    calls = [Call("c1", "list_trips", {}), Call("c2", "delete_trip", {})]
    model = script(Reply("r1", calls=calls), Reply("r2", text="Deleted."))

    run_cli(monkeypatch, ctx, model, "Delete my trip.\ny\n")  # typed

    screen = capsys.readouterr().out
    assert screen.index("[list_trips]") < screen.index("Delete the trip to Lisbon")
    assert ctx.repo.trips() == []  # the y was the user's: the trip is gone


def test_anything_but_y_keeps_the_trip(monkeypatch, capsys, script, ctx):
    model = script(
        Reply("r1", calls=[Call("c1", "delete_trip", {})]), Reply("r2", text="Kept it.")
    )

    run_cli(monkeypatch, ctx, model, "Delete my trip.\nmaybe\n")

    assert "Kept it." in capsys.readouterr().out
    assert len(ctx.repo.trips()) == 1


def test_data_shows_the_stored_trips(monkeypatch, capsys, script, ctx):
    run_cli(monkeypatch, ctx, script(), "/data\n")

    assert "Lisbon" in capsys.readouterr().out


def test_commands_and_a_missing_key(monkeypatch, capsys, script, ctx):
    run_cli(monkeypatch, ctx, script(), "/help\n/nope\n/clear\n/quit\n")
    screen = capsys.readouterr().out
    assert "/quit" in screen and "Unknown command: /nope" in screen and "New conversation" in screen

    monkeypatch.setattr(config, "API_KEY", "")  # no key: stops before anything else
    assert cli.main([]) == 1
    assert "No API key" in capsys.readouterr().out
