"""FastAPI web application for SongGen with strict validation, security headers, and rate limiting."""

from __future__ import annotations

import logging
import time
from collections import defaultdict, deque
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict

from songgen.generator import generate_song
from songgen.midi_writer import render_midi_bytes
from songgen.models import (
    DEFAULT_STRUCTURE,
    FLAT_KEY_ROOTS,
    NOTE_TO_PC,
    NoteEvent,
    ScaleType,
    SectionKind,
    Song,
    SongConfig,
    StylePreset,
    VALID_TIME_SIG_DENOMINATORS,
)

logger = logging.getLogger(__name__)

STATIC_DIR = Path(__file__).resolve().parent / "static"

ALLOWED_HTTP_METHODS = frozenset({"GET", "POST", "HEAD"})

CSP_HEADER = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self'; "
    "img-src 'self' data:; "
    "connect-src 'self'; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "form-action 'self'; "
    "frame-ancestors 'none'"
)


class BarChordInfo(BaseModel):
    """Single bar chord marker for the web timeline UI."""

    model_config = ConfigDict(frozen=True)

    bar_index: int
    start_beat: float
    duration_beats: float
    label: str
    midi_notes: tuple[int, ...]


class SectionMarker(BaseModel):
    """Positioned structural section instance in the full song timeline."""

    model_config = ConfigDict(frozen=True)

    kind: SectionKind
    start_beat: float
    end_beat: float
    chords: tuple[BarChordInfo, ...]


class SongTimeline(BaseModel):
    """Flattened absolute-beat tracks for Web Audio playback and piano-roll visualization."""

    model_config = ConfigDict(frozen=True)

    comping: tuple[NoteEvent, ...]
    lead: tuple[NoteEvent, ...]
    bass: tuple[NoteEvent, ...]
    drums: tuple[NoteEvent, ...]
    sections: tuple[SectionMarker, ...]


class GenerateSongResponse(BaseModel):
    """Validated JSON response returned by POST /api/generate."""

    model_config = ConfigDict(frozen=True)

    seed: int
    config: SongConfig
    total_beats: float
    bar_beats: float
    summary: str
    timeline: SongTimeline


class OptionsResponse(BaseModel):
    """Available generator parameters for populating the web UI controls."""

    model_config = ConfigDict(frozen=True)

    roots: tuple[str, ...]
    scales: tuple[str, ...]
    styles: tuple[str, ...]
    sections: tuple[str, ...]
    valid_denominators: tuple[int, ...]
    default_structure: tuple[str, ...]


class SlidingWindowRateLimiter:
    """Simple in-memory per-client sliding-window rate limiter."""

    def __init__(self, max_requests: int = 120, window_seconds: float = 60.0) -> None:
        self._max_requests = max_requests
        self._window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, client_key: str) -> bool:
        now = time.monotonic()
        cutoff = now - self._window_seconds
        bucket = self._hits[client_key]
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if len(bucket) >= self._max_requests:
            return False
        bucket.append(now)
        return True


def _build_timeline(song: Song) -> SongTimeline:
    """Flatten section-relative note events into an absolute-beat multi-track timeline."""
    use_flats = song.config.root in FLAT_KEY_ROOTS
    bar_beats = float(song.config.time_signature.bar_beats)

    comping: list[NoteEvent] = []
    lead: list[NoteEvent] = []
    bass: list[NoteEvent] = []
    drums: list[NoteEvent] = []
    section_markers: list[SectionMarker] = []

    offset = 0.0
    global_bar = 0
    for kind in song.config.structure:
        sec = song.sections[kind]
        bar_infos: list[BarChordInfo] = []
        for idx, vc in enumerate(sec.chords):
            bar_infos.append(
                BarChordInfo(
                    bar_index=global_bar + idx,
                    start_beat=offset + idx * bar_beats,
                    duration_beats=bar_beats,
                    label=vc.chord.label(use_flats=use_flats),
                    midi_notes=vc.midi_notes,
                )
            )

        for ev in sec.comping:
            comping.append(ev.model_copy(update={"start_beat": offset + ev.start_beat}))
        for ev in sec.lead:
            lead.append(ev.model_copy(update={"start_beat": offset + ev.start_beat}))
        for ev in sec.bass:
            bass.append(ev.model_copy(update={"start_beat": offset + ev.start_beat}))
        for ev in sec.drums:
            drums.append(ev.model_copy(update={"start_beat": offset + ev.start_beat}))

        section_markers.append(
            SectionMarker(
                kind=kind,
                start_beat=offset,
                end_beat=offset + sec.duration_beats,
                chords=tuple(bar_infos),
            )
        )
        offset += sec.duration_beats
        global_bar += len(sec.chords)

    return SongTimeline(
        comping=tuple(comping),
        lead=tuple(lead),
        bass=tuple(bass),
        drums=tuple(drums),
        sections=tuple(section_markers),
    )


