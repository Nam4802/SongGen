# SongGen

A deterministic, music-theory-aware procedural MIDI song generator in Python.

## Features

- **Multi-track MIDI output**: Voice-led chord comping, contour-bounded lead melody, walking/groove bassline, and General MIDI Channel 9 drums.
- **Music-theory engine**:
  - 7 scales & modes: `major`, `minor`, `dorian`, `mixolydian`, `harmonic_minor`, `pentatonic_major`, `pentatonic_minor` (legacy `majscale`/`minscale` aliases supported).
  - Automatic diatonic triad and 7th chord derivation with smooth voice-leading inversion selection.
  - Curated progressions plus a functional-harmony Markov fallback (`tonic -> predominant -> dominant -> tonic`) for any bar count.
  - Phrased melodies with bounded stepwise contour, motif repetition, passing tones on weak beats, intentional rests, and dynamic velocities.
- **Style presets**: `pop`, `rock`, `jazz`, `lofi`, and `cinematic` with matched General MIDI instruments and comping/groove patterns.
- **Bit-exact reproducibility**: Isolated `random.Random(seed)` RNG with the seed printed on every run and strict Pydantic v2 boundary validation.
- **Exact rational timing**: Arbitrary valid time signatures (`4/4`, `3/4`, `6/8`, `5/4`, `7/8`, `7/16`, etc.) handled with `fractions.Fraction` math.

## Installation

Using `uv`:

```bash
uv sync --extra dev
```

Or with `pip`:

```bash
pip install -e ".[dev]"
```

## Usage

### Web UI (SongGen Studio)

Launch the local DAW-style Web UI (with live Web Audio synth playback, interactive multi-track piano roll, chord timeline, and instant MIDI/JSON download):

```bash
uv run songgen-web
# Opens on http://127.0.0.1:8000 (customizable via --port)
```

### CLI

```bash
# Generate a reproducible Lo-Fi track in D Dorian
uv run songgen --root D --scale dorian --style lofi --bpm 88 --seed 42 -o lofi_d_dorian.mid

# Generate a Rock track in E Minor with 7/8 time signature and JSON dump
uv run songgen --root E --scale minor --style rock --time-sig 7/8 --bpm 135 --seed 99 -o rock_7_8.mid --json-out rock_7_8.json

# Interactive prompt mode
uv run songgen --interactive

# Module execution
uv run python -m songgen --root C --scale major --seed 7 -o song.mid
```

### Python API

```python
from songgen import ScaleType, SongConfig, StylePreset, TimeSignature, generate_song, write_song_midi

config = SongConfig(
    root="F",
    scale=ScaleType.MAJOR,
    style=StylePreset.JAZZ,
    bpm=116,
    time_signature=TimeSignature(numerator=4, denominator=4),
    seed=2026,
)
song = generate_song(config)
print(song.format_summary())
write_song_midi(song, "jazz_f_major.mid")
```

## Testing

```bash
uv run pytest
```
