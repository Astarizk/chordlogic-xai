// ================================================================
// Fretboard.jsx — Guitar Fretboard Visualizer
// ================================================================
// Displays a 20-fret, 6-string fretboard as an SVG.
// Highlighted dots update automatically based on the active chord.
//
// Props:
//   chord — object from CHORD_LIBRARY (or null for empty board)
//           { name, fingers: [lowE, A, D, G, B, highE], ... }
// ================================================================

import { useEffect, useState } from 'react';
import { OPEN_STRING_MIDI, noteName, playNote, subscribePlucks } from '../utils/chordAudio';

const FRET_COUNT = 20;
const FRET_WIDTH = 44;       // px per fret
const STRING_SPACING = 30;   // px between strings
const PADDING_Y = 18;        // top/bottom padding inside board
const NUT_WIDTH = 10;        // thickness of the nut
const LABEL_WIDTH = 70;      // space for labels left of nut

// Display order top-to-bottom: high e → low E
// fingerIdx = index in chord.fingers[]
const STRINGS = [
  { label: 'E', sub: '1', fingerIdx: 5, thickness: 1.0 },
  { label: 'B', sub: '2', fingerIdx: 4, thickness: 1.4 },
  { label: 'G', sub: '3', fingerIdx: 3, thickness: 1.8 },
  { label: 'D', sub: '4', fingerIdx: 2, thickness: 2.2 },
  { label: 'A', sub: '5', fingerIdx: 1, thickness: 2.7 },
  { label: 'E', sub: '6', fingerIdx: 0, thickness: 3.2 },
];

// Fret position markers: fret# → 'single' or 'double'
const POSITION_MARKERS = {
   3: 'single',
   5: 'single',
   7: 'single',
   9: 'single',
  12: 'double',
  15: 'single',
  17: 'single',
  19: 'single',
};

// Theme-aware colors — edit the tokens in src/index.css to restyle.
const COLORS = {
  wood:         'var(--fretboard-wood)',
  woodGrain:    'var(--fretboard-grain)',
  nut:          'var(--fretboard-nut)',
  nutStroke:    'var(--fretboard-nut-stroke)',
  fretLine:     'var(--fretboard-fret-line)',
  stringLine:   'var(--fretboard-string)',
  markerDot:    'var(--fretboard-marker)',
  noteFill:     'var(--fretboard-note)',
  noteStroke:   'var(--fretboard-note-stroke)',
  fingerText:   'var(--fretboard-finger-text)',
  openCircle:   'var(--fretboard-open)',
  mutedColor:   'var(--fretboard-muted)',
  labelText:    'var(--fretboard-label)',
  fretNumText:  'var(--fretboard-fret-number)',
};

