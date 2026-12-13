/**
 * Pure Web Audio API lookahead synthesizer for multi-track SongGen playback.
 * Supports Chords, Lead, Bass, and synthesized GM Drums with zero external dependencies.
 */

const LOOKAHEAD_MS = 40;
const SCHEDULE_AHEAD_SEC = 0.18;

function midiToFreq(midi) {
  return 440 * Math.pow(2, (midi - 69) / 12);
}

export class WebAudioSynth {
  constructor() {
    this.ctx = null;
    this.masterGain = null;
    this.noiseBuffer = null;
    this.song = null;
    this.isPlaying = false;
    this.startTimeCtx = 0;
    this.startBeat = 0;
    this.scheduledUpToBeat = 0;
    this.timerId = null;
    this.volume = 0.75;
    this.activeTracks = {
      comping: true,
      lead: true,
      bass: true,
      drums: true,
    };
    this.onStopCallback = null;
  }

  _ensureContext() {
    if (!this.ctx) {
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      this.ctx = new AudioCtx();
      this.masterGain = this.ctx.createGain();
      this.masterGain.gain.value = this.volume * 0.45;
      this.masterGain.connect(this.ctx.destination);
      this.noiseBuffer = this._createNoiseBuffer(this.ctx);
    }
    if (this.ctx.state === "suspended") {
      this.ctx.resume();
    }
  }

  _createNoiseBuffer(ctx) {
    const length = ctx.sampleRate;
    const buffer = ctx.createBuffer(1, length, ctx.sampleRate);
    const data = buffer.getChannelData(0);
    for (let i = 0; i < length; i += 1) {
      data[i] = Math.random() * 2 - 1;
    }
    return buffer;
  }

  setSong(song) {
    this.stop();
    this.song = song;
  }

  setVolume(normalized) {
    this.volume = Math.max(0, Math.min(1, normalized));
    if (this.masterGain && this.ctx) {
      this.masterGain.gain.setTargetAtTime(this.volume * 0.45, this.ctx.currentTime, 0.02);
    }
  }

  setTrackEnabled(trackName, enabled) {
    this.activeTracks[trackName] = Boolean(enabled);
  }

  getCurrentBeat() {
    if (!this.song) return 0;
    if (!this.isPlaying || !this.ctx) return this.startBeat;
    const elapsedSec = Math.max(0, this.ctx.currentTime - this.startTimeCtx);
    const beatsPerSec = this.song.config.bpm / 60;
    return Math.min(this.song.total_beats, this.startBeat + elapsedSec * beatsPerSec);
  }

  play(fromBeat = 0, onStop = null) {
    if (!this.song) return;
    this.stop();
    this._ensureContext();

    this.isPlaying = true;
    this.onStopCallback = onStop;
    this.startBeat = Math.max(0, Math.min(fromBeat, this.song.total_beats));
    this.startTimeCtx = this.ctx.currentTime + 0.05;
    this.scheduledUpToBeat = this.startBeat - 1e-6;

    this._scheduleWindow();
    this.timerId = window.setInterval(() => this._scheduleWindow(), LOOKAHEAD_MS);
  }

  stop() {
    if (this.timerId !== null) {
      window.clearInterval(this.timerId);
      this.timerId = null;
    }
    const wasPlaying = this.isPlaying;
    this.isPlaying = false;
    this.startBeat = 0;
    if (this.masterGain && this.ctx) {
      // Gently silence ringing voices on stop without clicking.
      const now = this.ctx.currentTime;
      this.masterGain.gain.cancelScheduledValues(now);
      this.masterGain.gain.setTargetAtTime(0.0001, now, 0.015);
      window.setTimeout(() => {
        if (!this.isPlaying && this.masterGain && this.ctx) {
          this.masterGain.gain.setTargetAtTime(this.volume * 0.45, this.ctx.currentTime, 0.02);
        }
      }, 60);
    }
    if (wasPlaying && typeof this.onStopCallback === "function") {
      const cb = this.onStopCallback;
      this.onStopCallback = null;
      cb();
    }
  }

