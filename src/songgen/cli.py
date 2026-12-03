"""Command-line interface and interactive prompt mode for SongGen."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from pydantic import ValidationError

from songgen.generator import generate_song
from songgen.midi_writer import write_song_midi
from songgen.models import (
    DEFAULT_STRUCTURE,
    LEGACY_SCALE_ALIASES,
    NOTE_TO_PC,
    ScaleType,
    SectionKind,
    SongConfig,
    StylePreset,
    TimeSignature,
)


def parse_time_signature(raw: str) -> TimeSignature:
    """Parse time signature from '4/4' or '4 4' syntax into a validated TimeSignature."""
    normalized = raw.strip().replace("/", " ")
    parts = normalized.split()
    if len(parts) != 2:
        raise ValueError(f"Expected time signature like '4/4' or '4 4', got '{raw}'.")
    try:
        numerator, denominator = int(parts[0]), int(parts[1])
    except ValueError as exc:
        raise ValueError(f"Time signature must contain integers, got '{raw}'.") from exc
    return TimeSignature(numerator=numerator, denominator=denominator)


def parse_structure(raw: str) -> tuple[SectionKind, ...]:
    """Parse comma-separated song structure like 'verse,chorus,bridge,chorus'."""
    parts = [p.strip().lower() for p in raw.split(",") if p.strip()]
    if not parts:
        raise ValueError("Structure cannot be empty.")
    return tuple(SectionKind(p) for p in parts)


def _prompt_until_valid(prompt: str, parser, default: str | None = None):
    suffix = f" [{default}]" if default is not None else ""
    while True:
        raw = input(f"{prompt}{suffix}: ").strip()
        if not raw and default is not None:
            raw = default
        try:
            return parser(raw)
        except (ValueError, ValidationError) as exc:
            print(f"Invalid input: {exc}. Please try again.")


def prompt_interactive_config() -> tuple[SongConfig, Path]:
    """Collect a validated SongConfig and output path interactively."""
    print("SongGen Interactive Mode")
    print("=" * 40)

    scale_choices = ", ".join(s.value for s in ScaleType)
    scale = _prompt_until_valid(
        f"Scale ({scale_choices})",
        lambda s: ScaleType(LEGACY_SCALE_ALIASES.get(s.lower(), s.lower())),
        default="major",
    )
    root = _prompt_until_valid(
        "Root note (e.g., C, F#, Bb)",
        lambda r: SongConfig(root=r).root,
        default="C",
    )
    style_choices = ", ".join(s.value for s in StylePreset)
    style = _prompt_until_valid(
        f"Style ({style_choices})",
        lambda s: StylePreset(s.lower()),
        default="pop",
    )
    verse_bars = _prompt_until_valid(
        "Bars per verse (1-64)",
        lambda v: SongConfig(verse_bars=int(v)).verse_bars,
        default="4",
    )
    chorus_bars = _prompt_until_valid(
        "Bars per chorus (1-64)",
        lambda v: SongConfig(chorus_bars=int(v)).chorus_bars,
        default="4",
    )
    bridge_bars = _prompt_until_valid(
        "Bars per bridge (1-64)",
        lambda v: SongConfig(bridge_bars=int(v)).bridge_bars,
        default="4",
    )
    time_sig = _prompt_until_valid(
        "Time signature (e.g., 4/4, 3/4, 6/8)",
        parse_time_signature,
        default="4/4",
    )
    bpm = _prompt_until_valid(
        "Tempo in BPM (20-300)",
        lambda v: SongConfig(bpm=int(v)).bpm,
        default="120",
    )
    seed_val = _prompt_until_valid(
        "Random seed (blank for random)",
        lambda s: None if not s else int(s),
        default="",
    )
    output_path = _prompt_until_valid(
        "Output MIDI file path",
        lambda p: Path(p),
        default="song.mid",
    )

    config = SongConfig(
        scale=scale,
        root=root,
        style=style,
        verse_bars=verse_bars,
        chorus_bars=chorus_bars,
        bridge_bars=bridge_bars,
        time_signature=time_sig,
        bpm=bpm,
        seed=seed_val,
    )
    return config, output_path


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="songgen",
        description="Deterministic, music-theory-aware procedural MIDI song generator.",
    )
    parser.add_argument(
        "-i",
        "--interactive",
        action="store_true",
        help="Run in interactive prompt mode.",
    )
    parser.add_argument(
        "-r",
        "--root",
        default="C",
        help=f"Root note ({', '.join(NOTE_TO_PC.keys())}). Default: C.",
    )
    parser.add_argument(
        "-s",
        "--scale",
        default="major",
        help=(
            f"Musical scale ({', '.join(s.value for s in ScaleType)}; "
            "legacy aliases majscale/minscale supported). Default: major."
        ),
    )
    parser.add_argument(
        "--style",
        default="pop",
        choices=[s.value for s in StylePreset],
        help="Arrangement & GM instrument preset. Default: pop.",
    )
    parser.add_argument(
        "--bpm",
        type=int,
        default=120,
        help="Tempo in BPM (20-300). Default: 120.",
    )
    parser.add_argument(
        "--time-sig",
        default="4/4",
        help="Time signature (e.g., 4/4, 3/4, 6/8, 7/8). Default: 4/4.",
    )
    parser.add_argument("--verse-bars", type=int, default=4, help="Bars per verse (1-64). Default: 4.")
    parser.add_argument("--chorus-bars", type=int, default=4, help="Bars per chorus (1-64). Default: 4.")
    parser.add_argument("--bridge-bars", type=int, default=4, help="Bars per bridge (1-64). Default: 4.")
    parser.add_argument(
        "--solo-bars",
        type=int,
        default=None,
        help="Bars per solo (1-64). Defaults to chorus-bars.",
    )
    parser.add_argument(
        "--structure",
        default=",".join(s.value for s in DEFAULT_STRUCTURE),
        help="Comma-separated sections (verse,chorus,bridge,solo).",
    )
    parser.add_argument("--no-bass", action="store_true", help="Disable the bass track.")
    parser.add_argument("--no-drums", action="store_true", help="Disable the drum track.")
    parser.add_argument(
        "--seed",
        type=int,
        default=None,
        help="Integer RNG seed for bit-exact reproducible output.",
    )
    parser.add_argument(
        "-o",
        "--output",
        default="song.mid",
        help="Output MIDI file path. Default: song.mid.",
    )
    parser.add_argument(
        "--json-out",
        default=None,
        help="Optional path to write the full structured Song JSON.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint returning an exit status code."""
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.interactive:
            config, output_path = prompt_interactive_config()
        else:
            config = SongConfig(
                scale=args.scale,
                root=args.root,
                style=StylePreset(args.style),
                verse_bars=args.verse_bars,
                chorus_bars=args.chorus_bars,
                bridge_bars=args.bridge_bars,
                solo_bars=args.solo_bars,
                time_signature=parse_time_signature(args.time_sig),
                bpm=args.bpm,
                structure=parse_structure(args.structure),
                include_bass=not args.no_bass,
                include_drums=not args.no_drums,
                seed=args.seed,
            )
            output_path = Path(args.output)
    except (ValueError, ValidationError) as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 2

    song = generate_song(config)
    written_path = write_song_midi(song, output_path)

    if args.json_out:
        json_path = Path(args.json_out).expanduser().resolve()
        json_path.parent.mkdir(parents=True, exist_ok=True)
        json_path.write_text(song.model_dump_json(indent=2), encoding="utf-8")

    print(song.format_summary())
    print(f"Saved MIDI: {written_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