export default function Fretboard({ chord, leftHanded = false }) {
  const boardWidth  = FRET_WIDTH * FRET_COUNT;
  const boardHeight = PADDING_Y * 2 + STRING_SPACING * 5;
  const svgWidth    = NUT_WIDTH + boardWidth;
  const svgHeight   = boardHeight + 42; // Leave space below the numbers for overlay scrollbars.

  // Left-handed players see the neck mirrored: nut on the right, higher frets to the left.
  const mx = (x) => (leftHanded ? svgWidth - x : x);
  const mrect = (x, width) => (leftHanded ? svgWidth - x - width : x);
  const lx = (x) => (leftHanded ? LABEL_WIDTH - x : x);

  const stringY = STRINGS.map((_, i) => PADDING_Y + i * STRING_SPACING);

  // Position marker Y coordinates
  const mSingle = (stringY[2] + stringY[3]) / 2;
  const mDoubleTop = (stringY[1] + stringY[2]) / 2;
  const mDoubleBot = (stringY[3] + stringY[4]) / 2;

  const fingerVal = (fingerIdx) => chord?.fingers?.[fingerIdx] ?? null;
  const barres = chord?.barres ?? [];

  const [plucks, setPlucks] = useState({});
  useEffect(() => {
    const timers = new Set();
    const unsubscribe = subscribePlucks((event) => {
      if (event.type === 'stop') {
        setPlucks({});
        return;
      }
      setPlucks((current) => ({ ...current, [event.stringIndex]: event }));
      const timer = setTimeout(() => {
        timers.delete(timer);
        setPlucks((current) => {
          if (current[event.stringIndex]?.id !== event.id) return current;
          const next = { ...current };
          delete next[event.stringIndex];
          return next;
        });
      }, event.duration * 1000);
      timers.add(timer);
    });
    return () => {
      unsubscribe();
      timers.forEach(clearTimeout);
    };
  }, []);

  return (
    <div className="min-w-0 w-full shrink-0">
    <div className={`flex items-start min-w-0 w-full rounded-xl border border-border bg-card p-2 sm:p-3 shadow-lg ${leftHanded ? 'flex-row-reverse' : ''}`}>
        <svg width={LABEL_WIDTH} height={svgHeight} className="shrink-0" aria-label="String labels and open or muted indicators">

          {/* ── String labels & open/muted indicators ── */}
          {STRINGS.map((s, i) => {
            const val = fingerVal(s.fingerIdx);
            const ly = stringY[i];
            return (
              <g key={s.sub}>
                {/* Bullet dot */}
                <circle cx={lx(8)} cy={ly} r={2.8} fill={COLORS.labelText} opacity={0.7} />

                {/* String letter */}
                <text
                  x={leftHanded ? 32 : 20} y={ly + 1}
                  dominantBaseline="middle"
                  fill={COLORS.labelText}
                  fontSize={12}
                  fontFamily="'Nunito', sans-serif"
                  fontWeight="700"
                >
                  {s.label}
                </text>

                {/* Subscript number */}
                <text
                  x={leftHanded ? 42 : 30} y={ly + 5}
                  dominantBaseline="middle"
                  fill={COLORS.labelText}
                  fontSize={8}
                  fontFamily="'Nunito', sans-serif"
                  opacity={0.65}
                >
                  {s.sub}
                </text>

                {/* Open string circle */}
                {val === 0 && (
                  <circle cx={lx(LABEL_WIDTH - 13)} cy={ly} r={7} fill="none" stroke={COLORS.openCircle} strokeWidth={1.8} />
                )}

                <rect
                  aria-hidden="true"
                  data-note={noteName(OPEN_STRING_MIDI[s.fingerIdx])}
                  x={0} y={ly - STRING_SPACING / 2}
                  width={LABEL_WIDTH} height={STRING_SPACING}
                  fill="transparent"
                  className="cursor-pointer"
                  onClick={() => playNote(s.fingerIdx, 0)}
                >
                  <title>{`Open string ${s.sub}: ${noteName(OPEN_STRING_MIDI[s.fingerIdx])}`}</title>
                </rect>

                {/* Muted string X */}
                {val === -1 && (
                  <>
                    <line x1={lx(LABEL_WIDTH - 19)} y1={ly - 6} x2={lx(LABEL_WIDTH - 7)} y2={ly + 6} stroke={COLORS.mutedColor} strokeWidth={1.8} strokeLinecap="round" />
                    <line x1={lx(LABEL_WIDTH - 7)}  y1={ly - 6} x2={lx(LABEL_WIDTH - 19)} y2={ly + 6} stroke={COLORS.mutedColor} strokeWidth={1.8} strokeLinecap="round" />
                  </>
                )}
              </g>
            );
          })}

        </svg>
        {/* RTL makes the scroll start at the nut end when the neck is mirrored; the SVG itself stays LTR. */}
        <div
          key={leftHanded ? 'left' : 'right'}
          dir={leftHanded ? 'rtl' : 'ltr'}
          className="fretboard-scroll min-w-0 flex-1 overflow-x-auto overflow-y-hidden rounded-md"
          role="region"
          aria-label={`20-fret guitar neck, ${leftHanded ? 'left-handed' : 'right-handed'} view. Scroll horizontally to explore frets.`}
          tabIndex={0}
        >
        <svg dir="ltr" width={svgWidth} height={svgHeight} className="max-w-none" aria-label="Guitar fretboard">
          {/* ── Fretboard body ── */}
          <g>

            <style>{`
              @keyframes fretboard-pluck { 0%, 100% { transform: translateY(0); } 20% { transform: translateY(-2.5px); } 40% { transform: translateY(2px); } 60% { transform: translateY(-1.5px); } 80% { transform: translateY(0.8px); } }
              @keyframes fretboard-pluck-ring { from { transform: scale(0.6); opacity: 0.95; } to { transform: scale(1.9); opacity: 0; } }
              .fretboard-pluck { animation: fretboard-pluck 0.5s ease-out; transform-box: fill-box; }
              .fretboard-pluck-ring { animation: fretboard-pluck-ring 0.7s ease-out both; transform-box: fill-box; transform-origin: center; }
              @media (prefers-reduced-motion: reduce) { .fretboard-pluck, .fretboard-pluck-ring { animation: none; } }
            `}</style>

            {/* Wood background */}
            <rect
              x={0} y={PADDING_Y - 12}
              width={NUT_WIDTH + boardWidth}
              height={STRING_SPACING * 5 + 24}
              rx={4} fill={COLORS.wood}
            />

            {/* Subtle wood grain */}
            {Array.from({ length: 10 }, (_, i) => (
              <rect
                key={i}
                x={mrect(NUT_WIDTH + i * (boardWidth / 10) + 3, 3)}
                y={PADDING_Y - 12}
                width={3}
                height={STRING_SPACING * 5 + 24}
                fill={COLORS.woodGrain}
              />
            ))}

            {/* Nut */}
            <rect
              x={mrect(0, NUT_WIDTH)} y={PADDING_Y - 12}
              width={NUT_WIDTH}
              height={STRING_SPACING * 5 + 24}
              rx={2} fill={COLORS.nut}
              stroke={COLORS.nutStroke} strokeWidth={0.8}
            />

            {/* Fret lines */}
            {Array.from({ length: FRET_COUNT }, (_, f) => (
              <line
                key={f}
                x1={mx(NUT_WIDTH + (f + 1) * FRET_WIDTH)}
                x2={mx(NUT_WIDTH + (f + 1) * FRET_WIDTH)}
                y1={PADDING_Y - 12}
                y2={PADDING_Y + STRING_SPACING * 5 + 12}
                stroke={COLORS.fretLine}
                strokeWidth={f === 0 ? 2.5 : 1.4}
                opacity={0.75}
              />
            ))}

            {/* String lines */}
            {STRINGS.map((s, i) => (
              <line
                key={s.sub}
                x1={mx(NUT_WIDTH)} x2={mx(NUT_WIDTH + boardWidth)}
                y1={stringY[i]} y2={stringY[i]}
                stroke={COLORS.stringLine}
                strokeWidth={s.thickness}
                opacity={0.85}
              />
            ))}

            {/* Plucked strings glow while ringing; the ring marks the fret being pressed. */}
            {STRINGS.map((s, rowIdx) => {
              const pluck = plucks[s.fingerIdx];
              if (!pluck) return null;
              const y = stringY[rowIdx];
              const ringX = pluck.fret > 0
                ? mx(NUT_WIDTH + (pluck.fret - 0.5) * FRET_WIDTH)
                : mx(NUT_WIDTH / 2);
              const color = pluck.muted ? COLORS.mutedColor : COLORS.noteFill;
              return (
                <g key={pluck.id} aria-hidden="true" pointerEvents="none">
                  <line
                    x1={mx(NUT_WIDTH)} x2={mx(NUT_WIDTH + boardWidth)}
                    y1={y} y2={y}
                    stroke={color} strokeWidth={s.thickness + 2.5} strokeLinecap="round"
                    className="fretboard-pluck"
                  />
                  <circle cx={ringX} cy={y} r={12} fill="none" stroke={color} strokeWidth={2.5} className="fretboard-pluck-ring" />
                </g>
              );
            })}

            {/* Position marker dots */}
            {Object.entries(POSITION_MARKERS).map(([fret, type]) => {
              const n = parseInt(fret);
              const cx = mx(NUT_WIDTH + (n - 0.5) * FRET_WIDTH);
              return type === 'single'
                ? <circle key={fret} cx={cx} cy={mSingle}    r={5} fill={COLORS.markerDot} opacity={0.55} />
                : (
                  <g key={fret}>
                    <circle cx={cx} cy={mDoubleTop} r={5} fill={COLORS.markerDot} opacity={0.55} />
                    <circle cx={cx} cy={mDoubleBot} r={5} fill={COLORS.markerDot} opacity={0.55} />
                  </g>
                );
            })}

            {/* The horizontal neck uses vertical bars across its string rows. */}
            {barres.map((barre) => {
              const x = mx(NUT_WIDTH + (barre.fret - 0.5) * FRET_WIDTH);
              const fromRow = STRINGS.findIndex((string) => string.fingerIdx === barre.fromString);
              const toRow = STRINGS.findIndex((string) => string.fingerIdx === barre.toString);
              const top = Math.min(stringY[fromRow], stringY[toRow]);
              const bottom = Math.max(stringY[fromRow], stringY[toRow]);
              return (
                <g key={`${barre.fret}-${barre.fromString}`} data-barre-finger={barre.finger}>
                  <title>{`Finger ${barre.finger}: barre at fret ${barre.fret} across ${barre.toString - barre.fromString + 1} strings`}</title>
                  <rect x={x - 11} y={top - 11} width={22} height={bottom - top + 22} rx={11} fill={COLORS.noteFill} stroke={COLORS.noteStroke} strokeWidth={1.5} />
                  <text x={x} y={(top + bottom) / 2} textAnchor="middle" dominantBaseline="central" fontSize={12} fontWeight="700" fill={COLORS.fingerText}>
                    {barre.label ?? barre.finger}
                  </text>
                </g>
              );
            })}

            {/* Note circles (finger positions) */}
            {chord && STRINGS.map((s, rowIdx) => {
              const val = fingerVal(s.fingerIdx);
              if (!val || val <= 0) return null;
              if (barres.some((barre) => barre.fret === val && s.fingerIdx >= barre.fromString && s.fingerIdx <= barre.toString)) return null;
              const cx = mx(NUT_WIDTH + (val - 0.5) * FRET_WIDTH);
              const cy = stringY[rowIdx];
              return (
                <g key={s.sub} data-finger={chord.fingerNumbers?.[s.fingerIdx]}>
                  <circle cx={cx} cy={cy} r={12} fill={COLORS.noteFill} />
                  <circle cx={cx} cy={cy} r={12} fill="none" stroke={COLORS.noteStroke} strokeWidth={1.5} />
                  {chord.fingerNumbers?.[s.fingerIdx] > 0 && (
                    <text x={cx} y={cy} textAnchor="middle" dominantBaseline="central" fontSize={11} fontWeight="700" fill={COLORS.fingerText}>
                      {chord.fingerNumbers[s.fingerIdx]}
                    </text>
                  )}
                </g>
              );
            })}

            {/* Tap any string at any fret to hear that exact note. Pointer-only; keyboard users have Strum/Arpeggio. */}
            <g aria-hidden="true">
              {STRINGS.map((s, rowIdx) =>
                Array.from({ length: FRET_COUNT }, (_, f) => {
                  const fret = f + 1;
                  const midi = OPEN_STRING_MIDI[s.fingerIdx] + fret;
                  return (
                    <rect
                      key={`${s.sub}-${fret}`}
                      data-note={noteName(midi)}
                      x={mrect(NUT_WIDTH + f * FRET_WIDTH, FRET_WIDTH)}
                      y={stringY[rowIdx] - STRING_SPACING / 2}
                      width={FRET_WIDTH}
                      height={STRING_SPACING}
                      fill="transparent"
                      className="cursor-pointer hover:fill-[var(--fretboard-note)] hover:opacity-20"
                      onClick={() => playNote(s.fingerIdx, fret)}
                    >
                      <title>{`String ${s.sub}, fret ${fret}: ${noteName(midi)}`}</title>
                    </rect>
                  );
                })
              )}
            </g>

            {/* Fret numbers */}
            {Array.from({ length: FRET_COUNT }, (_, f) => (
              <text
                key={f}
                x={mx(NUT_WIDTH + (f + 0.5) * FRET_WIDTH)}
                y={boardHeight + 18}
                textAnchor="middle"
                fill={COLORS.fretNumText}
                fontSize={10}
                fontWeight="bold"
                fontFamily="'JetBrains Mono', monospace"
              >
                {f + 1}
              </text>
            ))}
          </g>
        </svg>
      </div>
    </div>
    <p className="mt-3 text-xs leading-relaxed text-muted-foreground">
      Swipe or scroll sideways to explore all 20 frets. Tap any fret to hear its note, or a string name for the open string.
    </p>
    {chord && (
      <div className="mt-3 rounded-xl border border-border bg-secondary p-3">
        <div className="flex flex-wrap gap-x-4 gap-y-2 text-xs text-muted-foreground">
          <span className="font-semibold text-foreground">Finger guide</span>
          {['Index', 'Middle', 'Ring', 'Pinky'].map((name, index) => (
            <span key={name}><strong className="text-accent">{index + 1}</strong> = {name}</span>
          ))}
        </div>
        <p className="mt-2 text-xs leading-relaxed text-muted-foreground">
          A long bar means one finger presses all strings it crosses. Numbers inside the dots or bars are finger numbers, not fret numbers.
        </p>
      </div>
    )}
    </div>
  );
}
