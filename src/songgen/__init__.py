"""SongGen: Deterministic, music-theory-aware procedural MIDI song generator."""

from songgen.generator import generate_song
from songgen.midi_writer import build_midi, render_midi_bytes, write_song_midi
from songgen.models import (
    Chord,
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
from songgen.theory import build_diatonic_chords, get_scale_pitch_classes, voice_lead_progression

__all__ = [
    "Chord",
    "NoteEvent",
    "ScaleType",
    "SectionKind",
    "SectionTrackData",
    "Song",
    "SongConfig",
    "StylePreset",
    "TimeSignature",
    "VoicedChord",
    "build_diatonic_chords",
    "build_midi",
    "generate_song",
    "get_scale_pitch_classes",
    "render_midi_bytes",
    "voice_lead_progression",
    "write_song_midi",
]
