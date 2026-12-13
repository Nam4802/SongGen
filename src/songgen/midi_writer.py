"""Pure multi-track Standard MIDI File renderer for SongGen."""

from __future__ import annotations

import io
from dataclasses import dataclass
from pathlib import Path

from midiutil import MIDIFile

from songgen.models import Song, StylePreset


@dataclass(frozen=True)
class StyleInstruments:
    """General MIDI Program Change numbers (0-127) per track."""

    comping_program: int
    lead_program: int
    bass_program: int


# General MIDI Level 1 instrument programs (0-indexed).
STYLE_INSTRUMENTS: dict[StylePreset, StyleInstruments] = {
    StylePreset.POP: StyleInstruments(comping_program=4, lead_program=80, bass_program=33),
    StylePreset.ROCK: StyleInstruments(comping_program=29, lead_program=30, bass_program=34),
    StylePreset.JAZZ: StyleInstruments(comping_program=4, lead_program=11, bass_program=32),
    StylePreset.LOFI: StyleInstruments(comping_program=5, lead_program=73, bass_program=33),
    StylePreset.CINEMATIC: StyleInstruments(comping_program=48, lead_program=40, bass_program=43),
}

TRACK_COMPING = 0
TRACK_LEAD = 1
TRACK_BASS = 2
TRACK_DRUMS = 3

CHANNEL_COMPING = 0
CHANNEL_LEAD = 1
CHANNEL_BASS = 2
CHANNEL_DRUMS = 9  # General MIDI Percussion channel (0-indexed).


def build_midi(song: Song) -> MIDIFile:
    """Render a `Song` into an in-memory multi-track `MIDIFile` object."""
    config = song.config
    instruments = STYLE_INSTRUMENTS[config.style]

    track_specs: list[tuple[int, str, int, int | None]] = [
        (TRACK_COMPING, "Chords", CHANNEL_COMPING, instruments.comping_program),
        (TRACK_LEAD, "Lead", CHANNEL_LEAD, instruments.lead_program),
    ]
    if config.include_bass:
        track_specs.append((TRACK_BASS, "Bass", CHANNEL_BASS, instruments.bass_program))
    if config.include_drums:
        track_specs.append((TRACK_DRUMS, "Drums", CHANNEL_DRUMS, None))

    # Disable origin shifting so tracks with leading rests remain sample-accurate in sync.
    midi = MIDIFile(numTracks=len(track_specs), adjust_origin=False)
    ts = config.time_signature

    # Format 1 MIDIUtil files place tempo and time-signature meta events on the conductor track.
    midi.addTempo(0, 0, config.bpm)
    midi.addTimeSignature(0, 0, ts.numerator, ts.midi_denominator_power, 24)

    track_index_by_role: dict[int, int] = {}
    for idx, (role, name, channel, program) in enumerate(track_specs):
        track_index_by_role[role] = idx
        midi.addTrackName(idx, 0, name)
        if program is not None:
            midi.addProgramChange(idx, channel, 0, program)

    section_offset = 0.0
    for kind in config.structure:
        section = song.sections[kind]

        comp_track = track_index_by_role[TRACK_COMPING]
        for event in section.comping:
            midi.addNote(
                comp_track,
                CHANNEL_COMPING,
                event.midi_pitch,
                section_offset + event.start_beat,
                event.duration_beats,
                event.velocity,
            )

        lead_track = track_index_by_role[TRACK_LEAD]
        for event in section.lead:
            midi.addNote(
                lead_track,
                CHANNEL_LEAD,
                event.midi_pitch,
                section_offset + event.start_beat,
                event.duration_beats,
                event.velocity,
            )

        if TRACK_BASS in track_index_by_role:
            bass_track = track_index_by_role[TRACK_BASS]
            for event in section.bass:
                midi.addNote(
                    bass_track,
                    CHANNEL_BASS,
                    event.midi_pitch,
                    section_offset + event.start_beat,
                    event.duration_beats,
                    event.velocity,
                )

        if TRACK_DRUMS in track_index_by_role:
            drum_track = track_index_by_role[TRACK_DRUMS]
            for event in section.drums:
                midi.addNote(
                    drum_track,
                    CHANNEL_DRUMS,
                    event.midi_pitch,
                    section_offset + event.start_beat,
                    event.duration_beats,
                    event.velocity,
                )

        section_offset += section.duration_beats

    return midi


def render_midi_bytes(song: Song) -> bytes:
    """Render `song` to Standard MIDI File bytes in memory without touching disk."""
    midi = build_midi(song)
    buffer = io.BytesIO()
    midi.writeFile(buffer)
    return buffer.getvalue()


def write_song_midi(song: Song, output_path: str | Path) -> Path:
    """Render `song` to a Standard MIDI File at `output_path` and return the resolved path."""
    path = Path(output_path).expanduser().resolve()
    if path.exists() and path.is_dir():
        raise IsADirectoryError(f"Output path is a directory: {path}")

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(render_midi_bytes(song))
    return path
