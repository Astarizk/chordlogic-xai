// ================================================================
// ChordLibrary.jsx — Every chord in CHORD_LIBRARY, playable
// ================================================================
// Shows the 60 chords of the chord library (server/chord_library.py),
// grouped by level (1 Beginner, 2 Beginner-plus, 3 Early-intermediate)
// and then by type. Tap a diagram to show it on the fretboard; press
// Play to hear it. Chords that only came in with a FretBot answer
// (fromAnswer) are not part of the library, so they are left out here.
// ================================================================

import ChordDiagram from './ChordDiagram';
import { LEVELS } from '../data/chordLevels';

const CATEGORY_LABELS = {
  major: 'Major',
  minor: 'Minor',
  '7th': 'Dominant 7th',
  min7: 'Minor 7th',
  maj7: 'Major 7th',
  slash: 'Slash chords (another bass note)',
};
const CATEGORY_ORDER = Object.keys(CATEGORY_LABELS);

export default function ChordLibrary({ library, currentKey, onSelect, leftHanded = false }) {
  const keys = Object.keys(library).filter((key) => !library[key].fromAnswer);
  const levels = [1, 2, 3].map((level) => {
    const atLevel = keys.filter((key) => library[key].level === level);
    const types = CATEGORY_ORDER
      .map((category) => ({ category, keys: atLevel.filter((key) => library[key].category === category) }))
      .filter((type) => type.keys.length > 0);
    return { level, count: atLevel.length, types };
  });

  return (
    <section aria-labelledby="chord-library-heading" className="rounded-2xl border border-border bg-card p-4 sm:p-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 id="chord-library-heading" className="font-chat text-base font-semibold text-foreground">
          Chord library
        </h3>
        <p className="text-xs text-muted-foreground">
          {keys.length} chords · tap a shape to view it, press Play to hear it
        </p>
      </div>

      <div className="mt-4 flex flex-col gap-6">
        {levels.map(({ level, count, types }) => (
          <div key={level} data-library-level={level}>
            <p className="font-chat text-sm font-semibold text-foreground">
              Level {level} · {LEVELS[level].label} <span className="font-normal text-muted-foreground">({count} chords)</span>
            </p>
            <p className="mb-3 text-xs text-muted-foreground">{LEVELS[level].hint}</p>
            <div className="flex flex-col gap-4">
              {types.map(({ category, keys: typeKeys }) => (
                <div key={category}>
                  <p className="mb-2 text-xs font-mono uppercase tracking-wider text-muted-foreground">
                    {CATEGORY_LABELS[category] ?? category}
                  </p>
                  <div className="flex flex-wrap gap-4">
                    {typeKeys.map((key) => (
                      <div
                        key={key}
                        className={`rounded-xl border p-2 transition-colors ${
                          currentKey === key ? 'border-accent bg-secondary' : 'border-transparent hover:border-border'
                        }`}
                      >
                        <ChordDiagram chordKey={key} chord={library[key]} onClick={() => onSelect(key)} leftHanded={leftHanded} />
                      </div>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}
