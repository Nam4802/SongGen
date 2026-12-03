"""Tests for Pydantic domain models and boundary validation."""

from __future__ import annotations

from fractions import Fraction

import pytest
from pydantic import ValidationError

from songgen.models import (
    Chord,
    ScaleType,
    SectionKind,
    SongConfig,
    TimeSignature,
)


def test_time_signature_valid_powers_of_two() -> None:
    ts = TimeSignature(numerator=7, denominator=8)
    assert ts.bar_beats == Fraction(7, 2)
    assert ts.beat_duration == Fraction(1, 2)
    assert ts.midi_denominator_power == 3
    assert str(ts) == "7/8"


@pytest.mark.parametrize("bad_denom", [0, 3, 5, 6, 12, -4])
def test_time_signature_rejects_non_power_of_two_denominator(bad_denom: int) -> None:
    with pytest.raises(ValidationError):
        TimeSignature(numerator=4, denominator=bad_denom)


def test_song_config_legacy_scale_aliases_and_root_normalization() -> None:
    cfg_maj = SongConfig(scale="majscale", root="f#")  # type: ignore[arg-type]
    cfg_min = SongConfig(scale="minscale", root="bb")  # type: ignore[arg-type]
    assert cfg_maj.scale is ScaleType.MAJOR
    assert cfg_maj.root == "F#"
    assert cfg_min.scale is ScaleType.MINOR
    assert cfg_min.root == "Bb"


@pytest.mark.parametrize(
    "kwargs",
    [
        {"verse_bars": 0},
        {"chorus_bars": -2},
        {"bridge_bars": 0},
        {"solo_bars": 0},
        {"bpm": 0},
        {"bpm": 10},
        {"bpm": 500},
        {"root": "H"},
        {"root": ""},
        {"structure": ()},
    ],
)
def test_song_config_rejects_invalid_bounds(kwargs: dict) -> None:
    with pytest.raises(ValidationError):
        SongConfig(**kwargs)


def test_chord_validation_and_labels() -> None:
    c_maj7 = Chord(symbol_suffix="maj7", root_pc=0, pitch_classes=(0, 4, 7, 11))
    assert c_maj7.label() == "Cmaj7"

    bb_minor = Chord(symbol_suffix="m", root_pc=10, pitch_classes=(10, 1, 5))
    assert bb_minor.label(use_flats=True) == "Bbm"
    assert bb_minor.label(use_flats=False) == "A#m"

    with pytest.raises(ValidationError):
        Chord(symbol_suffix="", root_pc=0, pitch_classes=(4, 7, 0))


def test_bars_for_section_defaults_solo_to_chorus() -> None:
    cfg = SongConfig(verse_bars=8, chorus_bars=6, bridge_bars=2)
    assert cfg.bars_for_section(SectionKind.VERSE) == 8
    assert cfg.bars_for_section(SectionKind.CHORUS) == 6
    assert cfg.bars_for_section(SectionKind.BRIDGE) == 2
    assert cfg.bars_for_section(SectionKind.SOLO) == 6
