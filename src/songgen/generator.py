"""Deterministic, music-theory-aware procedural multi-track song generator."""

from __future__ import annotations

import random
from dataclasses import dataclass
from fractions import Fraction

from songgen.library import NoteWeightLibrary, ProgressionLibrary, load_note_library, load_progression_library
from songgen.models import (
    Chord,
    HarmonicFunction,
    NoteEvent,
    ScaleType,
    SectionKind,
    SectionTrackData,
    Song,
    SongConfig,
    StylePreset,
    TimeSignature,
    VoicedChord,
)
from songgen.theory import (
    build_diatonic_chords,
    get_scale_pitch_classes,
    nearest_midi_pitch,
    voice_lead_progression,
)

# General MIDI Drum Map (Channel 9, 0-indexed).
GM_KICK = 36
GM_SNARE = 38
GM_CLOSED_HIHAT = 42
GM_OPEN_HIHAT = 46
GM_CRASH = 49
GM_RIDE = 51


@dataclass(frozen=True)
class SectionProfile:
    """Musical character profile for a song section."""

    lead_low: int
    lead_high: int
    lead_velocity: int
    comp_velocity: int
    bass_velocity: int
    drum_velocity: int
    rest_probability: float
    passing_tone_probability: float
    max_step_semitones: int
    motif_reuse_probability: float
    start_on_predominant: bool


SECTION_PROFILES: dict[SectionKind, SectionProfile] = {
    SectionKind.VERSE: SectionProfile(
        lead_low=60,
        lead_high=74,
        lead_velocity=86,
        comp_velocity=66,
        bass_velocity=78,
        drum_velocity=76,
        rest_probability=0.18,
        passing_tone_probability=0.30,
        max_step_semitones=5,
        motif_reuse_probability=0.65,
        start_on_predominant=False,
    ),
    SectionKind.CHORUS: SectionProfile(
        lead_low=64,
        lead_high=79,
        lead_velocity=100,
        comp_velocity=78,
        bass_velocity=88,
        drum_velocity=92,
        rest_probability=0.10,
        passing_tone_probability=0.25,
        max_step_semitones=7,
        motif_reuse_probability=0.75,
        start_on_predominant=False,
    ),
    SectionKind.BRIDGE: SectionProfile(
        lead_low=58,
        lead_high=74,
        lead_velocity=84,
        comp_velocity=68,
        bass_velocity=74,
        drum_velocity=68,
        rest_probability=0.22,
        passing_tone_probability=0.35,
        max_step_semitones=6,
        motif_reuse_probability=0.45,
        start_on_predominant=True,
    ),
    SectionKind.SOLO: SectionProfile(
        lead_low=62,
        lead_high=84,
        lead_velocity=106,
        comp_velocity=74,
        bass_velocity=86,
        drum_velocity=90,
        rest_probability=0.08,
        passing_tone_probability=0.45,
        max_step_semitones=9,
        motif_reuse_probability=0.35,
        start_on_predominant=False,
    ),
}

# Probability of substituting a diatonic 7th chord for a triad by style.
SEVENTH_CHORD_PROB: dict[StylePreset, float] = {
    StylePreset.POP: 0.25,
    StylePreset.ROCK: 0.12,
    StylePreset.JAZZ: 0.85,
    StylePreset.LOFI: 0.80,
    StylePreset.CINEMATIC: 0.45,
}

# Functional harmony Markov transition weights: current function -> next function weights.
FUNCTION_TRANSITIONS: dict[HarmonicFunction, tuple[tuple[HarmonicFunction, float], ...]] = {
    "tonic": (("predominant", 0.50), ("dominant", 0.30), ("tonic", 0.20)),
    "predominant": (("dominant", 0.65), ("tonic", 0.20), ("predominant", 0.15)),
    "dominant": (("tonic", 0.75), ("predominant", 0.15), ("dominant", 0.10)),
}


def _clamp_velocity(value: int) -> int:
    return max(1, min(127, value))


