"""Tests for Standard MIDI File rendering."""

from __future__ import annotations

import struct
from pathlib import Path

import pytest

from songgen.generator import generate_song
from songgen.midi_writer import write_song_midi
from songgen.models import SongConfig, StylePreset


def _parse_midi_header(data: bytes) -> tuple[bytes, int, int, int]:
    """Parse the 14-byte Standard MIDI File MThd header chunk."""
    assert data[:4] == b"MThd"
    chunk_len, fmt, num_tracks, division = struct.unpack(">IHHH", data[4:14])
    return data[:4], chunk_len, fmt, num_tracks


def test_write_song_midi_creates_valid_four_track_file(tmp_path: Path) -> None:
    song = generate_song(SongConfig(root="F", style=StylePreset.POP, seed=314))
    out = tmp_path / "nested" / "demo.mid"
    written = write_song_midi(song, out)

    assert written == out.resolve()
    raw = written.read_bytes()
    magic, chunk_len, fmt, num_tracks = _parse_midi_header(raw)
    assert magic == b"MThd"
    assert chunk_len == 6
    assert fmt == 1
    # MIDIUtil Format 1 writes 1 conductor track + 4 instrument tracks (Chords, Lead, Bass, Drums).
    assert num_tracks == 5
    for track_name in (b"Chords", b"Lead", b"Bass", b"Drums"):
        assert track_name in raw


def test_write_song_midi_two_tracks_without_bass_or_drums(tmp_path: Path) -> None:
    song = generate_song(SongConfig(include_bass=False, include_drums=False, seed=314))
    out = tmp_path / "two_track.mid"
    write_song_midi(song, out)

    raw = out.read_bytes()
    _, _, _, num_tracks = _parse_midi_header(raw)
    # 1 conductor track + 2 instrument tracks (Chords, Lead).
    assert num_tracks == 3
    assert b"Chords" in raw
    assert b"Lead" in raw
    assert b"Bass" not in raw
    assert b"Drums" not in raw


def test_write_song_midi_is_bit_exact_for_same_seed(tmp_path: Path) -> None:
    cfg = SongConfig(root="Bb", style=StylePreset.LOFI, seed=777)
    out1 = write_song_midi(generate_song(cfg), tmp_path / "a.mid")
    out2 = write_song_midi(generate_song(cfg), tmp_path / "b.mid")
    assert out1.read_bytes() == out2.read_bytes()


def test_write_song_midi_rejects_directory_path(tmp_path: Path) -> None:
    song = generate_song(SongConfig(seed=1))
    with pytest.raises(IsADirectoryError):
        write_song_midi(song, tmp_path)
