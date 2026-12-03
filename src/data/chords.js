// ================================================================
// chords.js — Guitar Chord Library
// ================================================================
// Each chord has a "fingers" array with 6 values:
//   Index: [0=lowE, 1=A, 2=D, 3=G, 4=B, 5=highE]
//   Value: -1 = muted (X), 0 = open string, 1-20 = fret number
// "fingerNumbers" uses the same string order: 1=index, 2=middle,
// 3=ring, 4=pinky; 0 means an open or muted string.
// "barres" gives { fret, fromString, toString, finger } with string
// indices 0=low E through 5=high E, including both endpoints.
// These are suggested fingerings, not the only possible fingerings.
//
// "difficulty" options: 'beginner', 'intermediate', 'advanced'
// "level" is the chord level (data/chordLevels.js, server/chord_levels.py):
//   1 = Beginner, 2 = Beginner-plus, 3 = Early-intermediate (barre)
// "category" options: 'major', 'minor', '7th', 'maj7', 'min7', 'slash'
// ================================================================

// All 60 chords come from the back end's chord library (server/chord_library.py), so the
// chord library here and FretBot's "Show me all the chords" answer always list the same
// chords. To change a chord, edit server/chord_library.py and run
// server/export_chord_library.py, which writes chordLibrary.json.
import CHORD_DATA from './chordLibrary.json';

export const CHORD_LIBRARY = CHORD_DATA;

// Tips shown after displaying a chord. Missing entries use the default tip.
export const CHORD_TIPS = {
  'C':     'Keep your thumb behind the neck and arch your fingers so they don\'t mute neighboring strings.',
  'G':     'Keep your fingers curved so the open strings in the middle ring clearly.',
  'D':     'Squeeze your 3 fingers close together. Make sure each string rings clearly.',
  'Am':    'Very similar shape to E major — just move it to the A string position.',
  'Em':    'Only 2 fingers needed! One of the easiest chords to start with.',
  'A':     'Try barring your middle finger across D, G, and B strings at fret 2.',
  'E':     'Big open sound — sounds powerful when strummed fully.',
  'F':     'The easy F! Lay your index finger across the two thinnest strings at fret 1. The full barre comes later.',
  'Bm':    'Another barre chord — index finger at fret 2. Build finger strength gradually.',
  'Dm':    'Sweet, melancholic sound. Great for emotional songs.',
  'G7':    'Classic sound used in folk and country. G7 wants to resolve back to C.',
  'C7':    'Bluesy flavor — commonly used before F in the key of C.',
  'D7':    'Bright dominant chord — frequently resolves to G.',
  'A7':    'Bluesy open sound — common in country and folk music.',
  'E7':    'Open dominant 7th — sounds great in blues progressions.',
  'B7':    'Common in the key of E. The 3rd fret pinky can be tricky at first!',
};

// Chord keys shown in the related diagrams. Use keys from CHORD_LIBRARY.
export const RELATED_CHORDS = {
  'C':  ['C7', 'Am', 'F', 'G'],
  'G':  ['G7', 'Em', 'D', 'C'],
  'D':  ['Dm', 'D7', 'G', 'A'],
  'Am': ['A', 'Em', 'Dm', 'C'],
  'Em': ['E', 'Am', 'G', 'D'],
  'A':  ['Am', 'A7', 'D', 'E'],
  'E':  ['Em', 'E7', 'A', 'B7'],
  'F':  ['Am', 'C', 'Dm', 'G'],
  'Bm': ['B7', 'Em', 'G', 'D'],
  'Dm': ['D7', 'Am', 'F', 'C'],
  'G7': ['G', 'C', 'D7', 'Em'],
  'C7': ['C', 'F', 'G7', 'Am'],
  'D7': ['D', 'G', 'A7', 'Em'],
  'A7': ['A', 'D', 'E7', 'Am'],
  'E7': ['E', 'A', 'B7', 'Am'],
  'B7': ['Bm', 'E7', 'A', 'Em'],
};