def _choose_chord_for_degree(
    degree: int,
    triads: tuple[Chord, ...],
    sevenths: tuple[Chord, ...],
    seventh_prob: float,
    rng: random.Random,
) -> Chord:
    if sevenths and rng.random() < seventh_prob:
        return sevenths[degree % len(sevenths)]
    return triads[degree % len(triads)]


def generate_progression(
    scale: ScaleType,
    diatonic_chords: tuple[Chord, ...],
    bar_count: int,
    section: SectionKind,
    style: StylePreset,
    prog_lib: ProgressionLibrary,
    rng: random.Random,
) -> tuple[Chord, ...]:
    """Generate a musically coherent chord progression of exact length `bar_count`."""
    if bar_count <= 0:
        raise ValueError(f"bar_count must be >= 1, got {bar_count}.")

    triads = diatonic_chords[:7]
    sevenths = diatonic_chords[7:14] if len(diatonic_chords) >= 14 else ()
    seventh_prob = SEVENTH_CHORD_PROB[style]
    profile = SECTION_PROFILES[section]

    # Use curated template ~60% of the time when available (except bridges, which favor contrast).
    templates = prog_lib.progressions.get(scale, {}).get(bar_count)
    template_prob = 0.35 if section is SectionKind.BRIDGE else 0.65
    if templates and rng.random() < template_prob:
        degrees = list(rng.choice(templates))
        if profile.start_on_predominant and len(degrees) >= 2:
            # Rotate progression so bridge begins away from tonic.
            degrees = degrees[1:] + degrees[:1]
        return tuple(
            _choose_chord_for_degree(deg, triads, sevenths, seventh_prob, rng)
            for deg in degrees
        )

    # Functional harmony Markov fallback for any arbitrary bar count.
    by_function: dict[HarmonicFunction, list[int]] = {
        "tonic": [c.degree for c in triads if c.function == "tonic"],
        "predominant": [c.degree for c in triads if c.function == "predominant"],
        "dominant": [c.degree for c in triads if c.function == "dominant"],
    }

    degrees: list[int] = []
    if profile.start_on_predominant and by_function["predominant"]:
        current_deg = rng.choice(by_function["predominant"])
    else:
        current_deg = 0
    degrees.append(current_deg)

    for idx in range(1, bar_count):
        prev_func = triads[current_deg].function
        if idx == bar_count - 1 and bar_count >= 2:
            # End on dominant (for loop turnaround) or predominant in bridges.
            target_func: HarmonicFunction = "dominant" if rng.random() < 0.75 else "predominant"
        else:
            transitions = FUNCTION_TRANSITIONS[prev_func]
            funcs = [f for f, _ in transitions]
            weights = [w for _, w in transitions]
            target_func = rng.choices(funcs, weights=weights, k=1)[0]

        candidates = by_function[target_func] or [0]
        # Avoid repeating the exact same chord twice unless it's the only choice.
        non_repeating = [d for d in candidates if d != current_deg]
        current_deg = rng.choice(non_repeating or candidates)
        degrees.append(current_deg)

    return tuple(
        _choose_chord_for_degree(deg, triads, sevenths, seventh_prob, rng)
        for deg in degrees
    )


def _pick_duration_fraction(
    remaining: Fraction,
    durations: tuple[Fraction, ...],
    weights: tuple[int, ...],
    rng: random.Random,
) -> Fraction:
    """Choose a valid note duration <= remaining using exact rational math; never crashes."""
    eligible: list[tuple[Fraction, int]] = [
        (dur, w) for dur, w in zip(durations, weights) if dur <= remaining and w > 0
    ]
    if not eligible:
        return remaining
    cand_durs = [d for d, _ in eligible]
    cand_weights = [w for _, w in eligible]
    return rng.choices(cand_durs, weights=cand_weights, k=1)[0]