def _safe_midi_filename(song: Song) -> str:
    """Build a strictly sanitized ASCII download filename from validated model tokens only."""
    safe_root = song.config.root.replace("#", "sharp")
    safe_scale = song.config.scale.value
    safe_style = song.config.style.value
    return f"songgen_{safe_root}_{safe_scale}_{safe_style}_{song.seed}.mid"


def create_app(
    rate_limit_max_requests: int = 120,
    rate_limit_window_seconds: float = 60.0,
) -> FastAPI:
    """Create and configure the SongGen FastAPI application.

    TODO(security): This app is designed for local single-user use bound to 127.0.0.1.
    Add authentication, CSRF protection, and TLS termination before exposing over a network.
    """
    app = FastAPI(
        title="SongGen Web UI",
        version="2.0.0",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    limiter = SlidingWindowRateLimiter(
        max_requests=rate_limit_max_requests,
        window_seconds=rate_limit_window_seconds,
    )

    @app.middleware("http")
    async def security_and_rate_limit_middleware(request: Request, call_next) -> Response:
        if request.method not in ALLOWED_HTTP_METHODS:
            response = JSONResponse(
                status_code=405,
                content={"detail": "Method not allowed."},
            )
        elif request.url.path.startswith("/api/"):
            client_ip = request.client.host if request.client else "unknown"
            if not limiter.allow(client_ip):
                response = JSONResponse(
                    status_code=429,
                    content={"detail": "Rate limit exceeded. Please wait before retrying."},
                )
            else:
                response = await call_next(request)
        else:
            response = await call_next(request)

        response.headers["Content-Security-Policy"] = CSP_HEADER
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error while handling %s %s", request.method, request.url.path)
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error."},
        )

    @app.get("/", include_in_schema=False)
    async def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html", media_type="text/html; charset=utf-8")

    @app.get("/api/options", response_model=OptionsResponse)
    async def get_options() -> OptionsResponse:
        return OptionsResponse(
            roots=tuple(NOTE_TO_PC.keys()),
            scales=tuple(s.value for s in ScaleType),
            styles=tuple(s.value for s in StylePreset),
            sections=tuple(s.value for s in SectionKind),
            valid_denominators=tuple(sorted(VALID_TIME_SIG_DENOMINATORS)),
            default_structure=tuple(s.value for s in DEFAULT_STRUCTURE),
        )

    @app.post("/api/generate", response_model=GenerateSongResponse)
    async def api_generate(config: SongConfig) -> GenerateSongResponse:
        song = generate_song(config)
        return GenerateSongResponse(
            seed=song.seed,
            config=song.config,
            total_beats=song.total_beats,
            bar_beats=float(song.config.time_signature.bar_beats),
            summary=song.format_summary(),
            timeline=_build_timeline(song),
        )

    @app.post("/api/midi")
    async def api_midi(config: SongConfig) -> Response:
        song = generate_song(config)
        midi_bytes = render_midi_bytes(song)
        filename = _safe_midi_filename(song)
        return Response(
            content=midi_bytes,
            media_type="audio/midi",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "X-SongGen-Seed": str(song.seed),
            },
        )

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    return app
