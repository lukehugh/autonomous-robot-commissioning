"""Guidance for a clean checkout and existing evidence."""

from pathlib import Path
from shlex import split

import pytest

from arc.cli import parser, replay_command, start


@pytest.mark.parametrize("uv", [True, False])
def test_replay_hint_uses_current_runner(uv, monkeypatch):
    if uv:
        monkeypatch.setenv("UV_RUN_RECURSION_DEPTH", "1")
    else:
        monkeypatch.delenv("UV_RUN_RECURSION_DEPTH", raising=False)
    root = Path("runs/first job")
    expected = ["arc", "view", str(root)]
    assert split(replay_command(root)) == (["uv", "run"] if uv else []) + expected


def test_standalone_replay_opens_in_a_browser(tmp_path):
    page = tmp_path / "replay.html"
    page.touch()
    with pytest.raises(ValueError, match="directly in a browser"):
        start(parser().parse_args(["view", str(page)]))


@pytest.mark.parametrize(
    ("command", "flag"),
    [
        (["demo", "spell-it", "--out"], "--out"),
        (["export", "runs/cell", "-o"], "-o"),
        (["frame", "runs/cell", "--out"], "--out"),
    ],
)
def test_occupied_outputs_suggest_a_fresh_path(command, flag, tmp_path):
    path = tmp_path / "saved"
    path.write_text("existing evidence")
    with pytest.raises(FileExistsError, match=flag):
        start(parser().parse_args([*command, str(path)]))
    assert path.read_text() == "existing evidence"