def _choose_next_melody_pitch(
    chord: Chord,
    scale_pcs: tuple[int, ...],
    prev_midi: int,
    is_strong_beat: bool,
    profile: SectionProfile,
    rng: random.Random,
) -> int:
    """Choose a bounded, smooth melody pitch favoring chord tones on strong beats."""
    use_passing = (not is_strong_beat) and (rng.random() < profile.passing_tone_probability)
    pool_pcs = scale_pcs if use_passing else chord.pitch_classes

    # Gather pitches in the section's vocal/lead register.
    in_range = [
        pitch
        for pitch in range(profile.lead_low, profile.lead_high + 1)
        if pitch % 12 in pool_pcs
    ]
    if not in_range:
        return nearest_midi_pitch(chord.root_pc, prev_midi, profile.lead_low, profile.lead_high)

    # Weight strongly toward stepwise / small-interval contour, avoiding huge random jumps.
    weights: list[float] = []
    for pitch in in_range:
        dist = abs(pitch - prev_midi)
        if dist == 0:
            weight = 1.2
        elif dist <= 2:
            weight = 6.0
        elif dist <= profile.max_step_semitones:
            weight = 4.0 / (1.0 + 0.25 * dist)
        elif dist <= profile.max_step_semitones + 5:
            weight = 0.8
        else:
            weight = 0.05
        # Slight boost for chord tones even when passing tones are in the pool.
        if pitch % 12 in chord.pitch_classes:
            weight *= 1.35
        weights.append(weight)

    return rng.choices(in_range, weights=weights, k=1)[0]


def generate_lead_section(
    voiced_chords: tuple[VoicedChord, ...],
    scale_pcs: tuple[int, ...],
    time_sig: TimeSignature,
    section: SectionKind,
    note_lib: NoteWeightLibrary,
    rng: random.Random,
) -> tuple[NoteEvent, ...]:
    """Generate a phrased, contour-bounded lead melody with motif reuse and rests."""
    profile = SECTION_PROFILES[section]
    bar_beats = time_sig.bar_beats
    beat_unit = time_sig.beat_duration
    durations = tuple(Fraction(str(d)) for d in note_lib.durations)
    weights = note_lib.section_duration_weights[section]

    events: list[NoteEvent] = []
    mid_register = (profile.lead_low + profile.lead_high) // 2
    prev_midi = nearest_midi_pitch(
        voiced_chords[0].chord.root_pc, mid_register, profile.lead_low, profile.lead_high
    )

    # Store bar-0 rhythm and directional contour as a motif to echo on even bars.
    motif_rhythm: list[tuple[Fraction, bool]] = []

    for bar_idx, vc in enumerate(voiced_chords):
        bar_start = bar_beats * bar_idx
        bar_end = bar_start + bar_beats
        cursor = bar_start

        use_motif = (
            bar_idx > 0
            and bar_idx % 2 == 0
            and bool(motif_rhythm)
            and rng.random() < profile.motif_reuse_probability
        )

        if use_motif:
            step_plan = motif_rhythm
        else:
            step_plan = []
            sim_cursor = Fraction(0)
            while sim_cursor < bar_beats:
                rem = bar_beats - sim_cursor
                dur = _pick_duration_fraction(rem, durations, weights, rng)
                is_first = sim_cursor == 0
                is_rest = (not is_first) and (rng.random() < profile.rest_probability)
                step_plan.append((dur, is_rest))
                sim_cursor += dur
            if bar_idx == 0:
                motif_rhythm = list(step_plan)

        for step_idx, (dur, is_rest) in enumerate(step_plan):
            if cursor >= bar_end:
                break
            actual_dur = min(dur, bar_end - cursor)
            if is_rest:
                cursor += actual_dur
                continue

            bar_offset = cursor - bar_start
            is_strong_beat = (bar_offset == 0) or (bar_offset % (beat_unit * 2) == 0)

            if step_idx == 0 and bar_idx == 0:
                pitch = prev_midi
            else:
                pitch = _choose_next_melody_pitch(
                    vc.chord, scale_pcs, prev_midi, is_strong_beat, profile, rng
                )

            accent = 8 if bar_offset == 0 else (3 if is_strong_beat else -6)
            jitter = rng.randint(-4, 4)
            velocity = _clamp_velocity(profile.lead_velocity + accent + jitter)

            # Slight articulation gap (92%) so repeated pitches breathe cleanly.
            sounding_dur = max(0.0625, float(actual_dur) * 0.92)
            events.append(
                NoteEvent(
                    midi_pitch=pitch,
                    start_beat=float(cursor),
                    duration_beats=sounding_dur,
                    velocity=velocity,
                )
            )
            prev_midi = pitch
            cursor += actual_dur

    return tuple(events)


