"""Tests for the SongGen FastAPI Web UI, MIDI streaming, and security controls."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from songgen.web.app import STATIC_DIR, create_app


def test_index_and_static_assets_include_security_headers() -> None:
    client = TestClient(create_app())
    res = client.get("/")
    assert res.status_code == 200
    assert "text/html" in res.headers["content-type"]
    assert "default-src 'self'" in res.headers["content-security-policy"]
    assert "frame-ancestors 'none'" in res.headers["content-security-policy"]
    assert res.headers["x-content-type-options"] == "nosniff"
    assert res.headers["x-frame-options"] == "DENY"
    assert res.headers["referrer-policy"] == "no-referrer"
    assert "camera=()" in res.headers["permissions-policy"]

    for asset in ("styles.css", "app.js", "synth.js", "pianoroll.js"):
        asset_res = client.get(f"/static/{asset}")
        assert asset_res.status_code == 200


def test_api_options_returns_canonical_choices() -> None:
    client = TestClient(create_app())
    res = client.get("/api/options")
    assert res.status_code == 200
    assert res.headers["cache-control"] == "no-store"

    data = res.json()
    assert "C" in data["roots"]
    assert "dorian" in data["scales"]
    assert "lofi" in data["styles"]
    assert data["valid_denominators"] == [1, 2, 4, 8, 16, 32]
    assert len(data["default_structure"]) == 10


def test_api_generate_is_deterministic_and_returns_full_timeline() -> None:
    client = TestClient(create_app())
    payload = {
        "root": "D",
        "scale": "dorian",
        "style": "lofi",
        "bpm": 88,
        "time_signature": {"numerator": 4, "denominator": 4},
        "verse_bars": 4,
        "chorus_bars": 4,
        "bridge_bars": 2,
        "solo_bars": 4,
        "structure": ["verse", "chorus", "bridge"],
        "include_bass": True,
        "include_drums": True,
        "seed": 42,
    }
    res_a = client.post("/api/generate", json=payload)
    res_b = client.post("/api/generate", json=payload)

    assert res_a.status_code == 200
    assert res_b.status_code == 200
    assert res_a.json() == res_b.json()

    body = res_a.json()
    assert body["seed"] == 42
    assert body["total_beats"] == 40.0  # (4 + 4 + 2) bars * 4 beats
    assert len(body["timeline"]["sections"]) == 3
    assert len(body["timeline"]["comping"]) > 0
    assert len(body["timeline"]["lead"]) > 0
    assert len(body["timeline"]["bass"]) > 0
    assert len(body["timeline"]["drums"]) > 0


def test_api_midi_streams_valid_reproducible_smf() -> None:
    client = TestClient(create_app())
    payload = {"root": "F#", "scale": "minor", "style": "rock", "bpm": 130, "seed": 99}

    res_a = client.post("/api/midi", json=payload)
    res_b = client.post("/api/midi", json=payload)

    assert res_a.status_code == 200
    assert res_a.headers["content-type"] == "audio/midi"
    assert res_a.headers["x-content-type-options"] == "nosniff"
    assert res_a.headers["cache-control"] == "no-store"
    assert 'attachment; filename="songgen_Fsharp_minor_rock_99.mid"' == res_a.headers["content-disposition"]
    assert res_a.content[:4] == b"MThd"
    assert res_a.content == res_b.content


def test_api_rejects_invalid_config_with_422() -> None:
    client = TestClient(create_app())
    bad_payload = {
        "root": "H",
        "bpm": 0,
        "time_signature": {"numerator": 4, "denominator": 3},
    }
    res = client.post("/api/generate", json=bad_payload)
    assert res.status_code == 422


def test_disallowed_http_methods_return_405() -> None:
    client = TestClient(create_app())
    for method in ("PUT", "DELETE", "PATCH"):
        res = client.request(method, "/api/generate")
        assert res.status_code == 405
        assert res.headers["x-frame-options"] == "DENY"


def test_api_rate_limiting_enforces_429() -> None:
    client = TestClient(create_app(rate_limit_max_requests=2, rate_limit_window_seconds=60.0))
    assert client.get("/api/options").status_code == 200
    assert client.get("/api/options").status_code == 200
    limited = client.get("/api/options")
    assert limited.status_code == 429
    assert "Rate limit" in limited.json()["detail"]


def test_frontend_js_avoids_unsafe_dom_sinks() -> None:
    """Verify static frontend scripts do not use XSS-prone DOM sinks or blocking dialogs."""
    forbidden_tokens = (
        "innerHTML",
        "outerHTML",
        "document.write",
        "insertAdjacentHTML",
        "eval(",
        "alert(",
        "confirm(",
        "prompt(",
    )
    for js_file in Path(STATIC_DIR).glob("*.js"):
        source = js_file.read_text(encoding="utf-8")
        for token in forbidden_tokens:
            assert token not in source, f"Forbidden token {token!r} found in {js_file.name}"
