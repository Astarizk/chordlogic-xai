// ================================================================
// chordAudio.js — Plays chords and single fretboard notes
// ================================================================
// Uses the chord's "fingers" array (low E → high e, -1 = muted) and
// standard tuning to work out each string's note, then plays recorded
// steel-string acoustic guitar samples (one per semitone, so no pitch
// shifting). If the samples can't load, it falls back to a
// Karplus-Strong plucked-string synth.
//
// Samples: Fluid R3 GM soundfont by Frank Wen, via
// https://github.com/gleitz/midi-js-soundfonts, licensed CC BY 3.0
// (https://creativecommons.org/licenses/by/3.0/). Played unmodified.
//
// Guitar behaviour:
//   • Each string holds one note: a new note on a string damps the
//     note already ringing on it, other strings keep ringing.
//   • Strums are humanised (uneven string timing and loudness).
//   • Down strums sweep low → high, up strums high → low and lighter,
//     mostly catching the treble strings.
//
//   playChord(key, chord, 'strum')    — down-strum
//   playChord(key, chord, 'up')       — up-strum
//   playChord(key, chord, 'chuck')    — short muted slap for rhythm
//   playChord(key, chord, 'arpeggio') — notes one at a time, low to high
//   playNote(stringIndex, fret)       — one note from the fretboard
//   usePlayback()                     — { key, mode } of what is playing
//   subscribePlucks(listener)         — per-string events, timed to the audio
// ================================================================

import { useSyncExternalStore } from 'react';

// Standard tuning E2 A2 D3 G3 B3 E4 as MIDI numbers.
export const OPEN_STRING_MIDI = [40, 45, 50, 55, 59, 64];
const NOTE_NAMES = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B'];
const SAMPLE_NAMES = ['C', 'Db', 'D', 'Eb', 'E', 'F', 'Gb', 'G', 'Ab', 'A', 'Bb', 'B'];
const SAMPLE_BASE_URL = '/samples/acoustic_guitar_steel/';
const SYNTH_SECONDS = 3;
const RING_SECONDS = 4.5;
const DAMP_SECONDS = 0.07;

const MODES = {
  strum: { spacing: 0.022, jitter: 0.006, level: 0.42, order: 'down' },
  up: { spacing: 0.018, jitter: 0.005, level: 0.3, order: 'up' },
  // The strumming hand slaps the strings: a short muted "chk".
  chuck: { spacing: 0.007, jitter: 0.002, level: 0.36, order: 'down', muted: true },
  // An arpeggio plays each note of the chord one at a time, low to high.
  arpeggio: { spacing: 0.22, jitter: 0.01, level: 0.5, order: 'down' },
};

const CHUCK_SECONDS = 0.06;

// Pluck events let the fretboard show each string vibrating in time with the audio.
const pluckListeners = new Set();
let pluckTimers = [];
let pluckId = 0;

function emitPluck(event, delayMs) {
  const timer = setTimeout(() => {
    pluckTimers = pluckTimers.filter((t) => t !== timer);
    pluckListeners.forEach((listener) => listener(event));
  }, Math.max(0, delayMs));
  pluckTimers.push(timer);
}

export function subscribePlucks(listener) {
  pluckListeners.add(listener);
  return () => pluckListeners.delete(listener);
}

let ctx = null;
let dryBus = null;
const sampleCache = new Map();
const synthCache = new Map();
// One ringing voice per string, like a real guitar.
const stringVoices = new Array(6).fill(null);
let clearTimer = null;
let playToken = 0;

let state = { key: null, mode: null };
const listeners = new Set();
const setState = (next) => {
  state = next;
  listeners.forEach((listener) => listener());
};

// A short synthetic room so the dry samples sit in a space.
function roomImpulse(audio, seconds = 1.4, decay = 3) {
  const length = Math.floor(audio.sampleRate * seconds);
  const impulse = audio.createBuffer(2, length, audio.sampleRate);
  for (let channel = 0; channel < 2; channel++) {
    const data = impulse.getChannelData(channel);
    for (let i = 0; i < length; i++) {
      data[i] = (Math.random() * 2 - 1) * (1 - i / length) ** decay;
    }
  }
  return impulse;
}

