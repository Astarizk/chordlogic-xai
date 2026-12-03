// ================================================================
// ChordDiagram.jsx — Mini Chord Box Diagram
// ================================================================
// Renders a small traditional chord chart box.
// 6 strings (left = low E, right = high e), 5 frets shown.
//
// Props:
//   chordKey — string key e.g. 'Am'
//   chord    — chord object from CHORD_LIBRARY
//   onClick  — optional click handler
// ================================================================

import LevelBadge from './LevelBadge';
import PlayChordButton from './PlayChordButton';
import { levelOf } from '../data/chordLevels';

const BOX_W = 16;  // px between strings
const BOX_H = 18;  // px between frets
const SHOW_FRETS = 5;
const DOT_R = 6;
const PAD_L = 14;
const PAD_T = 22; // room for X/O indicators above

const COLORS = {
  wood:     'var(--diagram-wood)',
  frame:    'var(--diagram-frame)',
  nut:      'var(--diagram-nut)',
  fretLine: 'var(--diagram-fret-line)',
  string:   'var(--diagram-string)',
  dot:      'var(--diagram-dot)',
  fingerText: 'var(--diagram-finger-text)',
  open:     'var(--diagram-open)',
  muted:    'var(--diagram-muted)',
  fretNum:  'var(--diagram-fret-number)',
};

export default function ChordDiagram({ chordKey, chord, onClick, leftHanded = false }) {
  if (!chord) return null;

  const { fingers, fingerNumbers = [], barres = [] } = chord;

  // Find lowest non-open fret to determine diagram start
  const activeFrets = fingers.filter(f => f > 0);
  const minFret = activeFrets.length > 0 ? Math.min(...activeFrets) : 1;
  const startFret = minFret <= 2 ? 1 : minFret - 1;
  const showNut = startFret === 1;

  const totalW = PAD_L + BOX_W * 5 + PAD_L;
  const totalH = PAD_T + BOX_H * SHOW_FRETS + 18;

  // String x positions: low E on the left for right-handed players, on the right for left-handed.
  const sx = Array.from({ length: 6 }, (_, i) => PAD_L + (leftHanded ? 5 - i : i) * BOX_W);

  return (
    <div
      className="flex flex-col items-center cursor-pointer select-none"
      onClick={onClick}
      title={`${chordKey} — ${chord.name}`}
    >
      <p className="text-xs font-mono text-accent font-bold mb-1">{chordKey}</p>
      <span className="mb-1"><LevelBadge level={levelOf(chordKey, chord)} compact /></span>

      <svg width={totalW} height={totalH} role="img" aria-label={`${chord.name} suggested fingering`}>

        {/* Fretboard background */}
        <rect
          x={PAD_L - 2} y={PAD_T - 2}
          width={BOX_W * 5 + 4}
          height={BOX_H * SHOW_FRETS + 4}
          rx={2}
          fill={COLORS.wood}
          stroke={COLORS.frame}
          strokeWidth={1.5}
        />

        {/* Nut (only when starting at fret 1) */}
        {showNut && (
          <rect
            x={PAD_L - 2} y={PAD_T}
            width={BOX_W * 5 + 4} height={3}
            rx={1} fill={COLORS.nut}
          />
        )}

        {/* Starting fret number (when diagram doesn't start at fret 1) */}
        {!showNut && (
          <text
            x={leftHanded ? PAD_L + BOX_W * 5 + 4 : PAD_L - 4} y={PAD_T + BOX_H * 0.7}
            textAnchor={leftHanded ? 'start' : 'end'}
            fill={COLORS.fretNum}
            fontSize={8}
            fontFamily="'JetBrains Mono', monospace"
          >
            {startFret}
          </text>
        )}

        {/* Fret lines */}
        {Array.from({ length: SHOW_FRETS + 1 }, (_, f) => (
          <line
            key={f}
            x1={PAD_L} x2={PAD_L + BOX_W * 5}
            y1={PAD_T + f * BOX_H} y2={PAD_T + f * BOX_H}
            stroke={COLORS.fretLine} strokeWidth={1}
          />
        ))}

        {/* String lines */}
        {sx.map((x, i) => (
          <line
            key={i}
            x1={x} x2={x}
            y1={PAD_T + (showNut ? 3 : 0)} y2={PAD_T + BOX_H * SHOW_FRETS}
            stroke={COLORS.string} strokeWidth={1}
          />
        ))}

        {/* X / O indicators above nut */}
        {fingers.map((f, i) => {
          const x = sx[i];
          const y = PAD_T - 8;
          if (f === -1) {
            return (
              <g key={i}>
                <line x1={x - 4} y1={y - 4} x2={x + 4} y2={y + 4} stroke={COLORS.muted} strokeWidth={1.4} strokeLinecap="round" />
                <line x1={x + 4} y1={y - 4} x2={x - 4} y2={y + 4} stroke={COLORS.muted} strokeWidth={1.4} strokeLinecap="round" />
              </g>
            );
          }
          if (f === 0) {
            return <circle key={i} cx={x} cy={y} r={4} fill="none" stroke={COLORS.open} strokeWidth={1.4} />;
          }
          return null;
        })}

        {/* A barre is one finger pressing a range of strings. */}
        {barres.map((barre) => {
          const relFret = barre.fret - startFret + 1;
          if (relFret < 1 || relFret > SHOW_FRETS) return null;
          const y = PAD_T + (relFret - 0.5) * BOX_H;
          return (
            <g key={`${barre.fret}-${barre.fromString}`} data-barre-finger={barre.finger}>
              <title>{`Finger ${barre.finger}: barre at fret ${barre.fret} across ${barre.toString - barre.fromString + 1} strings`}</title>
              <line x1={sx[barre.fromString]} x2={sx[barre.toString]} y1={y} y2={y} stroke={COLORS.dot} strokeWidth={DOT_R * 2} strokeLinecap="round" />
              <text x={(sx[barre.fromString] + sx[barre.toString]) / 2} y={y} textAnchor="middle" dominantBaseline="central" fontSize={8} fontWeight="700" fill={COLORS.fingerText}>
                {barre.finger}
              </text>
            </g>
          );
        })}

        {/* Fretted notes already represented by a barre need no separate dot. */}
        {fingers.map((f, i) => {
          if (f <= 0) return null;
          if (barres.some((barre) => barre.fret === f && i >= barre.fromString && i <= barre.toString)) return null;
          const relFret = f - startFret + 1;
          if (relFret < 1 || relFret > SHOW_FRETS) return null;
          return (
            <g key={i} data-finger={fingerNumbers[i]}>
              <circle cx={sx[i]} cy={PAD_T + (relFret - 0.5) * BOX_H} r={DOT_R} fill={COLORS.dot} />
              {fingerNumbers[i] > 0 && (
                <text x={sx[i]} y={PAD_T + (relFret - 0.5) * BOX_H} textAnchor="middle" dominantBaseline="central" fontSize={8} fontWeight="700" fill={COLORS.fingerText}>
                  {fingerNumbers[i]}
                </text>
              )}
            </g>
          );
        })}
      </svg>

      <PlayChordButton chordKey={chordKey} chord={chord} compact />
    </div>
  );
}
