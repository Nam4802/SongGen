/**
 * HiDPI Canvas multi-track Piano Roll renderer with click-to-seek and live playhead.
 */

const HEADER_HEIGHT = 28;
const DRUM_LANE_HEIGHT = 48;
const PITCH_MIN = 34;
const PITCH_MAX = 86;
const NOTE_ROW_HEIGHT = 5;
const LEFT_GUTTER = 44;

const TRACK_COLORS = {
  comping: "#6366f1",
  lead: "#10b981",
  bass: "#f59e0b",
  drums: "#f43f5e",
};

const SECTION_TINTS = {
  verse: "rgba(99, 102, 241, 0.08)",
  chorus: "rgba(16, 185, 129, 0.09)",
  bridge: "rgba(245, 158, 11, 0.08)",
  solo: "rgba(244, 63, 94, 0.09)",
};

export class PianoRollCanvas {
  constructor(canvas, onSeek) {
    this.canvas = canvas;
    this.ctx = canvas.getContext("2d");
    this.onSeek = onSeek;
    this.song = null;
    this.pixelsPerBeat = 24;
    this.playheadBeat = 0;
    this.visibleTracks = {
      comping: true,
      lead: true,
      bass: true,
      drums: true,
    };

    this.canvas.addEventListener("click", (evt) => this._handleClick(evt));
  }

  setSong(song) {
    this.song = song;
    this.playheadBeat = 0;
    this.render();
  }

  setZoom(pixelsPerBeat) {
    this.pixelsPerBeat = Math.max(10, Math.min(64, pixelsPerBeat));
    this.render();
  }

  setTrackVisible(trackName, visible) {
    this.visibleTracks[trackName] = Boolean(visible);
    this.render();
  }

  setPlayhead(beat) {
    this.playheadBeat = beat;
    this.render();
  }

  _handleClick(evt) {
    if (!this.song || typeof this.onSeek !== "function") return;
    const rect = this.canvas.getBoundingClientRect();
    const x = evt.clientX - rect.left;
    if (x < LEFT_GUTTER) return;
    const beat = Math.max(0, Math.min(this.song.total_beats, (x - LEFT_GUTTER) / this.pixelsPerBeat));
    this.onSeek(beat);
  }

  _pitchToY(midi) {
    const clamped = Math.max(PITCH_MIN, Math.min(PITCH_MAX, midi));
    return HEADER_HEIGHT + (PITCH_MAX - clamped) * NOTE_ROW_HEIGHT;
  }

