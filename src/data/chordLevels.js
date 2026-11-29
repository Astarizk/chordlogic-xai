// ================================================================
// chordLevels.js — How hard a chord is for a beginner
// ================================================================
// The same three levels as the back end (server/chord_levels.py).
// They follow the order the graded guitar exams teach chords in
// (RSL Debut and Grade 1, Rock School Grades 2-3, LCM Grade 1):
//
//   Level 1  Beginner            A C D E G Am Dm Em (the first open chords)
//   Level 2  Beginner-plus       other open chords (G7, Am7, Cmaj7, C/G...) and the easy F
//   Level 3  Early-intermediate  barre chords (Bm, F#m, Bb...)
//
// The back end sends each chord's level with its shape. levelOf()
// is only for chords the back end has not sent yet (diagram clicks).
// ================================================================

export const LEVELS = {
  1: { label: 'Beginner', hint: 'One of the first open chords beginners learn.' },
  2: { label: 'Beginner-plus', hint: 'An open chord with an extra note, a good next step.' },
  3: { label: 'Early-intermediate', hint: 'A barre chord: one finger presses several strings.' },
};

const LEVEL_1 = new Set(['A', 'C', 'D', 'E', 'G', 'Am', 'Dm', 'Em']);

// The level of a chord: the library's own level, or the first-chords
// list, or null when we do not know it yet.
export function levelOf(key, chord) {
  if (chord?.level) return chord.level;
  if (LEVEL_1.has(key)) return 1;
  return null;
}
