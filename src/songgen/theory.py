"""Pure, immutable music theory engine for scales, diatonic harmony, and voice leading."""

from __future__ import annotations

from collections.abc import Sequence

from songgen.models import NOTE_TO_PC, Chord, HarmonicFunction, ScaleType, VoicedChord

# Semitone intervals from tonic (0) for each supported scale.
SCALE_INTERVALS: dict[ScaleType, tuple[int, ...]] = {
    ScaleType.MAJOR: (0, 2, 4, 5, 7, 9, 11),
    ScaleType.MINOR: (0, 2, 3, 5, 7, 8, 10),
    ScaleType.DORIAN: (0, 2, 3, 5, 7, 9, 10),
    ScaleType.MIXOLYDIAN: (0, 2, 4, 5, 7, 9, 10),
    ScaleType.HARMONIC_MINOR: (0, 2, 3, 5, 7, 8, 11),
    ScaleType.PENTATONIC_MAJOR: (0, 2, 4, 7, 9),
    ScaleType.PENTATONIC_MINOR: (0, 3, 5, 7, 10),
}

# Parent 7-note diatonic scale used to derive full triads/7th chords for pentatonic scales.
HARMONY_PARENT_SCALE: dict[ScaleType, ScaleType] = {
    ScaleType.PENTATONIC_MAJOR: ScaleType.MAJOR,
    ScaleType.PENTATONIC_MINOR: ScaleType.MINOR,
}

# Interval signature (semitones above root) -> chord quality suffix.
TRIAD_SUFFIX: dict[tuple[int, int, int], str] = {
    (0, 4, 7): "",
    (0, 3, 7): "m",
    (0, 3, 6): "dim",
    (0, 4, 8): "aug",
    (0, 2, 7): "sus2",
    (0, 5, 7): "sus4",
}

SEVENTH_SUFFIX: dict[tuple[int, int, int, int], str] = {
    (0, 4, 7, 11): "maj7",
    (0, 3, 7, 10): "m7",
    (0, 4, 7, 10): "7",
    (0, 3, 6, 9): "dim7",
    (0, 3, 6, 10): "m7b5",
    (0, 3, 7, 11): "mMaj7",
    (0, 4, 8, 11): "augMaj7",
}

# Functional harmony classification by 0-indexed scale degree.
DEGREE_FUNCTION: dict[int, HarmonicFunction] = {
    0: "tonic",
    1: "predominant",
    2: "tonic",
    3: "predominant",
    4: "dominant",
    5: "tonic",
    6: "dominant",
}


def get_scale_pitch_classes(root: str, scale: ScaleType) -> tuple[int, ...]:
    """Return immutable transposed pitch classes (0-11) for the given root and scale."""
    offset = NOTE_TO_PC[root]
    return tuple((interval + offset) % 12 for interval in SCALE_INTERVALS[scale])


def build_diatonic_chords(
    root: str,
    scale: ScaleType,
    include_sevenths: bool = True,
) -> tuple[Chord, ...]:
    """Build diatonic triads (and optionally 7th chords) for all 7 degrees without global mutation.

    For pentatonic scales, chords are derived from the parent 7-note diatonic scale while
    melodic generation remains anchored in the pentatonic pitch classes.
    """
    harmony_scale = HARMONY_PARENT_SCALE.get(scale, scale)
    scale_pcs = get_scale_pitch_classes(root, harmony_scale)
    n = len(scale_pcs)

    triads: list[Chord] = []
    sevenths: list[Chord] = []

    for degree in range(n):
        root_pc = scale_pcs[degree]
        third_pc = scale_pcs[(degree + 2) % n]
        fifth_pc = scale_pcs[(degree + 4) % n]
        triad_pcs = (root_pc, third_pc, fifth_pc)
        triad_intervals = (0, (third_pc - root_pc) % 12, (fifth_pc - root_pc) % 12)
        triad_suffix = TRIAD_SUFFIX.get(triad_intervals, "")

        func = DEGREE_FUNCTION[degree]
        triads.append(
            Chord(
                symbol_suffix=triad_suffix,
                root_pc=root_pc,
                pitch_classes=triad_pcs,
                degree=degree,
                function=func,
            )
        )

        if include_sevenths:
            seventh_pc = scale_pcs[(degree + 6) % n]
            seventh_pcs = (root_pc, third_pc, fifth_pc, seventh_pc)
            seventh_intervals = (
                0,
                (third_pc - root_pc) % 12,
                (fifth_pc - root_pc) % 12,
                (seventh_pc - root_pc) % 12,
            )
            seventh_suffix = SEVENTH_SUFFIX.get(seventh_intervals, triad_suffix + "7")
            sevenths.append(
                Chord(
                    symbol_suffix=seventh_suffix,
                    root_pc=root_pc,
                    pitch_classes=seventh_pcs,
                    degree=degree,
                    function=func,
                )
            )

    return tuple(triads + sevenths)


