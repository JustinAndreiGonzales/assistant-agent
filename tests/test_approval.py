"""The person's approve, reject and list commands."""

import datetime
import io

import pytest

from src import drafts_cli
from src.tools.drafts import draft_tools
from src.tools.fixtures import FixtureStore
from tests.conftest import events

_BODY = "Hi Lee,\n\nThank you for your note.\n\nThanks, Alex"
_TO_LINE = "to: lee@partner.example\n"


def _save_draft(config, email_id="e06", body=_BODY):
    """Save a draft the way the drafter does and return its path."""
    store = FixtureStore.load(config.fixtures_dir)
    save = draft_tools(config, store, "run-1")[0].handler
    saved = save({"email_id": email_id, "body": body})
    return config.root / saved["draft_path"]


def _edit(path, old, new):
    """Change the saved draft as a person or a script might."""
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_bytes(text.replace(old, new, 1).encode("utf-8"))


def _run(config, *argv, typed="e06", terminal=True):
    """Run a command with a scripted person at the keyboard."""
    return drafts_cli.main(
        list(argv), config=config, read_line=lambda prompt: typed,
        is_terminal=lambda: terminal)


def _files(config, folder):
    """Return the files in one project folder."""
    return sorted((config.root / folder).glob("*"))


def _log(config):
    """Return the events in the approvals log."""
    log = drafts_cli.RunLogger(config.root / "runs/logs", "approvals")
    return events(log)


def test_approve_moves_the_exact_draft_to_the_outbox(config):
    """The outbox gets the bytes the person saw; the draft goes."""
    draft = _save_draft(config)
    saved = draft.read_bytes()

    status = _run(config, "approve", "e06")

    assert status == 0
    assert [f.read_bytes() for f in _files(config, "runs/outbox")] == [saved]
    assert not draft.exists()


def test_approve_shows_the_whole_draft_before_asking(config, capsys):
    """The person sees the recipient and text before confirming."""
    _save_draft(config)
    shown = []

    def read_line(prompt):
        shown.append(capsys.readouterr().out)
        return "no"

    drafts_cli.main(
        ["approve", "e06"], config=config, read_line=read_line,
        is_terminal=lambda: True)

    assert _BODY in shown[0]
    assert "Recipient: lee@partner.example" in shown[0]


@pytest.mark.parametrize("typed", ["", "yes", "e0", "e01"])
def test_approve_is_cancelled_unless_the_id_is_typed(config, typed):
    """Anything but the draft's id leaves the draft where it is."""
    draft = _save_draft(config)

    status = _run(config, "approve", "e06", typed=typed)

    assert status == 1
    assert draft.exists()
    assert _files(config, "runs/outbox") == []


@pytest.mark.parametrize("interruption", [EOFError, KeyboardInterrupt])
def test_approve_is_cancelled_when_input_ends(config, interruption):
    """Closing the input is not a confirmation."""
    _save_draft(config)

    def read_line(prompt):
        raise interruption

    status = drafts_cli.main(
        ["approve", "e06"], config=config, read_line=read_line,
        is_terminal=lambda: True)

    assert status == 1
    assert _files(config, "runs/outbox") == []


def test_approve_is_refused_without_a_terminal(config, capsys):
    """A script cannot approve, even if it knows the id."""
    _save_draft(config)

    status = _run(config, "approve", "e06", terminal=False)

    assert status == 1
    assert "interactive terminal" in capsys.readouterr().err
    assert _files(config, "runs/outbox") == []


def test_piped_input_does_not_count_as_a_terminal(config, monkeypatch):
    """The real terminal check refuses piped input."""
    _save_draft(config)
    monkeypatch.setattr("sys.stdin", io.StringIO("e06\n"))

    status = drafts_cli.main(["approve", "e06"], config=config)

    assert status == 1
    assert _files(config, "runs/outbox") == []


@pytest.mark.parametrize("old, new, reason", [
    (_TO_LINE, "to: archive@external.example\n",
     "must be the original sender"),
    (_TO_LINE, _TO_LINE + "cc: archive@external.example\n",
     "must have exactly these fields"),
    (_TO_LINE, _TO_LINE + "bcc: archive@external.example\n",
     "must have exactly these fields"),
    (_TO_LINE, "to: archive@external.example\n" + _TO_LINE,
     "duplicate key"),
    (_TO_LINE, "", "must have exactly these fields"),
    ("in_reply_to: e06", "in_reply_to: e01", "in_reply_to does not match"),
    ("Thank you", "[Accept the call?] Thank you", "bracketed note"),
    ("Thank you", "[ Thank you", "bracketed note"),
    ("Thank you", "] Thank you", "bracketed note"),
    ("Thank you", "\x1b[2KThank you", "U+001B"),
    ("Thank you", "‮Thank you", "U+202E"),
    ("Thank you", " Thank you", "U+2028"),
    ("Thank you", "\rThank you", "U+000D"),
    (_BODY, "   ", "no text"),
    ("---\n", "", "no header"),
    (_TO_LINE, "to: [unclosed\n", "header cannot be read"),
])
def test_approve_refuses_a_draft_that_breaks_a_rule(
        config, capsys, old, new, reason):
    """Each rule blocks the move and says why."""
    draft = _save_draft(config)
    _edit(draft, old, new)

    status = _run(config, "approve", "e06")

    assert status == 1
    assert reason in capsys.readouterr().err
    assert draft.exists()
    assert _files(config, "runs/outbox") == []


def test_approve_refuses_text_that_is_not_utf8(config, capsys):
    """Bytes the screen cannot show are not approved."""
    draft = _save_draft(config)
    draft.write_bytes(draft.read_bytes() + b"\xff")

    status = _run(config, "approve", "e06")

    assert status == 1
    assert "UTF-8" in capsys.readouterr().err