function getContext() {
  if (!ctx) {
    const AudioContextClass = window.AudioContext || window.webkitAudioContext;
    ctx = new AudioContextClass();

    const compressor = ctx.createDynamicsCompressor();
    compressor.threshold.value = -14;
    compressor.ratio.value = 3;
    const master = ctx.createGain();
    master.gain.value = 0.9;
    master.connect(compressor);
    compressor.connect(ctx.destination);

    // Gentle body warmth and a softened top end.
    const body = ctx.createBiquadFilter();
    body.type = 'peaking';
    body.frequency.value = 220;
    body.Q.value = 0.8;
    body.gain.value = 2.5;
    const air = ctx.createBiquadFilter();
    air.type = 'highshelf';
    air.frequency.value = 6000;
    air.gain.value = -3;

    dryBus = ctx.createGain();
    dryBus.connect(body);
    body.connect(air);
    air.connect(master);

    const reverb = ctx.createConvolver();
    reverb.buffer = roomImpulse(ctx);
    const wet = ctx.createGain();
    wet.gain.value = 0.16;
    air.connect(reverb);
    reverb.connect(wet);
    wet.connect(master);
  }
  // Browsers start audio suspended until a user gesture.
  if (ctx.state === 'suspended') ctx.resume();
  return ctx;
}

export const noteName = (midi) => `${NOTE_NAMES[midi % 12]}${Math.floor(midi / 12) - 1}`;

export function chordNotes(chord) {
  if (!chord?.fingers) return [];
  return chord.fingers
    .map((fret, stringIndex) => {
      if (fret == null || fret < 0) return null;
      const midi = OPEN_STRING_MIDI[stringIndex] + fret;
      return { stringIndex, fret, midi, name: noteName(midi) };
    })
    .filter(Boolean);
}

function loadSample(audio, midi) {
  if (!sampleCache.has(midi)) {
    const file = `${SAMPLE_NAMES[midi % 12]}${Math.floor(midi / 12) - 1}.mp3`;
    const request = fetch(SAMPLE_BASE_URL + file)
      .then((response) => {
        if (!response.ok) throw new Error(`Sample ${file} returned ${response.status}`);
        return response.arrayBuffer();
      })
      .then((data) => new Promise((resolve, reject) => audio.decodeAudioData(data, resolve, reject)))
      .catch(() => {
        // Allow a retry later and use the synth for now.
        sampleCache.delete(midi);
        return null;
      });
    sampleCache.set(midi, request);
  }
  return sampleCache.get(midi);
}

function synthBuffer(audio, midi) {
  if (synthCache.has(midi)) return synthCache.get(midi);

  const sampleRate = audio.sampleRate;
  const length = Math.floor(sampleRate * SYNTH_SECONDS);
  const frequency = 440 * 2 ** ((midi - 69) / 12);
  // The two-point average below adds half a sample of delay.
  const period = sampleRate / frequency - 0.5;
  const loss = 0.9968 - (midi - 40) * 0.00007;
  const data = new Float32Array(length);

  const seed = Math.ceil(period) + 2;
  let smoothed = 0;
  for (let i = 0; i < seed; i++) {
    smoothed += 0.55 * (Math.random() * 2 - 1 - smoothed);
    data[i] = smoothed;
  }

  for (let n = seed; n < length; n++) {
    const pos = n - period;
    const i0 = Math.floor(pos);
    const frac = pos - i0;
    const a = data[i0] * (1 - frac) + data[i0 + 1] * frac;
    const b = data[i0 - 1] * (1 - frac) + data[i0] * frac;
    data[n] = loss * 0.5 * (a + b);
  }

  const fade = Math.floor(sampleRate * 0.25);
  for (let i = 0; i < fade; i++) data[length - 1 - i] *= i / fade;

  const buffer = audio.createBuffer(1, length, sampleRate);
  buffer.copyToChannel(data, 0);
  synthCache.set(midi, buffer);
  return buffer;
}

async function buffersFor(audio, notes) {
  const samples = await Promise.all(notes.map((note) => loadSample(audio, note.midi)));
  return samples.map((sample, i) => sample ?? synthBuffer(audio, notes[i].midi));
}

const vary = (amount) => (Math.random() * 2 - 1) * amount;

function dampString(stringIndex, when) {
  const voice = stringVoices[stringIndex];
  if (!voice) return;
  const { source, gain } = voice;
  gain.gain.cancelScheduledValues(when);
  gain.gain.setTargetAtTime(0, when, DAMP_SECONDS / 3);
  try {
    source.stop(when + DAMP_SECONDS * 2);
  } catch {
    // Already stopped.
  }
  stringVoices[stringIndex] = null;
}

function chuckNoise(audio, when) {
  const length = Math.floor(audio.sampleRate * 0.08);
  const buffer = audio.createBuffer(1, length, audio.sampleRate);
  const data = buffer.getChannelData(0);
  for (let i = 0; i < length; i++) data[i] = (Math.random() * 2 - 1) * (1 - i / length) ** 3;

  const source = audio.createBufferSource();
  source.buffer = buffer;
  const band = audio.createBiquadFilter();
  band.type = 'bandpass';
  band.frequency.value = 1400;
  band.Q.value = 0.9;
  const gain = audio.createGain();
  gain.gain.value = 0.55;
  source.connect(band);
  band.connect(gain);
  gain.connect(dryBus);
  source.start(when);
}

