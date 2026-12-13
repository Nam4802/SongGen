/**
 * SongGen Studio Web UI controller.
 * Strict DOM construction only (textContent / createElement / replaceChildren).
 */

import { PianoRollCanvas } from "/static/pianoroll.js";
import { WebAudioSynth } from "/static/synth.js";

const synth = new WebAudioSynth();

const els = {
  form: document.getElementById("config-form"),
  rootSelect: document.getElementById("root-select"),
  scaleSelect: document.getElementById("scale-select"),
  styleSelect: document.getElementById("style-select"),
  bpmInput: document.getElementById("bpm-input"),
  bpmValue: document.getElementById("bpm-value"),
  tsNumInput: document.getElementById("ts-num-input"),
  tsDenSelect: document.getElementById("ts-den-select"),
  verseBars: document.getElementById("verse-bars"),
  chorusBars: document.getElementById("chorus-bars"),
  bridgeBars: document.getElementById("bridge-bars"),
  soloBars: document.getElementById("solo-bars"),
  structureChips: document.getElementById("structure-chips"),
  resetStructureBtn: document.getElementById("reset-structure-btn"),
  includeBass: document.getElementById("include-bass"),
  includeDrums: document.getElementById("include-drums"),
  seedInput: document.getElementById("seed-input"),
  clearSeedBtn: document.getElementById("clear-seed-btn"),
  generateBtn: document.getElementById("generate-btn"),
  playBtn: document.getElementById("play-btn"),
  stopBtn: document.getElementById("stop-btn"),
  volumeSlider: document.getElementById("volume-slider"),
  playheadReadout: document.getElementById("playhead-readout"),
  totalReadout: document.getElementById("total-readout"),
  seedBadge: document.getElementById("seed-badge"),
  downloadMidiBtn: document.getElementById("download-midi-btn"),
  downloadJsonBtn: document.getElementById("download-json-btn"),
  statusBanner: document.getElementById("status-banner"),
  songMeta: document.getElementById("song-meta"),
  chordTimeline: document.getElementById("chord-timeline"),
  canvas: document.getElementById("pianoroll-canvas"),
  pianorollScroll: document.getElementById("pianoroll-scroll"),
  zoomInBtn: document.getElementById("zoom-in-btn"),
  zoomOutBtn: document.getElementById("zoom-out-btn"),
  zoomLabel: document.getElementById("zoom-label"),
};

let defaultStructure = [];
let currentStructure = [];
let currentSong = null;
let rafId = null;
let barPillRefs = [];
let zoomLevel = 24;

const pianoRoll = new PianoRollCanvas(els.canvas, (beat) => {
  if (!currentSong) return;
  if (synth.isPlaying) {
    startPlayback(beat);
  } else {
    pianoRoll.setPlayhead(beat);
    updateReadout(beat);
    highlightActiveBar(beat);
  }
});

function showStatus(message, isError = false) {
  els.statusBanner.textContent = message;
  els.statusBanner.classList.toggle("error", isError);
  els.statusBanner.classList.remove("hidden");
}

function clearStatus() {
  els.statusBanner.classList.add("hidden");
  els.statusBanner.textContent = "";
}