def generate_comping_section(
    voiced_chords: tuple[VoicedChord, ...],
    time_sig: TimeSignature,
    section: SectionKind,
    style: StylePreset,
    rng: random.Random,
) -> tuple[NoteEvent, ...]:
    """Generate style-aware voice-led chord accompaniment."""
    profile = SECTION_PROFILES[section]
    bar_beats = time_sig.bar_beats
    beat_unit = time_sig.beat_duration
    events: list[NoteEvent] = []

    for bar_idx, vc in enumerate(voiced_chords):
        bar_start = bar_beats * bar_idx
        notes = vc.midi_notes

        if style is StylePreset.CINEMATIC:
            # Sustained pad across the entire bar.
            for pitch in notes:
                events.append(
                    NoteEvent(
                        midi_pitch=pitch,
                        start_beat=float(bar_start),
                        duration_beats=float(bar_beats) * 0.98,
                        velocity=_clamp_velocity(profile.comp_velocity + rng.randint(-3, 3)),
                    )
                )
        elif style is StylePreset.LOFI:
            # Warm rolled chord on beat 1 and optional soft re-articulation halfway through.
            stagger = 0.03
            half_bar = bar_beats / 2
            hits = [bar_start]
            if bar_beats >= 2 and rng.random() < 0.65:
                hits.append(bar_start + half_bar)
            for hit_idx, hit_start in enumerate(hits):
                next_boundary = hits[hit_idx + 1] if hit_idx + 1 < len(hits) else bar_start + bar_beats
                dur = max(0.125, float(next_boundary - hit_start) * 0.92)
                for voice_i, pitch in enumerate(notes):
                    start = float(hit_start) + voice_i * stagger
                    actual_dur = max(0.0625, dur - voice_i * stagger)
                    vel = _clamp_velocity(profile.comp_velocity - (6 if hit_idx > 0 else 0) + rng.randint(-4, 4))
                    events.append(
                        NoteEvent(
                            midi_pitch=pitch,
                            start_beat=start,
                            duration_beats=actual_dur,
                            velocity=vel,
                        )
                    )
        elif style is StylePreset.JAZZ:
            # Syncopated comping hits (e.g., beat 1 + offbeat push).
            hits_spec: list[tuple[Fraction, Fraction, int]] = []
            first_dur = min(bar_beats, beat_unit * Fraction(3, 2))
            hits_spec.append((Fraction(0), first_dur, 4))
            sync_start = min(bar_beats - Fraction(1, 2), beat_unit * Fraction(5, 2))
            if sync_start > first_dur and sync_start < bar_beats:
                hits_spec.append((sync_start, min(beat_unit, bar_beats - sync_start), -4))
            for offset, dur, vel_adj in hits_spec:
                for pitch in notes:
                    events.append(
                        NoteEvent(
                            midi_pitch=pitch,
                            start_beat=float(bar_start + offset),
                            duration_beats=max(0.125, float(dur) * 0.85),
                            velocity=_clamp_velocity(profile.comp_velocity + vel_adj + rng.randint(-4, 4)),
                        )
                    )
        elif style is StylePreset.ROCK:
            # Driving rhythmic pulses per beat with downbeat and backbeat accents.
            cursor = Fraction(0)
            beat_i = 0
            while cursor < bar_beats:
                step = min(beat_unit, bar_beats - cursor)
                vel_adj = 8 if beat_i == 0 else (-4 if beat_i % 2 == 1 else 2)
                for pitch in notes:
                    events.append(
                        NoteEvent(
                            midi_pitch=pitch,
                            start_beat=float(bar_start + cursor),
                            duration_beats=max(0.125, float(step) * 0.82),
                            velocity=_clamp_velocity(profile.comp_velocity + vel_adj + rng.randint(-3, 3)),
                        )
                    )
                cursor += step
                beat_i += 1
        else:
            # POP: balanced rhythmic comping (dotted pulse or half-bar groove).
            if bar_beats >= 4:
                pattern = [
                    (Fraction(0), Fraction(3, 2), 6),
                    (Fraction(3, 2), Fraction(1), -4),
                    (Fraction(5, 2), Fraction(3, 2), 2),
                ]
            elif bar_beats >= 2:
                half = bar_beats / 2
                pattern = [
                    (Fraction(0), half, 5),
                    (half, bar_beats - half, -3),
                ]
            else:
                pattern = [(Fraction(0), bar_beats, 4)]

            for offset, dur, vel_adj in pattern:
                if offset >= bar_beats:
                    continue
                clipped = min(dur, bar_beats - offset)
                for pitch in notes:
                    events.append(
                        NoteEvent(
                            midi_pitch=pitch,
                            start_beat=float(bar_start + offset),
                            duration_beats=max(0.125, float(clipped) * 0.90),
                            velocity=_clamp_velocity(profile.comp_velocity + vel_adj + rng.randint(-3, 3)),
                        )
                    )

    return tuple(events)


