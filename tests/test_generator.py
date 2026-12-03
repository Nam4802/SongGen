"""Tests for deterministic multi-track song generation and musical edge cases."""

from __future__ import annotations

import pytest

from songgen.generator import SECTION_PROFILES, generate_song
from songgen.models import ScaleType, SectionKind, SongConfig, StylePreset, TimeSignature


def test_seed_reproducibility_is_exact() -> None:
    config = SongConfig(
        root="G",
        scale=ScaleType.DORIAN,
        style=StylePreset.JAZZ,
        bpm=112,
        seed=42,
    )
    song_a = generate_song(config)
    song_b = generate_song(config)
    song_c = generate_song(config.model_copy(update={"seed": 43}))

    assert song_a.seed == 42
    assert song_a.model_dump_json() == song_b.model_dump_json()
    assert song_a.model_dump_json() != song_c.model_dump_json()


@pytest.mark.parametrize(
    "num,den,bars",
    [
        (4, 4, 4),
        (3, 4, 3),
        (6, 8, 5),
        (5, 4, 1),
        (7, 8, 7),
        (7, 16, 4),
        (5, 32, 2),
    ],
)
def test_odd_time_signatures_and_arbitrary_bar_counts_never_crash(
    num: int, den: int, bars: int
) -> None:
    """Regression test for v1 genriff IndexError and barnum edge cases."""
    ts = TimeSignature(numerator=num, denominator=den)
    config = SongConfig(
        root="D",
        scale=ScaleType.MINOR,
        verse_bars=bars,
        chorus_bars=bars,
        bridge_bars=bars,
        time_signature=ts,
        seed=1234,
    )
    song = generate_song(config)
    expected_duration = float(ts.bar_beats * bars)

    for kind, section in song.sections.items():
        assert len(section.chords) == bars
        assert section.duration_beats == pytest.approx(expected_duration)
        assert len(section.comping) > 0
        assert len(section.lead) > 0
        for ev in section.lead:
            assert 0.0 <= ev.start_beat < expected_duration
            assert ev.start_beat + ev.duration_beats <= expected_duration + 1e-6


@pytest.mark.parametrize("scale", list(ScaleType))
def test_all_scales_generate_valid_songs(scale: ScaleType) -> None:
    config = SongConfig(root="E", scale=scale, seed=7)
    song = generate_song(config)
    assert len(song.sections) == 4
    assert song.total_beats > 0


@pytest.mark.parametrize("style", list(StylePreset))
def test_all_styles_generate_valid_songs(style: StylePreset) -> None:
    config = SongConfig(root="A", scale=ScaleType.MINOR, style=style, seed=99)
    song = generate_song(config)
    for section in song.sections.values():
        assert len(section.comping) > 0
        assert len(section.lead) > 0
        assert len(section.bass) > 0


def test_lead_melody_stays_within_section_register() -> None:
    config = SongConfig(root="C", scale=ScaleType.MAJOR, seed=2026)
    song = generate_song(config)
    for kind, section in song.sections.items():
        profile = SECTION_PROFILES[kind]
        for event in section.lead:
            assert profile.lead_low <= event.midi_pitch <= profile.lead_high


def test_optional_bass_and_drums_toggles() -> None:
    config = SongConfig(include_bass=False, include_drums=False, seed=11)
    song = generate_song(config)
    for section in song.sections.values():
        assert section.bass == ()
        assert section.drums == ()


def test_multiple_songs_do_not_bleed_key_state() -> None:
    song_d = generate_song(SongConfig(root="D", scale=ScaleType.MAJOR, seed=5))
    song_c = generate_song(SongConfig(root="C", scale=ScaleType.MAJOR, seed=5))
    assert song_d.scale_pitch_classes == (2, 4, 6, 7, 9, 11, 1)
    assert song_c.scale_pitch_classes == (0, 2, 4, 5, 7, 9, 11)
    assert song_c.sections[SectionKind.VERSE].chords[0].chord.root_pc in song_c.scale_pitch_classes
