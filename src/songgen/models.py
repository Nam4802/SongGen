"""Strict Pydantic domain models for SongGen."""

from __future__ import annotations

import math
from enum import Enum
from fractions import Fraction
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

NOTE_TO_PC: dict[str, int] = {
    "C": 0,
    "C#": 1,
    "Db": 1,
    "D": 2,
    "D#": 3,
    "Eb": 3,
    "E": 4,
    "F": 5,
    "F#": 6,
    "Gb": 6,
    "G": 7,
    "G#": 8,
    "Ab": 8,
    "A": 9,
    "A#": 10,
    "Bb": 10,
    "B": 11,
}

PC_TO_SHARP: dict[int, str] = {
    0: "C",
    1: "C#",
    2: "D",
    3: "D#",
    4: "E",
    5: "F",
    6: "F#",
    7: "G",
    8: "G#",
    9: "A",
    10: "A#",
    11: "B",
}

PC_TO_FLAT: dict[int, str] = {
    0: "C",
    1: "Db",
    2: "D",
    3: "Eb",
    4: "E",
    5: "F",
    6: "Gb",
    7: "G",
    8: "Ab",
    9: "A",
    10: "Bb",
    11: "B",
}

FLAT_KEY_ROOTS: frozenset[str] = frozenset({"F", "Bb", "Eb", "Ab", "Db", "Gb"})

VALID_TIME_SIG_DENOMINATORS: frozenset[int] = frozenset({1, 2, 4, 8, 16, 32})

LEGACY_SCALE_ALIASES: dict[str, str] = {
    "majscale": "major",
    "minscale": "minor",
}


class ScaleType(str, Enum):
    """Supported musical scales and modes."""

    MAJOR = "major"
    MINOR = "minor"
    DORIAN = "dorian"
    MIXOLYDIAN = "mixolydian"
    HARMONIC_MINOR = "harmonic_minor"
    PENTATONIC_MAJOR = "pentatonic_major"
    PENTATONIC_MINOR = "pentatonic_minor"


class SectionKind(str, Enum):
    """Named structural sections of a song."""

    VERSE = "verse"
    CHORUS = "chorus"
    BRIDGE = "bridge"
    SOLO = "solo"


class StylePreset(str, Enum):
    """Arrangement and General MIDI instrumentation presets."""

    POP = "pop"
    ROCK = "rock"
    JAZZ = "jazz"
    LOFI = "lofi"
    CINEMATIC = "cinematic"


HarmonicFunction = Literal["tonic", "predominant", "dominant"]

DEFAULT_STRUCTURE: tuple[SectionKind, ...] = (
    SectionKind.VERSE,
    SectionKind.VERSE,
    SectionKind.CHORUS,
    SectionKind.VERSE,
    SectionKind.VERSE,
    SectionKind.CHORUS,
    SectionKind.BRIDGE,
    SectionKind.SOLO,
    SectionKind.CHORUS,
    SectionKind.CHORUS,
)


class TimeSignature(BaseModel):
    """Validated musical time signature with exact rational beat math."""

    model_config = ConfigDict(frozen=True)

    numerator: int = Field(default=4, ge=1, le=32)
    denominator: int = Field(default=4, ge=1, le=32)

    @field_validator("denominator")
    @classmethod
    def validate_power_of_two(cls, value: int) -> int:
        if value not in VALID_TIME_SIG_DENOMINATORS:
            allowed = ", ".join(str(d) for d in sorted(VALID_TIME_SIG_DENOMINATORS))
            raise ValueError(
                f"Time signature denominator must be a power of 2 ({allowed}), got {value}."
            )
        return value

    @property
    def bar_beats(self) -> Fraction:
        """Exact length of one bar in quarter-note beats."""
        return Fraction(4 * self.numerator, self.denominator)

    @property
    def beat_duration(self) -> Fraction:
        """Exact length of one denominator beat in quarter notes."""
        return Fraction(4, self.denominator)

    @property
    def midi_denominator_power(self) -> int:
        """Exponent n where denominator == 2**n, required by Standard MIDI File meta events."""
        return int(math.log2(self.denominator))

    def __str__(self) -> str:
        return f"{self.numerator}/{self.denominator}"


class Chord(BaseModel):
    """Immutable harmonic chord represented by pitch classes."""

    model_config = ConfigDict(frozen=True)

    symbol_suffix: str
    root_pc: int = Field(ge=0, le=11)
    pitch_classes: tuple[int, ...] = Field(min_length=2)
    degree: int = Field(default=0, ge=0, le=6)
    function: HarmonicFunction = "tonic"

    @field_validator("pitch_classes")
    @classmethod
    def validate_pitch_classes(cls, pcs: tuple[int, ...]) -> tuple[int, ...]:
        for pc in pcs:
            if not 0 <= pc <= 11:
                raise ValueError(f"Pitch class must be in [0, 11], got {pc}.")
        return pcs

    @model_validator(mode="after")
    def validate_root_membership(self) -> Chord:
        if self.pitch_classes[0] != self.root_pc:
            raise ValueError(
                f"First pitch class ({self.pitch_classes[0]}) must match root_pc ({self.root_pc})."
            )
        return self

    def label(self, use_flats: bool = False) -> str:
        """Return a human-readable chord symbol such as 'Am7' or 'F#dim'."""
        pc_map = PC_TO_FLAT if use_flats else PC_TO_SHARP
        return f"{pc_map[self.root_pc]}{self.symbol_suffix}"


