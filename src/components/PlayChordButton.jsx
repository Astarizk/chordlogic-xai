// ================================================================
// PlayChordButton.jsx — Hear a chord (strum or arpeggio)
// ================================================================
// Props:
//   chordKey — key in CHORD_LIBRARY, e.g. 'Am'
//   chord    — chord object from CHORD_LIBRARY
//   mode     — 'strum' (default, down-strum), 'up' or 'arpeggio'
//   compact  — true draws a small icon-only pill for chord diagrams
// ================================================================

import { playChord, stopChord, usePlayback } from '../utils/chordAudio';

function PlayIcon({ playing }) {
  return playing ? (
    <svg viewBox="0 0 24 24" className="size-3.5" fill="currentColor" aria-hidden="true">
      <rect x="6" y="6" width="12" height="12" rx="2" />
    </svg>
  ) : (
    <svg viewBox="0 0 24 24" className="size-3.5" fill="currentColor" aria-hidden="true">
      <path d="M8 5.5v13a1 1 0 0 0 1.5.86l10.5-6.5a1 1 0 0 0 0-1.72L9.5 4.64A1 1 0 0 0 8 5.5Z" />
    </svg>
  );
}

export default function PlayChordButton({ chordKey, chord, mode = 'strum', compact = false }) {
  const playback = usePlayback();
  const playing = playback.key === chordKey && playback.mode === mode;
  const modeLabel = { arpeggio: 'Arpeggio', up: 'Strum up' }[mode] ?? 'Strum down';

  const handleClick = (event) => {
    event.stopPropagation();
    if (playing) stopChord();
    else playChord(chordKey, chord, mode);
  };

  if (compact) {
    return (
      <button
        type="button"
        onClick={handleClick}
        aria-label={playing ? `Stop ${chord.name}` : `Play ${chord.name}`}
        title={playing ? 'Stop' : `Play ${chord.name}`}
        className={`mt-1 inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-[11px] font-semibold transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
          playing
            ? 'border-accent bg-accent text-accent-foreground'
            : 'border-border bg-card text-foreground hover:border-accent hover:text-accent'
        }`}
      >
        <PlayIcon playing={playing} />
        {playing ? 'Stop' : 'Play'}
      </button>
    );
  }

  return (
    <button
      type="button"
      onClick={handleClick}
      aria-label={playing ? `Stop ${chord.name}` : `${modeLabel} ${chord.name}`}
      className={`inline-flex items-center gap-2 rounded-xl px-3.5 py-2 text-sm font-semibold transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-card ${
        playing
          ? 'bg-accent text-accent-foreground'
          : mode === 'strum'
            ? 'bg-primary text-primary-foreground hover:opacity-90'
            : 'border border-border bg-card text-foreground hover:border-accent'
      }`}
    >
      <PlayIcon playing={playing} />
      {playing ? 'Stop' : modeLabel}
    </button>
  );
}
