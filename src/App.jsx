// ================================================================
// App.jsx — ChordLogic-XAI Main Layout
// ================================================================
// Mobile:  tab switcher — "Fretboard Visualizer" | "FretBot"
// Desktop: side-by-side split panels (no tabs needed)
//
// The back end: src/utils/chatLogic.js and src/utils/api.js.
// The status bar under the header shows whether the fine-tuned model
// is answering (src/utils/modelStatus.js).
// Chord sounds play in the browser (src/utils/chordAudio.js).
// ================================================================

import { useLayoutEffect, useState } from 'react';
import Fretboard from './components/Fretboard';
import ChordDiagram from './components/ChordDiagram';
import ChatPanel from './components/ChatPanel';
import LevelBadge from './components/LevelBadge';
import ChordPlayer from './components/ChordPlayer';
import ChordLibrary from './components/ChordLibrary';
import { levelOf } from './data/chordLevels';
import ModelStatusBar, { StatusDot } from './components/ModelStatusBar';
import { CHORD_LIBRARY } from './data/chords';
import { FRETBOT_MESSAGES } from './data/suggestions';
import { generateResponse, getRelatedChords } from './utils/chatLogic';
import { useModelStatus } from './utils/modelStatus';

// Scrolls the fretboard panel that is on screen back to the top,
// so a chord picked from the library is easy to see.
const scrollToVisibleFretboard = () => {
  requestAnimationFrame(() => {
    const visiblePanel = [...document.querySelectorAll('[data-fretboard-panel]')].find(
      (element) => element.getClientRects().length > 0
    );
    if (!visiblePanel) return;
    const prefersReducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const behavior = prefersReducedMotion ? 'auto' : 'smooth';
    visiblePanel.scrollTo({ top: 0, behavior });
    visiblePanel.scrollIntoView({ behavior, block: 'start' });
  });
};

