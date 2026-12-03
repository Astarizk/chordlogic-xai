// ================================================================
// chatLogic.js — FretBot Chat Response Logic
// ================================================================
//
// CURRENT STATUS:
//   FretBot's replies come from the ChordLogic-XAI back end (server/):
//   the fine-tuned model, the Music21 guardrail and session memory.
//   Start it with the steps in server/README.md.
//
// generateResponse() returns what App.jsx reads (source = what produced
// the reply: the back end's model, status and intent):
//   {
//     text: string,           // bot response text
//     displayChord: string,   // chord key e.g. 'C', 'Am' (or null)
//     relatedChords: string[], // array of related chord keys
//     level: object|null,     // the answer's chord level (server chord_level)
//     source: { model, status, intent }
//   }
// Chords the back end names that are not in CHORD_LIBRARY yet are
// added from its chord_shapes, so the fretboard can draw them.
//
// ================================================================

import { RELATED_CHORDS } from '../data/chords.js';
import { generate, MAX_PROMPT_CHARS } from './api.js';

const CATEGORY = { '': 'major', m: 'minor', '7': '7th', m7: 'min7', maj7: 'maj7' };

// Used by both chat replies and local diagram clicks. Keep this synchronous.
export function getRelatedChords(chord, chordLibrary) {
  return (RELATED_CHORDS[chord] || []).filter(k => chordLibrary[k]);
}

// Sharps and flats with the same sound: "Bb" and "A#" are one chord.
const SAME_NOTE = { Db: 'C#', Eb: 'D#', Gb: 'F#', Ab: 'G#', Bb: 'A#', 'C#': 'Db', 'D#': 'Eb', 'F#': 'Gb', 'G#': 'Ab', 'A#': 'Bb' };

// The library chord with the same sound under another name ("Bb" -> "A#"), or null.
function sameChordInLibrary(key, chordLibrary) {
  const other = key.replace(/[A-G][#b]?/g, (note) => SAME_NOTE[note] || note);
  return other !== key && chordLibrary[other] ? chordLibrary[other] : null;
}

// Adds the back end's shapes for chords the library does not have yet
// (the library's own entries, with finger numbers, are kept). Every
// chord also takes the back end's level (1, 2 or 3), so the badge
// always matches server/chord_levels.py. A chord added here is marked
// "fromAnswer", so the chord library panel still shows only its 60 chords.
function addShapes(chordShapes, chordLibrary) {
  for (const [key, shape] of Object.entries(chordShapes || {})) {
    if (chordLibrary[key]) {
      if (shape.level) chordLibrary[key].level = shape.level;
      continue;
    }
    // "Bb" in an answer uses the library's "A#", with its finger numbers, when the frets are the same.
    const same = sameChordInLibrary(key, chordLibrary);
    if (same && same.fingers.join() === shape.frets.join()) {
      chordLibrary[key] = { ...same, name: shape.name, fromAnswer: true };
      continue;
    }
    const quality = (key.split('/')[0].match(/(maj7|m7|m|7)$/) || ['', ''])[1];
    chordLibrary[key] = {
      name: shape.name,
      fingers: shape.frets,
      fingerNumbers: [],
      barres: shape.barres || [],
      difficulty: shape.type === 'open' ? 'beginner' : 'intermediate',
      category: CATEGORY[quality] || 'major',
      level: shape.level || null,
      fromAnswer: true,
    };
  }
}

// ================================================================
// Main response function — asks the back end
// ================================================================
// onDraft (optional): shows the model's unchecked draft while it writes.
export async function generateResponse(message, chordLibrary, onDraft) {
  if (message.length > MAX_PROMPT_CHARS) {
    return {
      text: `Please keep your question under ${MAX_PROMPT_CHARS} characters.`,
      displayChord: null,
      relatedChords: [],
    };
  }

  const data = await generate(message, onDraft);
  addShapes(data.chord_shapes, chordLibrary);

  return {
    text: data.text,
    displayChord: data.displayChord,
    relatedChords: (data.relatedChords || []).filter(k => chordLibrary[k]),
    suggestions: data.suggestions || [],
    level: data.chord_level || null,
    source: {
      model: data.model,
      status: data.status,
      intent: data.intent,
      // a chord list: the list comes from the chord library, the note on top from the model
      chordList: data.validation_report?.chord_group === 'list',
      modelOffline: Boolean(data.validation_report?.model_error),
    },
  };
}
