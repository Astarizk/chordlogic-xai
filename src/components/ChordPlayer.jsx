// ================================================================
// ChordPlayer.jsx — Compact buttons to hear the shown chord
// ================================================================
// Four small buttons. Each one also makes the plucked strings glow
// on the fretboard while they ring.
// ================================================================

import { useEffect, useRef } from 'react';
import { playChord, stopChord, usePlayback, chordNotes } from '../utils/chordAudio';

const iconProps = {
  viewBox: '0 0 24 24',
  className: 'size-4',
  fill: 'none',
  stroke: 'currentColor',
  strokeWidth: 2,
  strokeLinecap: 'round',
  strokeLinejoin: 'round',
  'aria-hidden': true,
};

const OPTIONS = [
  {
    mode: 'strum',
    label: 'Strum down',
    keys: ['h'],
    keyHint: 'H',
    icon: (
      <svg {...iconProps}>
        <path d="M12 4v15" />
        <path d="m6 13 6 6 6-6" />
      </svg>
    ),
  },
  {
    mode: 'up',
    label: 'Strum up',
    keys: ['j'],
    keyHint: 'J',
    icon: (
      <svg {...iconProps}>
        <path d="M12 20V5" />
        <path d="m6 11 6-6 6 6" />
      </svg>
    ),
  },
  {
    mode: 'chuck',
    label: 'Chuck',
    keys: ['l'],
    keyHint: 'L',
    icon: (
      <svg {...iconProps}>
        <path d="M4 12h16" strokeWidth={3} />
        <path d="M8 6.5 9.5 9M16 6.5 14.5 9M8 17.5 9.5 15M16 17.5 14.5 15" />
      </svg>
    ),
  },
  {
    mode: 'arpeggio',
    label: 'Arp',
    keys: ['y'],
    keyHint: 'Y',
    icon: (
      <svg {...iconProps}>
        <circle cx="5" cy="19" r="2" fill="currentColor" stroke="none" />
        <circle cx="12" cy="12" r="2" fill="currentColor" stroke="none" />
        <circle cx="19" cy="5" r="2" fill="currentColor" stroke="none" />
      </svg>
    ),
  },
];

const StopIcon = (
  <svg viewBox="0 0 24 24" className="size-4" fill="currentColor" aria-hidden="true">
    <rect x="6" y="6" width="12" height="12" rx="2" />
  </svg>
);

function isTypingTarget(target) {
  return (
    target instanceof HTMLElement &&
    (target.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName))
  );
}

function togglePlayback(playback, chordKey, chord, mode) {
  if (playback.key === chordKey && playback.mode === mode) {
    stopChord();
    return;
  }
  playChord(chordKey, chord, mode);
}

export default function ChordPlayer({ chordKey, chord }) {
  const playback = usePlayback();
  const notes = chordNotes(chord);
  const sectionRef = useRef(null);

  useEffect(() => {
    function handleKeyDown(event) {
      const section = sectionRef.current;
      if (
        !section ||
        section.getClientRects().length === 0 ||
        event.defaultPrevented ||
        event.repeat ||
        event.altKey ||
        event.ctrlKey ||
        event.metaKey ||
        isTypingTarget(event.target)
      ) {
        return;
      }
      const pressedKey = event.key.length === 1 ? event.key.toLowerCase() : event.key;
      const option = OPTIONS.find((item) => item.keys.includes(pressedKey));
      if (!option) return;
      event.preventDefault();
      togglePlayback(playback, chordKey, chord, option.mode);
    }

    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [playback, chordKey, chord]);

  return (
    <section
      ref={sectionRef}
      aria-label={`Listen to ${chord.name}`}
      className="flex flex-col gap-3 rounded-2xl border border-border bg-card p-3 sm:p-4"
    >
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <p className="text-sm font-semibold text-foreground">Hear it</p>
        <ul className="flex flex-wrap gap-1.5" aria-label="Notes in this chord">
          {notes.map((note) => (
            <li
              key={`${note.stringIndex}-${note.fret}`}
              className="rounded-md border border-border bg-secondary px-1.5 py-0.5 font-mono text-[11px] text-muted-foreground"
            >
              {note.name}
            </li>
          ))}
        </ul>
      </div>

      <div className="grid grid-cols-2 gap-1.5 sm:grid-cols-4">
        {OPTIONS.map((option) => {
          const playing = playback.key === chordKey && playback.mode === option.mode;
          const primary = option.mode === 'strum';
          return (
            <button
              key={option.mode}
              type="button"
              onClick={() => togglePlayback(playback, chordKey, chord, option.mode)}
              aria-pressed={playing}
              aria-label={playing ? `Stop ${chord.name}` : `${option.label} ${chord.name}`}
              className={`flex min-h-10 items-center gap-2 rounded-lg border px-2.5 py-1.5 text-left transition-colors active:scale-[0.97] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-card ${
                playing
                  ? 'border-accent bg-accent text-accent-foreground'
                  : primary
                    ? 'border-primary bg-primary text-primary-foreground hover:opacity-90'
                    : 'border-border bg-secondary text-foreground hover:border-accent'
              }`}
            >
              <span
                className={`flex size-6 shrink-0 items-center justify-center rounded-full ${
                  playing || primary ? 'bg-black/15' : 'bg-card text-accent'
                }`}
              >
                {playing ? StopIcon : option.icon}
              </span>
              <span className="text-xs font-semibold leading-tight">{playing ? 'Stop' : option.label}</span>
              <kbd
                aria-hidden="true"
                className="ml-auto hidden rounded border border-current/30 px-1 font-mono text-[10px] leading-4 opacity-75 sm:inline-block"
              >
                {option.keyHint}
              </kbd>
            </button>
          );
        })}
      </div>

      <p className="text-xs leading-relaxed text-muted-foreground">
        <span className="font-semibold text-foreground">Strum down</span> sweeps thick to thin.{' '}
        <span className="font-semibold text-foreground">Strum up</span> sweeps thin to thick.{' '}
        <span className="font-semibold text-foreground">Chuck</span> is a muted slap.{' '}
        <span className="font-semibold text-foreground">Arp</span> plays the notes one at a time.
        A glowing string is ringing, and its ring shows the fret your finger presses.{' '}
        Keys: H strums down, J strums up, L chucks, and Y arpeggiates.
      </p>
    </section>
  );
}
