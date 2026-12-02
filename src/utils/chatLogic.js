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

// Adds the back end's shapes for chords the library does not have yet
// (the library's own entries, with finger numbers, are kept). Every
// chord also takes the back end's level (1, 2 or 3), so the badge
// always matches server/chord_levels.py.
function addShapes(chordShapes, chordLibrary) {
  for (const [key, shape] of Object.entries(chordShapes || {})) {
    if (chordLibrary[key]) {
      if (shape.level) chordLibrary[key].level = shape.level;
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
    source: { model: data.model, status: data.status, intent: data.intent },
  };
}