export default function App() {
  const status = useModelStatus();
  // Mobile tab: 'fretboard' | 'chat'
  const [mobileTab, setMobileTab] = useState('fretboard');
  const [theme, setTheme] = useState('dark');
  const [leftHanded, setLeftHanded] = useState(false);

  const [currentChord, setCurrentChord] = useState(null);
  const [relatedChords, setRelatedChords] = useState([]);
  const [pendingReplies, setPendingReplies] = useState(0);
  // The model's draft while it writes (not checked yet): { text } or { retry: true }
  const [draft, setDraft] = useState(null);
  const [messages, setMessages] = useState([
    {
      id: 1,
      sender: 'bot',
      text: FRETBOT_MESSAGES.welcome,
    },
  ]);

  useLayoutEffect(() => {
    document.documentElement.dataset.theme = theme;
  }, [theme]);

  const handleSend = async (text) => {
    const userMsg = { id: Date.now(), sender: 'user', text };
    setMessages((prev) => [...prev, userMsg]);
    setPendingReplies((count) => count + 1);

    try {
      await new Promise((resolve) => setTimeout(resolve, 380));
      const response = await generateResponse(text, CHORD_LIBRARY, setDraft);
      const botMsg = { id: Date.now() + 1, sender: 'bot', text: response.text, source: response.source, suggestions: response.suggestions, level: response.level };
      setMessages((prev) => [...prev, botMsg]);

      if (response.displayChord && CHORD_LIBRARY[response.displayChord]) {
        setCurrentChord({ key: response.displayChord, ...CHORD_LIBRARY[response.displayChord] });
        setRelatedChords(response.relatedChords || []);
        // On mobile, switch to fretboard tab so the user sees the chord
        setMobileTab('fretboard');
      }
    } catch {
      setMessages((prev) => [
        ...prev,
        {
          id: Date.now() + 1,
          sender: 'bot',
          text: FRETBOT_MESSAGES.error,
        },
      ]);
    } finally {
      setDraft(null);
      setPendingReplies((count) => count - 1);
      status.refresh();
    }
  };

  const selectChord = (key) => {
    if (!CHORD_LIBRARY[key]) return;
    setCurrentChord({ key, ...CHORD_LIBRARY[key] });
    // Diagram clicks stay local even when generateResponse uses an async API.
    setRelatedChords(getRelatedChords(key, CHORD_LIBRARY));
    scrollToVisibleFretboard();
  };

  // ── Fretboard panel content ──────────────────────────────────
  // A plain element, not a component made inside App: a new component on every redraw would
  // rebuild the panel each time (losing its scroll position).
  const fretboardPanel = (
    <div data-fretboard-panel className="min-w-0 flex flex-col gap-5 p-4 sm:p-6 overflow-y-auto flex-1">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="flex flex-wrap items-center gap-2 text-sm text-foreground font-semibold">
          {currentChord ? currentChord.name : 'Your interactive guitar view'}
          {currentChord && <LevelBadge level={levelOf(currentChord.key, currentChord)} />}
        </p>
        <div className="flex flex-wrap items-center gap-2">
          <div role="group" aria-label="Fretboard orientation" className="inline-flex rounded-full border border-border bg-secondary p-0.5">
            {[
              { value: false, label: 'Right-handed' },
              { value: true, label: 'Left-handed' },
            ].map((option) => (
              <button
                key={option.label}
                type="button"
                onClick={() => setLeftHanded(option.value)}
                aria-pressed={leftHanded === option.value}
                className={`rounded-full px-3 py-1 text-xs font-semibold transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                  leftHanded === option.value
                    ? 'bg-primary text-primary-foreground'
                    : 'text-muted-foreground hover:text-foreground'
                }`}
              >
                {option.label}
              </button>
            ))}
          </div>
          <span className="rounded-full border border-border bg-secondary px-3 py-1 text-xs text-muted-foreground">
            {currentChord ? 'Selection displayed' : 'Ready when you are'}
          </span>
        </div>
      </div>

      {currentChord && <ChordPlayer chordKey={currentChord.key} chord={currentChord} />}

      <div data-fretboard-view>
        <Fretboard chord={currentChord} leftHanded={leftHanded} />
      </div>

      {!currentChord && (
        <div className="rounded-2xl border border-border bg-card p-5">
          <p className="font-chat text-lg font-semibold">Start with a question.</p>
          <p className="mt-2 text-sm leading-relaxed text-muted-foreground">
            Choose a shortcut or ask FretBot a question. The guitar updates here and your explanation appears in the chat.
          </p>
          <div className="mt-4 flex flex-wrap gap-3">
            <button type="button" onClick={() => handleSend('Show me a C chord')} className="rounded-xl bg-primary px-4 py-3 text-sm font-semibold text-primary-foreground hover:opacity-90">
              Try a sample question →
            </button>
            <button type="button" onClick={() => setMobileTab('chat')} className="rounded-xl border border-border bg-secondary px-4 py-3 text-sm font-semibold lg:hidden">
              Open FretBot
            </button>
          </div>
        </div>
      )}

      {relatedChords.length > 0 && (
        <div>
          <p className="text-xs text-muted-foreground font-mono uppercase tracking-wider mb-3">
            Explore another chord — tap to switch
          </p>
          <div className="flex flex-wrap gap-5">
            {relatedChords.map((key) =>
              CHORD_LIBRARY[key] ? (
                <ChordDiagram
                  key={key}
                  chordKey={key}
                  chord={CHORD_LIBRARY[key]}
                  onClick={() => selectChord(key)}
                  leftHanded={leftHanded}
                />
              ) : null
            )}
          </div>
        </div>
      )}

      <ChordLibrary library={CHORD_LIBRARY} currentKey={currentChord?.key} onSelect={selectChord} leftHanded={leftHanded} />
    </div>
  );

  // ── Chat panel content ───────────────────────────────────────
  // Also a plain element: App redraws for every draft word, and the chat must keep its scroll and typed text.
  const chatPanel = (
    <ChatPanel messages={messages} onSend={handleSend} isLoading={pendingReplies > 0} draft={draft} status={status} />
  );

  return (
    <div className="workspace-shell min-h-dvh flex flex-col bg-background text-foreground">

      {/* ── Header ── */}
      <header className="shrink-0 bg-card border-b border-border">
        <div className="mx-auto max-w-7xl lg:max-w-none grid grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)] items-center gap-2 px-4 sm:px-6 py-4">
        <div className="col-start-2 min-w-0 text-center">
        <p className="mb-1 font-chat text-xs text-muted-foreground">Acoustic guitar workspace</p>
        <h1
          className="text-lg sm:text-2xl font-bold text-accent"
          style={{ fontFamily: 'var(--font-acoustic)' }}
        >
          ChordLogic-XAI
        </h1>
        </div>
        <div className="flex shrink-0 items-center justify-self-end gap-3">
        <span className="hidden sm:inline font-chat text-xs text-muted-foreground">Appearance</span>
        <button
          type="button"
          onClick={() => setTheme((current) => current === 'dark' ? 'light' : 'dark')}
          className={`relative shrink-0 h-7 w-12 rounded-full border border-border shadow-sm transition-colors focus:outline-none focus:ring-2 focus:ring-ring focus:ring-offset-2 focus:ring-offset-card ${
            theme === 'dark' ? 'bg-secondary' : 'bg-accent'
          }`}
          role="switch"
          aria-checked={theme === 'light'}
          aria-label={`Switch to ${theme === 'dark' ? 'light' : 'dark'} mode`}
          title={`Switch to ${theme === 'dark' ? 'light' : 'dark'} mode`}
        >
          <span
            className={`absolute top-1/2 grid size-5 -translate-y-1/2 place-items-center rounded-full bg-card text-accent shadow transition-[left] ${
              theme === 'light' ? 'left-6' : 'left-1'
            }`}
            aria-hidden="true"
          >
            {theme === 'dark' ? (
              <svg viewBox="0 0 24 24" className="size-3" fill="none" stroke="currentColor" strokeWidth="1.8">
                <path strokeLinecap="round" strokeLinejoin="round" d="M20.2 15.6A8.5 8.5 0 0 1 8.4 3.8 8.5 8.5 0 1 0 20.2 15.6Z" />
              </svg>
            ) : (
              <svg viewBox="0 0 24 24" className="size-3" fill="none" stroke="currentColor" strokeWidth="1.8">
                <circle cx="12" cy="12" r="3.5" />
                <path strokeLinecap="round" d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M18.7 5.3l-1.4 1.4M6.7 17.3l-1.4 1.4" />
              </svg>
            )}
          </span>
        </button>
        </div>
        </div>
      </header>

      {/* ── Model status (online / offline) ── */}
      <ModelStatusBar status={status} />

      <div className="mx-auto w-full max-w-7xl lg:max-w-none px-4 sm:px-6 pt-5 pb-4 sm:pt-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="font-chat text-lg sm:text-xl font-semibold text-foreground">Ask. See. Explore.</h2>
            <p className="mt-1 font-chat text-xs sm:text-sm text-muted-foreground">Your questions and your guitar, in one place.</p>
          </div>
          <span className="hidden md:inline-flex items-center gap-2 rounded-full border border-border bg-secondary px-3 py-2 font-chat text-xs text-muted-foreground">
            <span className="size-2 rounded-full bg-accent" /> Interactive workspace
          </span>
        </div>
      </div>

      {/* ── Mobile Tab Bar (hidden on lg+) ── */}
      <div className="mx-auto w-full max-w-7xl px-4 sm:px-6 lg:hidden">
      <div className="shrink-0 flex rounded-xl border border-border bg-card overflow-hidden">
        <button
          onClick={() => setMobileTab('fretboard')}
          className={`flex-1 py-3 text-sm font-semibold transition-colors relative ${
            mobileTab === 'fretboard'
              ? 'text-foreground'
              : 'text-muted-foreground'
          }`}
          style={{ fontFamily: 'var(--font-display)' }}
        >
          Fretboard Visualizer
          {mobileTab === 'fretboard' && (
            <span className="absolute bottom-0 left-4 right-4 h-0.5 bg-accent rounded-full" />
          )}
        </button>

        <button
          onClick={() => setMobileTab('chat')}
          className={`flex-1 py-3 text-sm font-semibold transition-colors relative ${
            mobileTab === 'chat'
              ? 'text-foreground'
              : 'text-muted-foreground'
          }`}
          style={{ fontFamily: 'var(--font-display)' }}
        >
          <span className="inline-flex items-center gap-1.5">
            FretBot
            <StatusDot kind={status.kind} />
          </span>
          {mobileTab === 'chat' && (
            <span className="absolute bottom-0 left-4 right-4 h-0.5 bg-accent rounded-full" />
          )}
        </button>
      </div>
      </div>

      {/* ── Mobile: single active panel ── */}
      <div className="mobile-workspace mx-auto w-full max-w-7xl flex flex-col lg:hidden px-4 sm:px-6 py-4">
        <div className="flex min-h-0 flex-1 flex-col rounded-2xl border border-border bg-secondary overflow-hidden">
        {mobileTab === 'fretboard' ? fretboardPanel : chatPanel}
        </div>
      </div>

      {/* ── Desktop: side-by-side panels ── */}
      <main className="desktop-workspace mx-auto w-full max-w-none hidden lg:flex gap-5 px-6 pb-6">

        {/* LEFT — Fretboard */}
        <div className="min-w-0 flex flex-col lg:flex-[3] rounded-2xl border border-border bg-secondary overflow-hidden">
          <div className="flex h-20 shrink-0 flex-col justify-center px-6 py-3 border-b border-border bg-card">
            <p className="mb-1 font-chat text-xs text-muted-foreground">YOUR GUITAR VIEW</p>
            <h2 className="text-sm font-semibold text-foreground" style={{ fontFamily: 'var(--font-display)' }}>
              Fretboard Visualizer
            </h2>
          </div>
          <div className="flex-1 overflow-y-auto">
            {fretboardPanel}
          </div>
        </div>

        {/* RIGHT — Chat */}
        <div className="min-w-0 flex flex-col lg:flex-[2] rounded-2xl border border-border bg-background overflow-hidden">
          <div className="flex h-20 shrink-0 flex-col justify-center px-6 py-3 border-b border-border bg-card">
            <div className="flex items-center gap-2">
              <h2 className="text-sm font-semibold text-foreground" style={{ fontFamily: 'var(--font-acoustic)' }}>
                FretBot
              </h2>
              <StatusDot kind={status.kind} />
            </div>
            <p className="font-chat text-xs text-muted-foreground mt-1">Ask a question or use the shortcuts below</p>
          </div>
          {chatPanel}
        </div>
      </main>

      <footer className="shrink-0 border-t border-border bg-card px-4 sm:px-6 py-3">
        <p className="mx-auto max-w-7xl lg:max-w-none text-center font-chat text-xs leading-relaxed text-muted-foreground">
          {'Guitar samples: Fluid R3 GM soundfont by Frank Wen, via '}
          <a href="https://github.com/gleitz/midi-js-soundfonts" target="_blank" rel="noopener noreferrer" className="underline underline-offset-2 hover:text-accent">
            gleitz/midi-js-soundfonts
          </a>
          {', licensed '}
          <a href="https://creativecommons.org/licenses/by/3.0/" target="_blank" rel="noopener noreferrer" className="underline underline-offset-2 hover:text-accent">
            CC BY 3.0
          </a>
          {'. Samples are played unmodified.'}
        </p>
      </footer>
    </div>
  );
}