def _close_position_inversions(
    pitch_classes: Sequence[int],
    low_midi: int,
    high_midi: int,
) -> list[tuple[int, ...]]:
    """Generate all close-position voicings (inversions) fitting within [low_midi, high_midi]."""
    n = len(pitch_classes)
    candidates: list[tuple[int, ...]] = []
    seen: set[tuple[int, ...]] = set()

    for inv in range(n):
        rotated = [pitch_classes[(inv + i) % n] for i in range(n)]
        for base_octave in range(2, 7):
            voicing: list[int] = []
            prev = -1
            for pc in rotated:
                pitch = pc + 12 * (base_octave + 1)
                while pitch <= prev:
                    pitch += 12
                voicing.append(pitch)
                prev = pitch
            if voicing[0] >= low_midi and voicing[-1] <= high_midi:
                key = tuple(voicing)
                if key not in seen:
                    seen.add(key)
                    candidates.append(key)

    if not candidates:
        # Guaranteed safe fallback centered around C4 (MIDI 60).
        fallback: list[int] = []
        prev = 47
        for pc in pitch_classes:
            pitch = pc + 48
            while pitch <= prev:
                pitch += 12
            fallback.append(min(pitch, 127))
            prev = fallback[-1]
        candidates.append(tuple(fallback))

    return candidates


def _voicing_distance(prev_notes: tuple[int, ...], cand_notes: tuple[int, ...], center_midi: int) -> float:
    """Compute voice-leading cost: minimal semitone motion plus gentle center gravity."""
    # Match voices by nearest pitch to handle 3-note <-> 4-note transitions cleanly.
    motion = sum(min(abs(c - p) for p in prev_notes) for c in cand_notes)
    reverse_motion = sum(min(abs(p - c) for c in cand_notes) for p in prev_notes)
    avg_pitch = sum(cand_notes) / len(cand_notes)
    center_penalty = 0.25 * abs(avg_pitch - center_midi)
    return 0.5 * (motion + reverse_motion) + center_penalty


def voice_lead_progression(
    chords: Sequence[Chord],
    center_midi: int = 58,
    low_midi: int = 46,
    high_midi: int = 74,
) -> tuple[VoicedChord, ...]:
    """Convert a chord sequence into smoothly voice-led MIDI voicings."""
    if not chords:
        return ()

    voiced: list[VoicedChord] = []
    prev_notes: tuple[int, ...] | None = None

    for chord in chords:
        candidates = _close_position_inversions(chord.pitch_classes, low_midi, high_midi)
        if prev_notes is None:
            # Prefer root position close to center_midi for the opening chord.
            best = min(
                candidates,
                key=lambda notes: (
                    abs((sum(notes) / len(notes)) - center_midi)
                    + (0.0 if notes[0] % 12 == chord.root_pc else 2.5)
                ),
            )
        else:
            best = min(
                candidates,
                key=lambda notes: _voicing_distance(prev_notes, notes, center_midi),
            )
        voiced.append(VoicedChord(chord=chord, midi_notes=best))
        prev_notes = best

    return tuple(voiced)


def nearest_midi_pitch(
    target_pc: int,
    reference_midi: int,
    low_midi: int,
    high_midi: int,
) -> int:
    """Find the MIDI pitch with pitch class `target_pc` inside [low_midi, high_midi] closest to `reference_midi`."""
    candidates = [
        pitch
        for pitch in range(low_midi, high_midi + 1)
        if pitch % 12 == target_pc
    ]
    if not candidates:
        return max(low_midi, min(high_midi, reference_midi))
    return min(candidates, key=lambda p: (abs(p - reference_midi), p))
