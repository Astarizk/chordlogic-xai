// ================================================================
// LevelBadge.jsx — A small "Level 1 · Beginner" pill
// ================================================================
// Props:
//   level   — 1, 2 or 3 (nothing is drawn for anything else)
//   compact — true shows only "L1", for the small chord diagrams
// The colors are the --level-* tokens in index.css (light and dark).
// ================================================================

import { LEVELS } from '../data/chordLevels';

export default function LevelBadge({ level, compact = false }) {
  const info = LEVELS[level];
  if (!info) return null;
  return (
    <span
      className="level-badge inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-semibold leading-4 whitespace-nowrap"
      data-level={level}
      title={`Level ${level}: ${info.label}. ${info.hint}`}
    >
      {compact ? `L${level}` : `Level ${level} · ${info.label}`}
    </span>
  );
}