def generate_bass_section(
    voiced_chords: tuple[VoicedChord, ...],
    time_sig: TimeSignature,
    section: SectionKind,
    style: StylePreset,
    rng: random.Random,
) -> tuple[NoteEvent, ...]:
    """Generate a bassline playing roots, fifths, and approach tones in MIDI 36-52."""
    profile = SECTION_PROFILES[section]
    bar_beats = time_sig.bar_beats
    beat_unit = time_sig.beat_duration
    events: list[NoteEvent] = []
    n_bars = len(voiced_chords)

    for bar_idx, vc in enumerate(voiced_chords):
        bar_start = bar_beats * bar_idx
        root_midi = nearest_midi_pitch(vc.chord.root_pc, 42, 36, 50)
        fifth_pc = (vc.chord.root_pc + 7) % 12
        fifth_midi = nearest_midi_pitch(fifth_pc, root_midi + 5, 36, 54)
        next_root_pc = voiced_chords[(bar_idx + 1) % n_bars].chord.root_pc
        next_root_midi = nearest_midi_pitch(next_root_pc, root_midi, 36, 52)
        approach_midi = max(36, min(55, next_root_midi + (-1 if next_root_midi > root_midi else 1)))

        if style is StylePreset.CINEMATIC or bar_beats <= beat_unit:
            events.append(
                NoteEvent(
                    midi_pitch=root_midi,
                    start_beat=float(bar_start),
                    duration_beats=max(0.125, float(bar_beats) * 0.95),
                    velocity=_clamp_velocity(profile.bass_velocity),
                )
            )
            continue

        if style is StylePreset.JAZZ:
            # Walking bass on every beat: root -> third/fifth -> fifth/root -> chromatic approach.
            third_pc = vc.chord.pitch_classes[1]
            third_midi = nearest_midi_pitch(third_pc, root_midi + 3, 36, 54)
            beat_count = max(1, int(bar_beats / beat_unit))
            cursor = Fraction(0)
            for b in range(beat_count):
                dur = min(beat_unit, bar_beats - cursor)
                if b == 0:
                    pitch = root_midi
                elif b == beat_count - 1 and beat_count >= 3:
                    pitch = approach_midi
                elif b % 2 == 1:
                    pitch = third_midi
                else:
                    pitch = fifth_midi
                events.append(
                    NoteEvent(
                        midi_pitch=pitch,
                        start_beat=float(bar_start + cursor),
                        duration_beats=max(0.125, float(dur) * 0.90),
                        velocity=_clamp_velocity(profile.bass_velocity + (5 if b == 0 else -4) + rng.randint(-3, 3)),
                    )
                )
                cursor += dur
        else:
            # Root on downbeat, fifth/root groove mid-bar, optional approach into next bar.
            half_bar = bar_beats / 2
            events.append(
                NoteEvent(
                    midi_pitch=root_midi,
                    start_beat=float(bar_start),
                    duration_beats=max(0.125, float(half_bar) * 0.90),
                    velocity=_clamp_velocity(profile.bass_velocity + 6),
                )
            )
            remaining = bar_beats - half_bar
            if remaining >= beat_unit * 2:
                events.append(
                    NoteEvent(
                        midi_pitch=fifth_midi,
                        start_beat=float(bar_start + half_bar),
                        duration_beats=max(0.125, float(remaining - beat_unit) * 0.88),
                        velocity=_clamp_velocity(profile.bass_velocity - 4),
                    )
                )
                events.append(
                    NoteEvent(
                        midi_pitch=approach_midi if rng.random() < 0.6 else root_midi,
                        start_beat=float(bar_start + bar_beats - beat_unit),
                        duration_beats=max(0.125, float(beat_unit) * 0.85),
                        velocity=_clamp_velocity(profile.bass_velocity - 2),
                    )
                )
            else:
                events.append(
                    NoteEvent(
                        midi_pitch=fifth_midi if rng.random() < 0.7 else root_midi,
                        start_beat=float(bar_start + half_bar),
                        duration_beats=max(0.125, float(remaining) * 0.88),
                        velocity=_clamp_velocity(profile.bass_velocity - 4),
                    )
                )

    return tuple(events)


