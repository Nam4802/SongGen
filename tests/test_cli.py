"""Tests for the SongGen CLI and CWD-independent execution."""

from __future__ import annotations

import json
import os
from pathlib import Path

from songgen.cli import main, parse_time_signature


def test_cli_generates_midi_and_json_from_any_cwd(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    midi_out = tmp_path / "out.mid"
    json_out = tmp_path / "out.json"

    exit_code = main(
        [
            "--root",
            "Eb",
            "--scale",
            "mixolydian",
            "--style",
            "rock",
            "--bpm",
            "132",
            "--time-sig",
            "6/8",
            "--seed",
            "101",
            "--output",
            str(midi_out),
            "--json-out",
            str(json_out),
        ]
    )

    assert exit_code == 0
    assert midi_out.exists()
    assert midi_out.read_bytes()[:4] == b"MThd"
    payload = json.loads(json_out.read_text(encoding="utf-8"))
    assert payload["seed"] == 101
    assert payload["config"]["root"] == "Eb"
    assert payload["config"]["scale"] == "mixolydian"


def test_cli_supports_legacy_scale_aliases(tmp_path: Path) -> None:
    midi_out = tmp_path / "legacy.mid"
    exit_code = main(["--scale", "majscale", "--seed", "5", "-o", str(midi_out)])
    assert exit_code == 0
    assert midi_out.exists()


def test_cli_rejects_invalid_arguments_cleanly(capsys) -> None:
    exit_code = main(["--time-sig", "4/3", "--bpm", "120"])
    assert exit_code == 2
    err = capsys.readouterr().err
    assert "Configuration error" in err


def test_parse_time_signature_accepts_space_or_slash() -> None:
    assert str(parse_time_signature("4 4")) == "4/4"
    assert str(parse_time_signature("7/8")) == "7/8"