  _scheduleWindow() {
    if (!this.isPlaying || !this.song || !this.ctx) return;

    const secPerBeat = 60 / this.song.config.bpm;
    const currentBeat = this.getCurrentBeat();
    if (currentBeat >= this.song.total_beats) {
      this.stop();
      return;
    }

    const windowEndBeat = Math.min(
      this.song.total_beats,
      currentBeat + SCHEDULE_AHEAD_SEC / secPerBeat
    );
    const windowStartBeat = this.scheduledUpToBeat;

    const style = this.song.config.style;
    const timeline = this.song.timeline;

    const scheduleTrack = (events, handler) => {
      for (const ev of events) {
        if (ev.start_beat > windowStartBeat && ev.start_beat <= windowEndBeat) {
          const when = this.startTimeCtx + (ev.start_beat - this.startBeat) * secPerBeat;
          const dur = Math.max(0.03, ev.duration_beats * secPerBeat);
          handler(ev, when, dur);
        }
      }
    };

    if (this.activeTracks.comping) {
      scheduleTrack(timeline.comping, (ev, when, dur) =>
        this._playCompingVoice(ev.midi_pitch, when, dur, ev.velocity / 127, style)
      );
    }
    if (this.activeTracks.lead) {
      scheduleTrack(timeline.lead, (ev, when, dur) =>
        this._playLeadVoice(ev.midi_pitch, when, dur, ev.velocity / 127, style)
      );
    }
    if (this.activeTracks.bass) {
      scheduleTrack(timeline.bass, (ev, when, dur) =>
        this._playBassVoice(ev.midi_pitch, when, dur, ev.velocity / 127)
      );
    }
    if (this.activeTracks.drums) {
      scheduleTrack(timeline.drums, (ev, when, _dur) =>
        this._playDrumVoice(ev.midi_pitch, when, ev.velocity / 127)
      );
    }

    this.scheduledUpToBeat = windowEndBeat;
  }

  _playCompingVoice(midi, when, dur, vel, style) {
    const osc = this.ctx.createOscillator();
    const filter = this.ctx.createBiquadFilter();
    const gain = this.ctx.createGain();

    osc.type = style === "rock" ? "sawtooth" : style === "cinematic" ? "sawtooth" : "triangle";
    osc.frequency.setValueAtTime(midiToFreq(midi), when);

    filter.type = "lowpass";
    filter.frequency.setValueAtTime(style === "lofi" ? 1300 : style === "rock" ? 2400 : 1900, when);

    const peak = vel * 0.16;
    const attack = style === "cinematic" ? 0.08 : 0.015;
    gain.gain.setValueAtTime(0.0001, when);
    gain.gain.linearRampToValueAtTime(peak, when + attack);
    gain.gain.exponentialRampToValueAtTime(Math.max(0.0001, peak * 0.55), when + dur * 0.85);
    gain.gain.exponentialRampToValueAtTime(0.0001, when + dur + 0.05);

    osc.connect(filter);
    filter.connect(gain);
    gain.connect(this.masterGain);

    osc.start(when);
    osc.stop(when + dur + 0.07);
  }

  _playLeadVoice(midi, when, dur, vel, style) {
    const osc = this.ctx.createOscillator();
    const filter = this.ctx.createBiquadFilter();
    const gain = this.ctx.createGain();

    osc.type = style === "jazz" || style === "lofi" ? "sine" : style === "rock" ? "sawtooth" : "triangle";
    osc.frequency.setValueAtTime(midiToFreq(midi), when);

    filter.type = "lowpass";
    filter.frequency.setValueAtTime(style === "lofi" ? 2200 : 3800, when);

    const peak = vel * 0.24;
    gain.gain.setValueAtTime(0.0001, when);
    gain.gain.linearRampToValueAtTime(peak, when + 0.012);
    gain.gain.exponentialRampToValueAtTime(Math.max(0.0001, peak * 0.6), when + dur * 0.8);
    gain.gain.exponentialRampToValueAtTime(0.0001, when + dur + 0.04);

    osc.connect(filter);
    filter.connect(gain);
    gain.connect(this.masterGain);

    osc.start(when);
    osc.stop(when + dur + 0.06);
  }

