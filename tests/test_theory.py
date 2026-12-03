"""Tests for immutable music theory, diatonic chord generation, and voice leading."""

from __future__ import annotations

from songgen.models import ScaleType
from songgen.theory import (
    build_diatonic_chords,
    get_scale_pitch_classes,
    nearest_midi_pitch,
    voice_lead_progression,
)


def test_transposition_does_not_mutate_shared_state() -> None:
    """Regression test for v1 bug where creating multiple songs compounded root offsets."""
    c_major_first = get_scale_pitch_classes("C", ScaleType.MAJOR)
    d_major = get_scale_pitch_classes("D", ScaleType.MAJOR)
    g_major = get_scale_pitch_classes("G", ScaleType.MAJOR)
    c_major_second = get_scale_pitch_classes("C", ScaleType.MAJOR)

    assert c_major_first == (0, 2, 4, 5, 7, 9, 11)
    assert d_major == (2, 4, 6, 7, 9, 11, 1)
    assert g_major == (7, 9, 11, 0, 2, 4, 6)
    assert c_major_second == c_major_first

    chords_d = build_diatonic_chords("D", ScaleType.MAJOR)
    chords_c = build_diatonic_chords("C", ScaleType.MAJOR)
    assert chords_d[0].label() == "D"
    assert chords_c[0].label() == "C"


def test_diatonic_chords_major_and_harmonic_minor() -> None:
    c_major = build_diatonic_chords("C", ScaleType.MAJOR, include_sevenths=True)
    triad_labels = [c.label() for c in c_major[:7]]
    seventh_labels = [c.label() for c in c_major[7:]]
    assert triad_labels == ["C", "Dm", "Em", "F", "G", "Am", "Bdim"]
    assert seventh_labels == ["Cmaj7", "Dm7", "Em7", "Fmaj7", "G7", "Am7", "Bm7b5"]

    a_harm_minor = build_diatonic_chords("A", ScaleType.HARMONIC_MINOR, include_sevenths=True)
    # Harmonic minor has a major V triad and dominant V7 chord (E and E7 in A harmonic minor).
    assert a_harm_minor[4].label() == "E"
    assert a_harm_minor[11].label() == "E7"


def test_voice_leading_stays_in_register_and_smooth() -> None:
    chords = build_diatonic_chords("C", ScaleType.MAJOR, include_sevenths=False)
    prog = [chords[0], chords[4], chords[5], chords[3]]  # I - V - vi - IV
    voiced = voice_lead_progression(prog, center_midi=60, low_midi=48, high_midi=72)

    assert len(voiced) == 4
    for vc in voiced:
        assert all(48 <= n <= 72 for n in vc.midi_notes)
        assert tuple(sorted(vc.midi_notes)) == vc.midi_notes
        assert {n % 12 for n in vc.midi_notes} == set(vc.chord.pitch_classes)

    # Adjacent voicings should stay compact (average voice movement <= 3 semitones).
    for prev_vc, next_vc in zip(voiced, voiced[1:]):
        avg_move = sum(
            min(abs(n - p) for p in prev_vc.midi_notes) for n in next_vc.midi_notes
        ) / len(next_vc.midi_notes)
        assert avg_move <= 3.0


def test_nearest_midi_pitch_respects_bounds() -> None:
    pitch = nearest_midi_pitch(target_pc=0, reference_midi=62, low_midi=48, high_midi=72)
    assert pitch == 60
    assert pitch % 12 == 0
