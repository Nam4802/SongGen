"""Packaged JSON data loaders with Pydantic validation and CWD-independent resolution."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, model_validator

from songgen.models import ScaleType, SectionKind

DATA_DIR: Path = Path(__file__).resolve().parent / "data"


class NoteWeightLibrary(BaseModel):
    """Validated duration options and per-section selection weights."""

    model_config = ConfigDict(frozen=True)

    durations: tuple[float, ...] = Field(min_length=1)
    section_duration_weights: dict[SectionKind, tuple[int, ...]]

    @model_validator(mode="after")
    def validate_weights_alignment(self) -> NoteWeightLibrary:
        for dur in self.durations:
            if dur <= 0:
                raise ValueError(f"All note durations must be > 0, got {dur}.")
        for kind, weights in self.section_duration_weights.items():
            if len(weights) != len(self.durations):
                raise ValueError(
                    f"Weight count ({len(weights)}) for {kind.value} must match "
                    f"durations count ({len(self.durations)})."
                )
            if any(w < 0 for w in weights) or sum(weights) <= 0:
                raise ValueError(f"Weights for {kind.value} must be non-negative with sum > 0.")
        return self


class ProgressionLibrary(BaseModel):
    """Validated curated scale-degree chord progressions keyed by scale and bar count."""

    model_config = ConfigDict(frozen=True)

    progressions: dict[ScaleType, dict[int, tuple[tuple[int, ...], ...]]]

    @model_validator(mode="after")
    def validate_degrees(self) -> ProgressionLibrary:
        for scale, by_bars in self.progressions.items():
            for bar_count, templates in by_bars.items():
                if bar_count <= 0:
                    raise ValueError(f"Invalid bar count {bar_count} for {scale.value}.")
                for tpl in templates:
                    if len(tpl) != bar_count:
                        raise ValueError(
                            f"Template {tpl} in {scale.value} has length {len(tpl)}, expected {bar_count}."
                        )
                    if any(not 0 <= deg <= 6 for deg in tpl):
                        raise ValueError(f"Scale degrees must be in [0, 6], got {tpl}.")
        return self


@lru_cache(maxsize=1)
def load_progression_library(path: Path | None = None) -> ProgressionLibrary:
    """Load and validate the chord progression library from package data or custom path."""
    target = path or (DATA_DIR / "chordproglib.json")
    raw = json.loads(target.read_text(encoding="utf-8"))
    parsed: dict[ScaleType, dict[int, tuple[tuple[int, ...], ...]]] = {}
    for scale_key, bar_map in raw.items():
        scale = ScaleType(scale_key)
        parsed[scale] = {
            int(bar_str): tuple(tuple(int(d) for d in prog) for prog in progs)
            for bar_str, progs in bar_map.items()
        }
    return ProgressionLibrary(progressions=parsed)


@lru_cache(maxsize=1)
def load_note_library(path: Path | None = None) -> NoteWeightLibrary:
    """Load and validate note duration weights from package data or custom path."""
    target = path or (DATA_DIR / "notelib.json")
    raw = json.loads(target.read_text(encoding="utf-8"))
    return NoteWeightLibrary.model_validate(raw)