  _playBassVoice(midi, when, dur, vel) {
    const osc = this.ctx.createOscillator();
    const filter = this.ctx.createBiquadFilter();
    const gain = this.ctx.createGain();

    osc.type = "triangle";
    osc.frequency.setValueAtTime(midiToFreq(midi), when);

    filter.type = "lowpass";
    filter.frequency.setValueAtTime(520, when);

    const peak = vel * 0.34;
    gain.gain.setValueAtTime(0.0001, when);
    gain.gain.linearRampToValueAtTime(peak, when + 0.01);
    gain.gain.exponentialRampToValueAtTime(Math.max(0.0001, peak * 0.7), when + dur * 0.85);
    gain.gain.exponentialRampToValueAtTime(0.0001, when + dur + 0.04);

    osc.connect(filter);
    filter.connect(gain);
    gain.connect(this.masterGain);

    osc.start(when);
    osc.stop(when + dur + 0.06);
  }

  _playDrumVoice(midi, when, vel) {
    if (midi === 36) {
      // Kick drum: pitch-swept sine.
      const osc = this.ctx.createOscillator();
      const gain = this.ctx.createGain();
      osc.type = "sine";
      osc.frequency.setValueAtTime(140, when);
      osc.frequency.exponentialRampToValueAtTime(42, when + 0.11);
      gain.gain.setValueAtTime(vel * 0.55, when);
      gain.gain.exponentialRampToValueAtTime(0.0001, when + 0.16);
      osc.connect(gain);
      gain.connect(this.masterGain);
      osc.start(when);
      osc.stop(when + 0.18);
      return;
    }

    if (midi === 38) {
      // Snare: bandpass noise + short tonal punch.
      const noise = this.ctx.createBufferSource();
      noise.buffer = this.noiseBuffer;
      const filter = this.ctx.createBiquadFilter();
      filter.type = "bandpass";
      filter.frequency.setValueAtTime(1800, when);
      const gain = this.ctx.createGain();
      gain.gain.setValueAtTime(vel * 0.32, when);
      gain.gain.exponentialRampToValueAtTime(0.0001, when + 0.14);
      noise.connect(filter);
      filter.connect(gain);
      gain.connect(this.masterGain);
      noise.start(when);
      noise.stop(when + 0.15);

      const body = this.ctx.createOscillator();
      const bodyGain = this.ctx.createGain();
      body.type = "triangle";
      body.frequency.setValueAtTime(190, when);
      bodyGain.gain.setValueAtTime(vel * 0.18, when);
      bodyGain.gain.exponentialRampToValueAtTime(0.0001, when + 0.08);
      body.connect(bodyGain);
      bodyGain.connect(this.masterGain);
      body.start(when);
      body.stop(when + 0.09);
      return;
    }

    // Hi-hat / Ride / Crash: highpass noise burst.
    const noise = this.ctx.createBufferSource();
    noise.buffer = this.noiseBuffer;
    const filter = this.ctx.createBiquadFilter();
    filter.type = "highpass";
    filter.frequency.setValueAtTime(midi === 49 ? 4500 : 7200, when);

    const decay = midi === 49 ? 0.45 : midi === 46 || midi === 51 ? 0.18 : 0.055;
    const gain = this.ctx.createGain();
    gain.gain.setValueAtTime(vel * (midi === 49 ? 0.22 : 0.14), when);
    gain.gain.exponentialRampToValueAtTime(0.0001, when + decay);

    noise.connect(filter);
    filter.connect(gain);
    gain.connect(this.masterGain);
    noise.start(when);
    noise.stop(when + decay + 0.02);
  }
}