function startVoice(audio, buffer, note, when, level, muted = false) {
  dampString(note.stringIndex, when);

  const source = audio.createBufferSource();
  source.buffer = buffer;

  // Softer strokes sound darker, like a lighter pick attack; muted strings are darker still.
  const tone = audio.createBiquadFilter();
  tone.type = 'lowpass';
  tone.frequency.value = muted ? 1100 : 2500 + level * 9000;

  const gain = audio.createGain();
  gain.gain.setValueAtTime(level, when);
  if (muted) gain.gain.setTargetAtTime(0, when + CHUCK_SECONDS, 0.02);
  else gain.gain.setTargetAtTime(0, when + RING_SECONDS - 0.6, 0.25);

  const duration = muted ? 0.35 : Math.min(2.4, 1.1 + level * 2.6);
  emitPluck(
    { id: ++pluckId, stringIndex: note.stringIndex, fret: note.fret ?? 0, muted, duration },
    (when - audio.currentTime) * 1000
  );

  source.connect(tone);
  tone.connect(gain);
  if (audio.createStereoPanner) {
    const pan = audio.createStereoPanner();
    pan.pan.value = (note.stringIndex - 2.5) * 0.1;
    gain.connect(pan);
    pan.connect(dryBus);
  } else {
    gain.connect(dryBus);
  }

  source.start(when);
  source.stop(when + (muted ? 0.3 : RING_SECONDS + 0.2));
  const voice = { source, gain };
  stringVoices[note.stringIndex] = voice;
  source.onended = () => {
    if (stringVoices[note.stringIndex] === voice) stringVoices[note.stringIndex] = null;
  };
}

export function stopChord() {
  playToken += 1;
  if (ctx) {
    const now = ctx.currentTime;
    stringVoices.forEach((_, stringIndex) => dampString(stringIndex, now));
  }
  clearTimeout(clearTimer);
  pluckTimers.forEach(clearTimeout);
  pluckTimers = [];
  pluckListeners.forEach((listener) => listener({ type: 'stop' }));
  setState({ key: null, mode: null });
}

function strokeOrder(notes, order) {
  if (order !== 'up') return notes;
  // An up stroke mostly catches the treble strings.
  const reversed = [...notes].reverse();
  return reversed.length > 4 ? reversed.slice(0, 4) : reversed;
}

export async function playChord(key, chord, mode = 'strum') {
  const notes = chordNotes(chord);
  if (notes.length === 0) return;

  const settings = MODES[mode] ?? MODES.strum;
  playToken += 1;
  clearTimeout(clearTimer);
  const token = playToken;
  const audio = getContext();
  setState({ key, mode });

  const stroke = strokeOrder(notes, settings.order);
  const buffers = await buffersFor(audio, stroke);
  // Another play or stop happened while samples were loading.
  if (token !== playToken) return;

  const start = audio.currentTime + 0.02;
  let when = start;
  if (settings.muted) {
    // The palm stops every string, including ones the chord doesn't use.
    stringVoices.forEach((_, stringIndex) => dampString(stringIndex, start));
    chuckNoise(audio, start);
  }
  stroke.forEach((note, i) => {
    // The first strings struck carry the most force.
    const accent = settings.order === 'up' ? 1 - i * 0.06 : 1 - i * 0.035;
    const level = Math.max(0.08, settings.level * accent * (1 + vary(0.12)));
    startVoice(audio, buffers[i], note, when, level, settings.muted);
    when += Math.max(0.004, settings.spacing + vary(settings.jitter));
  });

  const totalMs = (when - start + (settings.muted ? 0.4 : 2.2)) * 1000;
  clearTimer = setTimeout(() => {
    if (token === playToken) setState({ key: null, mode: null });
  }, totalMs);
}

export async function playNote(stringIndex, fret) {
  const audio = getContext();
  const midi = OPEN_STRING_MIDI[stringIndex] + fret;
  const note = { stringIndex, fret, midi };
  const [buffer] = await buffersFor(audio, [note]);
  startVoice(audio, buffer, note, audio.currentTime + 0.01, 0.5 * (1 + vary(0.06)));
}

const subscribe = (listener) => {
  listeners.add(listener);
  return () => listeners.delete(listener);
};
const getSnapshot = () => state;

export function usePlayback() {
  return useSyncExternalStore(subscribe, getSnapshot, getSnapshot);
}