def generate_drums_section(
    bar_count: int,
    time_sig: TimeSignature,
    section: SectionKind,
    style: StylePreset,
    rng: random.Random,
) -> tuple[NoteEvent, ...]:
    """Generate a GM channel-9 drum groove adapted to arbitrary time signatures and section energy."""
    if style is StylePreset.CINEMATIC and section in (SectionKind.VERSE, SectionKind.BRIDGE):
        return ()

    profile = SECTION_PROFILES[section]
    bar_beats = time_sig.bar_beats
    beat_unit = time_sig.beat_duration
    subdivision = min(Fraction(1, 2), beat_unit / 2) if beat_unit >= Fraction(1, 2) else beat_unit
    high_energy = section in (SectionKind.CHORUS, SectionKind.SOLO)
    hat_pitch = GM_RIDE if (high_energy or style is StylePreset.JAZZ) else GM_CLOSED_HIHAT

    events: list[NoteEvent] = []

    for bar_idx in range(bar_count):
        bar_start = bar_beats * bar_idx

        # Crash cymbal on bar 1 of high-energy sections.
        if bar_idx == 0 and high_energy:
            events.append(
                NoteEvent(
                    midi_pitch=GM_CRASH,
                    start_beat=float(bar_start),
                    duration_beats=0.5,
                    velocity=_clamp_velocity(profile.drum_velocity + 6),
                )
            )

        # Steady hi-hat / ride pulse across the bar.
        cursor = Fraction(0)
        pulse_idx = 0
        while cursor < bar_beats:
            is_downbeat = cursor == 0
            vel = _clamp_velocity(
                profile.drum_velocity - (14 if pulse_idx % 2 == 1 else 6) + rng.randint(-4, 4)
            )
            pitch = GM_OPEN_HIHAT if (pulse_idx > 0 and cursor + subdivision >= bar_beats and high_energy and rng.random() < 0.35) else hat_pitch
            if is_downbeat or style is not StylePreset.JAZZ or pulse_idx % 2 == 0 or rng.random() < 0.55:
                events.append(
                    NoteEvent(
                        midi_pitch=pitch,
                        start_beat=float(bar_start + cursor),
                        duration_beats=max(0.0625, float(min(subdivision, bar_beats - cursor)) * 0.8),
                        velocity=vel,
                    )
                )
            cursor += subdivision
            pulse_idx += 1

        # Kick and snare backbone scaled to numerator beats.
        num_beats = time_sig.numerator
        for beat_i in range(num_beats):
            pos = bar_start + beat_unit * beat_i
            if pos >= bar_start + bar_beats:
                break
            if beat_i == 0:
                events.append(
                    NoteEvent(
                        midi_pitch=GM_KICK,
                        start_beat=float(pos),
                        duration_beats=0.25,
                        velocity=_clamp_velocity(profile.drum_velocity + 8),
                    )
                )
            elif num_beats == 3 and beat_i == 2:
                # Waltz/3-beat feel: snare or soft backbeat on beat 3.
                events.append(
                    NoteEvent(
                        midi_pitch=GM_SNARE,
                        start_beat=float(pos),
                        duration_beats=0.25,
                        velocity=_clamp_velocity(profile.drum_velocity - 4),
                    )
                )
            elif num_beats >= 4 and beat_i % 2 == 1:
                # Classic backbeat snare on beats 2 & 4 (or odd beats in longer meters).
                events.append(
                    NoteEvent(
                        midi_pitch=GM_SNARE,
                        start_beat=float(pos),
                        duration_beats=0.25,
                        velocity=_clamp_velocity(profile.drum_velocity + 2 + rng.randint(-3, 3)),
                    )
                )
            elif num_beats >= 4 and beat_i % 2 == 0:
                # Secondary kick on beat 3 (and syncopated rock/pop energy).
                if style is StylePreset.ROCK or high_energy or rng.random() < 0.7:
                    events.append(
                        NoteEvent(
                            midi_pitch=GM_KICK,
                            start_beat=float(pos),
                            duration_beats=0.25,
                            velocity=_clamp_velocity(profile.drum_velocity + rng.randint(-4, 4)),
                        )
                    )

    return tuple(events)


