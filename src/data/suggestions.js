// ================================================================
// suggestions.js — Chat Suggestions & Quick Picks
// ================================================================
// Edit these arrays to change what suggestions appear in the chat.
// ================================================================

// Keep these strings unchanged to preserve the current chat content.
export const FRETBOT_MESSAGES = {
  welcome: "Hi! I'm FretBot 🎸\n\nAsk me to show you any guitar chord — try \"Show me a C chord\" or tap a chord chip below. I'll light up the fretboard for you!",
  error: "Sorry, I couldn't get a reply. Please try sending your question again.",
};

// Quick chord buttons shown as chips in the chat panel
export const CHORD_QUICK_PICKS = [
  'C', 'G', 'D', 'Em', 'Am', 'A', 'E', 'F', 'Bm', 'Dm', 'G7', 'A7',
];

// Dropdown suggestions (common things beginners ask)
export const QUICK_SUGGESTIONS = [
  'Show me a C chord',
  'How to play Bm',
  'How do I play G major?',
  'Show me a D chord',
  'What are the easiest beginner chords?',
  'Show me an Em chord',
  'How do I play Am?',
  'Show me all minor chords',
  'Show me a G7 chord',
  'What are 7th chords?',
  'Show me a chord progression',
  'How do I play barre chords?',
  'What chords go well together?',
  'Show me a Bm chord',
  // Progressions: the model writes these and the checks run on every answer
  'Give me a beginner progression in G major',
  'I want to play guitar that starts with Em',
  'Give me chords for a sad song',
  'Give me chords for a happy song',
  'What chords go with D?',
  'Make a progression with C and F',
  'Explain G D Em C in G major',
  // Genre: the next-chord answer is the one that gives the genre to the model
  'What comes after G C D in a country song?',
  'What comes after Am F C in a pop song?',
  'What comes after E A in a rock song?',
];

// Questions the fine-tuned model answers (version 2), grouped in the dropdown
export const MODEL_QUESTION_GROUPS = [
  {
    heading: 'Make a progression',
    questions: [
      'Give me a happy progression in G major',
      'Make a sad progression for a beginner',
      'Give me a country progression in D',
    ],
  },
  {
    heading: 'What comes next',
    questions: [
      'What comes after G D Em?',
      "I'm playing Am F C. What should I play next?",
    ],
  },
  {
    heading: 'Explain why',
    questions: [
      'Explain G D Em C in G major',
      'Why does Em sound sad in G major?',
      'Why does D lead back to G?',
      'What is the job of the V chord here?',
    ],
  },
  {
    heading: 'Teacher advice',
    questions: [
      'Bm is too hard. What can I play instead?',
      'How do I switch from G to C faster?',
      'Which chords in G major should I learn first?',
      'Make it sadder',
      'Make it easier',
    ],
  },
];

// Chord names used for the Randomize button
export const RANDOMIZE_POOL = [
  'C', 'G', 'D', 'Em', 'Am', 'A', 'E', 'F', 'Bm', 'Dm',
  'G7', 'C7', 'D7', 'A7', 'E7', 'B7',
];