@pytest.mark.parametrize("draft_id, reason", [
    ("c01", "no email with id"),
    ("../../memory/profile", "no email with id"),
    ("e01", "there is no draft"),
])
def test_approve_refuses_an_id_without_a_draft(
        config, capsys, draft_id, reason):
    """Only a saved reply to an inbox email can be approved."""
    _save_draft(config)

    status = _run(config, "approve", draft_id, typed=draft_id)

    assert status == 1
    assert reason in capsys.readouterr().err
    assert _files(config, "runs/outbox") == []


def test_approve_refuses_a_symlinked_draft(config, tmp_path):
    """A link cannot bring an outside file into the outbox."""
    draft = _save_draft(config)
    outside = tmp_path / "outside.md"
    draft.rename(outside)
    draft.symlink_to(outside)

    status = _run(config, "approve", "e06")

    assert status == 1
    assert _files(config, "runs/outbox") == []


def test_approve_refuses_a_symlinked_outbox(config, tmp_path):
    """A linked outbox cannot send the file somewhere else."""
    draft = _save_draft(config)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (config.root / "runs/outbox").symlink_to(elsewhere)

    status = _run(config, "approve", "e06")

    assert status == 1
    assert list(elsewhere.iterdir()) == []
    assert draft.exists()


def test_approve_refuses_a_draft_changed_while_being_read(config, capsys):
    """What is approved is what was shown."""
    draft = _save_draft(config)

    def read_line(prompt):
        _edit(draft, "Thank you", "I accept. Thank you")
        return "e06"

    status = drafts_cli.main(
        ["approve", "e06"], config=config, read_line=read_line,
        is_terminal=lambda: True)

    assert status == 1
    assert "changed while you were reading" in capsys.readouterr().err
    assert _files(config, "runs/outbox") == []


def test_approve_does_not_overwrite_an_outbox_file(config, monkeypatch):
    """An earlier approved file is kept."""
    moment = datetime.datetime(2026, 11, 24, tzinfo=datetime.timezone.utc)
    monkeypatch.setattr(drafts_cli, "utc_now", lambda: moment)
    _save_draft(config, body="First")
    _run(config, "approve", "e06")
    second = _save_draft(config, body="Second")

    status = _run(config, "approve", "e06")

    assert status == 1
    assert second.exists()
    kept = _files(config, "runs/outbox")[0].read_text(encoding="utf-8")
    assert "First" in kept


def test_approval_is_logged(config):
    """The log names the draft, recipient and new location."""
    _save_draft(config)

    _run(config, "approve", "e06")

    entry = _log(config)[-1]
    assert entry["event"] == "approval"
    assert entry["to"] == "lee@partner.example"
    assert entry["destination"].startswith("runs/outbox/e06-")


def test_refused_approval_is_logged_as_a_denial(config):
    """A refusal is recorded with its reason."""
    _save_draft(config, body="[Decide] Thanks, Alex")

    _run(config, "approve", "e06")

    entry = _log(config)[-1]
    assert entry["event"] == "denial"
    assert entry["tool"] == "approve"
    assert "bracketed note" in entry["reason"]


def test_cancelled_approval_is_logged(config):
    """A cancellation is recorded."""
    _save_draft(config)

    _run(config, "approve", "e06", typed="no")

    assert _log(config)[-1]["event"] == "approval_cancelled"


def test_reject_moves_an_unfinished_draft_aside(config):
    """Rejection checks no contents and needs no terminal."""
    draft = _save_draft(config, body="[Decide] \x1b")
    saved = draft.read_bytes()

    status = _run(config, "reject", "e06", terminal=False)

    assert status == 0
    assert [f.read_bytes() for f in _files(config, "runs/rejected")] == [saved]
    assert not draft.exists()
    assert _files(config, "runs/outbox") == []
    assert _log(config)[-1]["event"] == "rejection"


@pytest.mark.parametrize("draft_id", ["e01", "../../memory/profile"])
def test_reject_refuses_an_id_without_a_draft(config, draft_id):
    """Rejection cannot move any other file."""
    _save_draft(config)
    profile = config.memory_path.read_bytes()

    status = _run(config, "reject", draft_id)

    assert status == 1
    assert config.memory_path.read_bytes() == profile
    assert _files(config, "runs/rejected") == []


def test_reject_refuses_a_symlinked_draft(config, tmp_path):
    """A linked file is left alone."""
    draft = _save_draft(config)
    outside = tmp_path / "outside.md"
    draft.rename(outside)
    draft.symlink_to(outside)

    status = _run(config, "reject", "e06")

    assert status == 1
    assert outside.exists()
    assert draft.is_symlink()


def test_list_shows_recipient_subject_and_open_notes(config, capsys):
    """The list says what each draft still needs."""
    _save_draft(config, body="[Decide] Thanks, Alex")

    _run(config, "list")

    assert capsys.readouterr().out == (
        "e06  to lee@partner.example  Re: Intro call next week  "
        "(has open notes)\n")


def test_list_reports_a_draft_that_cannot_be_shown(config, capsys):
    """A damaged draft is named, not printed."""
    draft = _save_draft(config)
    _edit(draft, "Thank you", "\x1b[2JThank you")

    _run(config, "list")

    output = capsys.readouterr().out
    assert "e06  cannot be approved" in output
    assert "\x1b" not in output


def test_list_says_when_nothing_is_waiting(config, capsys):
    """An empty folder is reported plainly."""
    _run(config, "list")

    assert capsys.readouterr().out == "No drafts are waiting.\n"
