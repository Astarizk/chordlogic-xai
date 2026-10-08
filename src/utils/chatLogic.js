// ================================================================
// chatLogic.js — FretBot Chat Response Logic
// ================================================================
//
// CURRENT STATUS:
//   This frontend is self-contained: it does not use a backend, database,
//   login system, or file storage. FretBot replies come from the rules below.
//
// HOW TO CONNECT A BACKEND LATER:
//   Replace the body of generateResponse() with an API call.
//   Your endpoint should receive { message } and return:
//   {
//     text: string,           // bot response text
//     displayChord: string,   // chord key e.g. 'C', 'Am' (or null)
//     relatedChords: string[] // array of related chord keys
//   }
//
// Example fetch call to replace the function body:
//   const res = await fetch('/api/chat', {
//     method: 'POST',
//     headers: { 'Content-Type': 'application/json' },
//     body: JSON.stringify({ message }),
//   });
//   return await res.json();
//
// ================================================================

import { CHORD_TIPS, RELATED_CHORDS } from '../data/chords.js';

// Tries to find a chord name in the user's message
function detectChord(message, chordLibrary) {
  const keys = Object.keys(chordLibrary).sort((a, b) => b.length - a.length);
  for (const key of keys) {
    const escaped = key.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    const regex = new RegExp(`(?:^|[\\s"'(])${escaped}(?=$|[\\s"'?,!.;)])`, 'i');
    if (regex.test(message)) return key;
  }
  return null;
}

// Used by both chat replies and local diagram clicks. Keep this synchronous.
export function getRelatedChords(chord, chordLibrary) {
  return (RELATED_CHORDS[chord] || []).filter(k => chordLibrary[k]);
}

// ================================================================
// Main response function — replace this body with an API call
// when your backend is ready.
// ================================================================
export function generateResponse(message, chordLibrary) {
  const lower = message.toLowerCase();
  const detected = detectChord(message, chordLibrary);

  // Specific chord detected in message
  if (detected) {
    const chordData = chordLibrary[detected];
    const tip = CHORD_TIPS[detected] || 'Practice slowly and build up speed gradually!';
    return {
      text: `Here\'s the ${chordData.name} chord! ${tip}\n\nDifficulty: ${chordData.difficulty}`,
      displayChord: detected,
      relatedChords: getRelatedChords(detected, chordLibrary),
    };
  }

  // Beginner / easy / start
  if (lower.includes('beginner') || lower.includes('easy') || lower.includes('start') || lower.includes('first chord')) {
    return {
      text: 'Great place to start! The top 5 beginner chords are Em, Am, C, G, and D. These let you play hundreds of songs. Start with Em — it only needs 2 fingers!',
      displayChord: 'Em',
      relatedChords: ['Am', 'C', 'G', 'D'],
    };
  }

  // Major chords
  if (lower.includes('major') && !lower.includes('7') && !lower.includes('maj7')) {
    return {
      text: 'Major chords sound bright and happy! The essential open major chords are C, G, D, A, and E. Which one would you like to see?',
      displayChord: 'C',
      relatedChords: ['G', 'D', 'A', 'E'],
    };
  }

  // Minor chords
  if (lower.includes('minor') && !lower.includes('7')) {
    return {
      text: 'Minor chords have a darker, more emotional sound. The main open minor chords are Em, Am, and Dm. Em is the easiest — try it first!',
      displayChord: 'Em',
      relatedChords: ['Am', 'Dm', 'Bm'],
    };
  }

  // 7th chords
  if (lower.includes('7th') || (lower.includes('seventh')) || lower.match(/\b7\b/)) {
    return {
      text: '7th chords add a bluesy or jazzy flavor. Common ones for beginners: G7, D7, A7, and E7. They often lead back to the root chord.',
      displayChord: 'G7',
      relatedChords: ['D7', 'A7', 'E7', 'B7'],
    };
  }

  // Progressions
  if (lower.includes('progression') || lower.includes('song') || lower.includes('go together') || lower.includes('what chord')) {
    return {
      text: 'The most popular beginner progression is C → G → Am → F (the "I–V–vi–IV" or "Axis" progression). It\'s in hundreds of pop songs! Starting with C:',
      displayChord: 'C',
      relatedChords: ['G', 'Am', 'F'],
    };
  }

  // Barre chords
  if (lower.includes('barre') || lower.includes('bar chord')) {
    return {
      text: 'Barre chords use your index finger to press all strings at one fret. F major (fret 1) is the most common first barre chord. It takes weeks of daily practice — don\'t give up!',
      displayChord: 'F',
      relatedChords: ['Bm', 'F'],
    };
  }

  // Greetings
  if (lower.includes('hello') || lower.includes('hi') || lower.includes('hey') || lower.includes('hola')) {
    return {
      text: 'Hey there! I\'m FretBot, your acoustic guitar guide.\n\nAsk me to show you any chord, like "Show me a G chord" or "What are beginner chords?" — and I\'ll light up the fretboard for you!',
      displayChord: null,
      relatedChords: [],
    };
  }

  // Default help message
  return {
    text: 'I can show you any chord on the fretboard! Try asking:\n• "Show me a C chord"\n• "How do I play Am?"\n• "What are beginner chords?"\n• "Show me a chord progression"\n• "What are 7th chords?"',
    displayChord: null,
    relatedChords: [],
  };
}