class VoicedChord(BaseModel):
    """A Chord realized as concrete voice-led MIDI pitches."""

    model_config = ConfigDict(frozen=True)

    chord: Chord
    midi_notes: tuple[int, ...] = Field(min_length=2)

    @field_validator("midi_notes")
    @classmethod
    def validate_midi_notes(cls, notes: tuple[int, ...]) -> tuple[int, ...]:
        for pitch in notes:
            if not 0 <= pitch <= 127:
                raise ValueError(f"MIDI pitch must be in [0, 127], got {pitch}.")
        return notes


class NoteEvent(BaseModel):
    """A concrete MIDI note event relative to its section start (in quarter-note beats)."""

    model_config = ConfigDict(frozen=True)

    midi_pitch: int = Field(ge=0, le=127)
    start_beat: float = Field(ge=0.0)
    duration_beats: float = Field(gt=0.0)
    velocity: int = Field(ge=1, le=127)


class SectionTrackData(BaseModel):
    """Generated multi-track events for a single song section."""

    model_config = ConfigDict(frozen=True)

    kind: SectionKind
    chords: tuple[VoicedChord, ...] = Field(min_length=1)
    comping: tuple[NoteEvent, ...]
    lead: tuple[NoteEvent, ...]
    bass: tuple[NoteEvent, ...]
    drums: tuple[NoteEvent, ...]
    duration_beats: float = Field(gt=0.0)


class SongConfig(BaseModel):
    """Validated user configuration for song generation."""

    model_config = ConfigDict(frozen=True)

    scale: ScaleType = ScaleType.MAJOR
    root: str = "C"
    verse_bars: int = Field(default=4, ge=1, le=64)
    chorus_bars: int = Field(default=4, ge=1, le=64)
    bridge_bars: int = Field(default=4, ge=1, le=64)
    solo_bars: int | None = Field(default=None, ge=1, le=64)
    time_signature: TimeSignature = Field(default_factory=TimeSignature)
    bpm: int = Field(default=120, ge=20, le=300)
    style: StylePreset = StylePreset.POP
    structure: tuple[SectionKind, ...] = DEFAULT_STRUCTURE
    include_bass: bool = True
    include_drums: bool = True
    seed: int | None = Field(default=None, ge=0, le=2**32 - 1)

    @field_validator("scale", mode="before")
    @classmethod
    def normalize_scale(cls, value: object) -> object:
        if isinstance(value, str):
            normalized = value.strip().lower()
            return LEGACY_SCALE_ALIASES.get(normalized, normalized)
        return value

    @field_validator("root")
    @classmethod
    def normalize_root(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Root note cannot be empty.")
        canonical = cleaned[0].upper() + cleaned[1:]
        if canonical not in NOTE_TO_PC:
            allowed = ", ".join(NOTE_TO_PC.keys())
            raise ValueError(f"Invalid root note '{value}'. Valid notes: {allowed}.")
        return canonical

    @field_validator("structure")
    @classmethod
    def validate_structure(cls, value: tuple[SectionKind, ...]) -> tuple[SectionKind, ...]:
        if not value:
            raise ValueError("Song structure must contain at least one section.")
        return value

    def bars_for_section(self, kind: SectionKind) -> int:
        if kind is SectionKind.VERSE:
            return self.verse_bars
        if kind is SectionKind.CHORUS:
            return self.chorus_bars
        if kind is SectionKind.BRIDGE:
            return self.bridge_bars
        return self.solo_bars if self.solo_bars is not None else self.chorus_bars


class Song(BaseModel):
    """Complete immutable generated song with provenance metadata."""

    model_config = ConfigDict(frozen=True)

    config: SongConfig
    seed: int = Field(ge=0, le=2**32 - 1)
    scale_pitch_classes: tuple[int, ...]
    sections: dict[SectionKind, SectionTrackData]

    @property
    def total_beats(self) -> float:
        return sum(self.sections[kind].duration_beats for kind in self.config.structure)

    def format_summary(self) -> str:
        """Format a readable multi-line summary of key, seed, structure, and chords."""
        use_flats = self.config.root in FLAT_KEY_ROOTS
        structure_str = " - ".join(s.value.capitalize() for s in self.config.structure)
        lines = [
            f"Key:       {self.config.root} {self.config.scale.value.replace('_', ' ').title()}",
            f"Tempo:     {self.config.bpm} BPM | Time Signature: {self.config.time_signature} | Style: {self.config.style.value}",
            f"Seed:      {self.seed}",
            f"Structure: {structure_str}",
            "Progressions:",
        ]
        for kind in (SectionKind.VERSE, SectionKind.CHORUS, SectionKind.BRIDGE, SectionKind.SOLO):
            if kind in self.sections:
                chord_labels = " | ".join(
                    vc.chord.label(use_flats=use_flats) for vc in self.sections[kind].chords
                )
                lines.append(f"  {kind.value.capitalize():<7}: {chord_labels}")
        return "\n".join(lines)