  render() {
    const ctx = this.ctx;
    const pitchRows = PITCH_MAX - PITCH_MIN + 1;
    const melodicHeight = pitchRows * NOTE_ROW_HEIGHT;
    const totalHeight = HEADER_HEIGHT + melodicHeight + DRUM_LANE_HEIGHT;
    const totalBeats = this.song ? this.song.total_beats : 32;
    const cssWidth = Math.max(760, Math.ceil(LEFT_GUTTER + totalBeats * this.pixelsPerBeat + 24));
    const dpr = window.devicePixelRatio || 1;

    if (this.canvas.width !== cssWidth * dpr || this.canvas.height !== totalHeight * dpr) {
      this.canvas.width = cssWidth * dpr;
      this.canvas.height = totalHeight * dpr;
      this.canvas.style.width = `${cssWidth}px`;
      this.canvas.style.height = `${totalHeight}px`;
    }

    ctx.save();
    ctx.scale(dpr, dpr);

    // Background
    ctx.fillStyle = "#0a0d14";
    ctx.fillRect(0, 0, cssWidth, totalHeight);

    // Subtle octave shading and left gutter note labels
    ctx.fillStyle = "#111623";
    ctx.fillRect(0, 0, LEFT_GUTTER, totalHeight);

    ctx.font = "10px ui-monospace, SFMono-Regular, Menlo, monospace";
    for (let midi = PITCH_MIN; midi <= PITCH_MAX; midi += 1) {
      const y = this._pitchToY(midi);
      if (midi % 12 === 0) {
        ctx.fillStyle = "rgba(255, 255, 255, 0.04)";
        ctx.fillRect(LEFT_GUTTER, y, cssWidth - LEFT_GUTTER, NOTE_ROW_HEIGHT);
        ctx.fillStyle = "#8f9bb3";
        const octave = Math.floor(midi / 12) - 1;
        ctx.fillText(`C${octave}`, 8, y + NOTE_ROW_HEIGHT);
      }
    }

    // Drum lane divider
    const drumTop = HEADER_HEIGHT + melodicHeight;
    ctx.fillStyle = "#121726";
    ctx.fillRect(LEFT_GUTTER, drumTop, cssWidth - LEFT_GUTTER, DRUM_LANE_HEIGHT);
    ctx.strokeStyle = "#273046";
    ctx.beginPath();
    ctx.moveTo(0, drumTop);
    ctx.lineTo(cssWidth, drumTop);
    ctx.stroke();
    ctx.fillStyle = "#fda4af";
    ctx.fillText("DRUM", 6, drumTop + 26);

    if (!this.song) {
      ctx.restore();
      return;
    }

    // Section background bands & headers
    for (const sec of this.song.timeline.sections) {
      const x1 = LEFT_GUTTER + sec.start_beat * this.pixelsPerBeat;
      const x2 = LEFT_GUTTER + sec.end_beat * this.pixelsPerBeat;
      ctx.fillStyle = SECTION_TINTS[sec.kind] || "rgba(255,255,255,0.03)";
      ctx.fillRect(x1, HEADER_HEIGHT, x2 - x1, melodicHeight);

      ctx.fillStyle = "#171e2f";
      ctx.fillRect(x1, 0, x2 - x1 - 1, HEADER_HEIGHT);
      ctx.fillStyle = "#d1dcf2";
      ctx.font = "bold 11px ui-sans-serif, system-ui, sans-serif";
      ctx.fillText(sec.kind.toUpperCase(), x1 + 6, 17);
    }

    // Bar grid lines
    const barBeats = this.song.bar_beats || 4;
    ctx.strokeStyle = "rgba(143, 155, 179, 0.16)";
    ctx.lineWidth = 1;
    for (let beat = 0; beat <= totalBeats + 1e-6; beat += barBeats) {
      const x = Math.round(LEFT_GUTTER + beat * this.pixelsPerBeat) + 0.5;
      ctx.beginPath();
      ctx.moveTo(x, HEADER_HEIGHT);
      ctx.lineTo(x, totalHeight);
      ctx.stroke();
    }

    // Render melodic tracks (back-to-front: comping -> bass -> lead)
    const drawMelodic = (events, color, alpha) => {
      ctx.fillStyle = color;
      for (const ev of events) {
        const x = LEFT_GUTTER + ev.start_beat * this.pixelsPerBeat;
        const w = Math.max(3, ev.duration_beats * this.pixelsPerBeat - 1);
        const y = this._pitchToY(ev.midi_pitch);
        ctx.globalAlpha = alpha * (0.45 + 0.55 * (ev.velocity / 127));
        ctx.fillRect(x, y, w, NOTE_ROW_HEIGHT - 0.5);
      }
      ctx.globalAlpha = 1;
    };

    if (this.visibleTracks.comping) {
      drawMelodic(this.song.timeline.comping, TRACK_COLORS.comping, 0.72);
    }
    if (this.visibleTracks.bass) {
      drawMelodic(this.song.timeline.bass, TRACK_COLORS.bass, 0.9);
    }
    if (this.visibleTracks.lead) {
      drawMelodic(this.song.timeline.lead, TRACK_COLORS.lead, 0.96);
    }

    // Render drum hits in bottom drum lane
    if (this.visibleTracks.drums) {
      const laneMap = { 36: 36, 38: 24, 42: 12, 46: 12, 51: 12, 49: 6 };
      ctx.fillStyle = TRACK_COLORS.drums;
      for (const ev of this.song.timeline.drums) {
        const x = LEFT_GUTTER + ev.start_beat * this.pixelsPerBeat;
        const yOffset = laneMap[ev.midi_pitch] ?? 20;
        ctx.globalAlpha = 0.45 + 0.55 * (ev.velocity / 127);
        ctx.fillRect(x, drumTop + yOffset, 4, 5);
      }
      ctx.globalAlpha = 1;
    }

    // Playhead line
    const playheadX = LEFT_GUTTER + this.playheadBeat * this.pixelsPerBeat;
    ctx.strokeStyle = "#ffffff";
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(playheadX, 0);
    ctx.lineTo(playheadX, totalHeight);
    ctx.stroke();

    ctx.restore();
  }
}