def generate_song(
    config: SongConfig,
    prog_lib: ProgressionLibrary | None = None,
    note_lib: NoteWeightLibrary | None = None,
) -> Song:
    """Deterministically generate a complete multi-track Song from `config`."""
    resolved_seed = (
        config.seed if config.seed is not None else random.SystemRandom().randrange(0, 2**32)
    )
    rng = random.Random(resolved_seed)

    loaded_prog_lib = prog_lib or load_progression_library()
    loaded_note_lib = note_lib or load_note_library()

    scale_pcs = get_scale_pitch_classes(config.root, config.scale)
    diatonic_chords = build_diatonic_chords(config.root, config.scale, include_sevenths=True)

    # Generate only the distinct sections referenced in the song's structure (in canonical order).
    needed_sections = tuple(
        kind
        for kind in (SectionKind.VERSE, SectionKind.CHORUS, SectionKind.BRIDGE, SectionKind.SOLO)
        if kind in config.structure
    )

    sections: dict[SectionKind, SectionTrackData] = {}
    for kind in needed_sections:
        bar_count = config.bars_for_section(kind)
        progression = generate_progression(
            scale=config.scale,
            diatonic_chords=diatonic_chords,
            bar_count=bar_count,
            section=kind,
            style=config.style,
            prog_lib=loaded_prog_lib,
            rng=rng,
        )
        voiced = voice_lead_progression(progression)
        comping = generate_comping_section(voiced, config.time_signature, kind, config.style, rng)
        lead = generate_lead_section(voiced, scale_pcs, config.time_signature, kind, loaded_note_lib, rng)
        bass = (
            generate_bass_section(voiced, config.time_signature, kind, config.style, rng)
            if config.include_bass
            else ()
        )
        drums = (
            generate_drums_section(bar_count, config.time_signature, kind, config.style, rng)
            if config.include_drums
            else ()
        )
        duration_beats = float(config.time_signature.bar_beats * bar_count)

        sections[kind] = SectionTrackData(
            kind=kind,
            chords=voiced,
            comping=comping,
            lead=lead,
            bass=bass,
            drums=drums,
            duration_beats=duration_beats,
        )

    return Song(
        config=config,
        seed=resolved_seed,
        scale_pitch_classes=scale_pcs,
        sections=sections,
    )