function formatLabel(value) {
  return value.replaceAll("_", " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

function populateSelect(selectEl, values, formatter = (v) => String(v), defaultVal = null) {
  selectEl.replaceChildren();
  for (const val of values) {
    const opt = document.createElement("option");
    opt.value = String(val);
    opt.textContent = formatter(val);
    if (defaultVal !== null && String(val) === String(defaultVal)) {
      opt.selected = true;
    }
    selectEl.appendChild(opt);
  }
}

function renderStructureChips() {
  els.structureChips.replaceChildren();
  currentStructure.forEach((kind, idx) => {
    const chip = document.createElement("button");
    chip.type = "button";
    chip.className = "structure-chip";
    chip.setAttribute("data-kind", kind);
    chip.title = "Click to remove section";
    chip.textContent = `${kind} x`;
    chip.addEventListener("click", () => {
      if (currentStructure.length <= 1) {
        showStatus("Structure must keep at least one section.", true);
        return;
      }
      clearStatus();
      currentStructure.splice(idx, 1);
      renderStructureChips();
    });
    els.structureChips.appendChild(chip);
  });
}

function readConfigPayload(forceExplicitSeed = false) {
  const rawSeed = els.seedInput.value.trim();
  let seed = null;
  if (rawSeed !== "") {
    seed = Number.parseInt(rawSeed, 10);
  } else if (forceExplicitSeed && currentSong) {
    seed = currentSong.seed;
  }

  return {
    root: els.rootSelect.value,
    scale: els.scaleSelect.value,
    style: els.styleSelect.value,
    bpm: Number.parseInt(els.bpmInput.value, 10),
    time_signature: {
      numerator: Number.parseInt(els.tsNumInput.value, 10),
      denominator: Number.parseInt(els.tsDenSelect.value, 10),
    },
    verse_bars: Number.parseInt(els.verseBars.value, 10),
    chorus_bars: Number.parseInt(els.chorusBars.value, 10),
    bridge_bars: Number.parseInt(els.bridgeBars.value, 10),
    solo_bars: Number.parseInt(els.soloBars.value, 10),
    structure: [...currentStructure],
    include_bass: els.includeBass.checked,
    include_drums: els.includeDrums.checked,
    seed,
  };
}

function renderChordTimeline(song) {
  els.chordTimeline.replaceChildren();
  barPillRefs = [];

  for (const sec of song.timeline.sections) {
    const block = document.createElement("div");
    block.className = "section-block";
    block.setAttribute("data-kind", sec.kind);

    const title = document.createElement("div");
    title.className = "section-block-title";
    title.textContent = sec.kind;
    block.appendChild(title);

    const row = document.createElement("div");
    row.className = "chord-bar-row";

    for (const bar of sec.chords) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "chord-pill";
      btn.textContent = bar.label;
      btn.addEventListener("click", () => startPlayback(bar.start_beat));
      row.appendChild(btn);
      barPillRefs.push({
        el: btn,
        start: bar.start_beat,
        end: bar.start_beat + bar.duration_beats,
      });
    }

    block.appendChild(row);
    els.chordTimeline.appendChild(block);
  }
}

function highlightActiveBar(beat) {
  for (const item of barPillRefs) {
    const active = beat >= item.start && beat < item.end;
    item.el.classList.toggle("playing", active);
  }
}

function updateReadout(beat) {
  if (!currentSong) {
    els.playheadReadout.textContent = "Bar 1.1";
    els.totalReadout.textContent = "0 bars";
    return;
  }
  const barBeats = currentSong.bar_beats || 4;
  const barNum = Math.floor(beat / barBeats) + 1;
  const beatInBar = Math.floor(beat % barBeats) + 1;
  const totalBars = Math.round(currentSong.total_beats / barBeats);
  els.playheadReadout.textContent = `Bar ${barNum}.${beatInBar}`;
  els.totalReadout.textContent = `${totalBars} bars`;
}

function stopPlayback() {
  if (rafId !== null) {
    window.cancelAnimationFrame(rafId);
    rafId = null;
  }
  synth.stop();
  els.playBtn.textContent = "Play";
  els.stopBtn.disabled = true;
  pianoRoll.setPlayhead(0);
  updateReadout(0);
  highlightActiveBar(-1);
}

function startPlayback(fromBeat = 0) {
  if (!currentSong) return;
  if (rafId !== null) {
    window.cancelAnimationFrame(rafId);
    rafId = null;
  }

  els.playBtn.textContent = "Restart";
  els.stopBtn.disabled = false;

  synth.play(fromBeat, () => {
    if (rafId !== null) {
      window.cancelAnimationFrame(rafId);
      rafId = null;
    }
    els.playBtn.textContent = "Play";
    els.stopBtn.disabled = true;
    pianoRoll.setPlayhead(0);
    updateReadout(0);
    highlightActiveBar(-1);
  });

  const tick = () => {
    if (!synth.isPlaying) return;
    const beat = synth.getCurrentBeat();
    pianoRoll.setPlayhead(beat);
    updateReadout(beat);
    highlightActiveBar(beat);
    rafId = window.requestAnimationFrame(tick);
  };
  rafId = window.requestAnimationFrame(tick);
}

async function generateCurrentSong() {
  clearStatus();
  stopPlayback();
  els.generateBtn.disabled = true;
  els.generateBtn.textContent = "Generating...";

  try {
    const payload = readConfigPayload(false);
    const res = await fetch("/api/generate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });

    if (!res.ok) {
      const errBody = await res.json().catch(() => ({}));
      const msg = typeof errBody.detail === "string"
        ? errBody.detail
        : "Invalid song configuration. Check your parameters.";
      showStatus(msg, true);
      return;
    }

    const song = await res.json();
    currentSong = song;
    synth.setSong(song);
    pianoRoll.setSong(song);
    renderChordTimeline(song);
    updateReadout(0);

    const cfg = song.config;
    els.seedBadge.textContent = `Seed: ${song.seed}`;
    els.songMeta.textContent =
      `${cfg.root} ${formatLabel(cfg.scale)} · ${cfg.bpm} BPM · ` +
      `${cfg.time_signature.numerator}/${cfg.time_signature.denominator} · ` +
      `${formatLabel(cfg.style)} style`;
    els.downloadMidiBtn.disabled = false;
    els.downloadJsonBtn.disabled = false;
  } catch (_err) {
    showStatus("Failed to reach SongGen server.", true);
  } finally {
    els.generateBtn.disabled = false;
    els.generateBtn.textContent = "Generate Song";
  }
}

async function downloadMidi() {
  if (!currentSong) return;
  clearStatus();
  try {
    const payload = { ...currentSong.config, seed: currentSong.seed };
    const res = await fetch("/api/midi", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!res.ok) {
      showStatus("Failed to render MIDI file.", true);
      return;
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `songgen_${currentSong.config.root.replace("#", "sharp")}_${currentSong.config.scale}_${currentSong.seed}.mid`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  } catch (_err) {
    showStatus("Failed to download MIDI file.", true);
  }
}

function downloadJson() {
  if (!currentSong) return;
  const blob = new Blob([JSON.stringify(currentSong, null, 2)], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `songgen_${currentSong.seed}.json`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

function wireEvents() {
  els.bpmInput.addEventListener("input", () => {
    els.bpmValue.textContent = els.bpmInput.value;
  });

  els.form.addEventListener("submit", (evt) => {
    evt.preventDefault();
    generateCurrentSong();
  });

  els.clearSeedBtn.addEventListener("click", () => {
    els.seedInput.value = "";
    generateCurrentSong();
  });

  els.resetStructureBtn.addEventListener("click", () => {
    currentStructure = [...defaultStructure];
    renderStructureChips();
  });

  document.querySelectorAll("[data-add-section]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const kind = btn.getAttribute("data-add-section");
      if (kind) {
        currentStructure.push(kind);
        renderStructureChips();
      }
    });
  });

  els.playBtn.addEventListener("click", () => startPlayback(0));
  els.stopBtn.addEventListener("click", () => stopPlayback());

  els.volumeSlider.addEventListener("input", () => {
    synth.setVolume(Number(els.volumeSlider.value) / 100);
  });

  els.downloadMidiBtn.addEventListener("click", () => downloadMidi());
  els.downloadJsonBtn.addEventListener("click", () => downloadJson());

  document.querySelectorAll(".track-pill").forEach((pill) => {
    pill.addEventListener("click", () => {
      const track = pill.getAttribute("data-track");
      if (!track) return;
      const enabled = !pill.classList.contains("active");
      pill.classList.toggle("active", enabled);
      synth.setTrackEnabled(track, enabled);
      pianoRoll.setTrackVisible(track, enabled);
    });
  });

  els.zoomInBtn.addEventListener("click", () => {
    zoomLevel = Math.min(60, zoomLevel + 6);
    els.zoomLabel.textContent = `${Math.round((zoomLevel / 24) * 100)}%`;
    pianoRoll.setZoom(zoomLevel);
  });

  els.zoomOutBtn.addEventListener("click", () => {
    zoomLevel = Math.max(12, zoomLevel - 6);
    els.zoomLabel.textContent = `${Math.round((zoomLevel / 24) * 100)}%`;
    pianoRoll.setZoom(zoomLevel);
  });
}

async function init() {
  wireEvents();
  try {
    const res = await fetch("/api/options");
    if (!res.ok) throw new Error("Failed to fetch options");
    const opts = await res.json();

    populateSelect(els.rootSelect, opts.roots, (v) => v, "C");
    populateSelect(els.scaleSelect, opts.scales, formatLabel, "major");
    populateSelect(els.styleSelect, opts.styles, formatLabel, "pop");
    populateSelect(els.tsDenSelect, opts.valid_denominators, (v) => String(v), "4");

    defaultStructure = [...opts.default_structure];
    currentStructure = [...opts.default_structure];
    renderStructureChips();

    await generateCurrentSong();
  } catch (_err) {
    showStatus("Failed to initialize SongGen Studio options.", true);
  }
}

init();
