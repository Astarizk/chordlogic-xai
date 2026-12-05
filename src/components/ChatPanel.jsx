// ================================================================
// ChatPanel.jsx — FretBot Chat Interface
// ================================================================
// Props:
//   messages — array of { id, sender: 'user'|'bot', text }
//   onSend   — function(text) called when user sends a message
//   isLoading — whether FretBot has a reply in progress
//   draft     — the model's words while it writes, not checked yet:
//               { text } or { retry: true } (null = nothing yet)
//   status    — the model status (useModelStatus); a bot message's
//               optional "source" says what produced that reply
// ================================================================

import { useState, useRef, useEffect } from 'react';
import { CHORD_QUICK_PICKS, MODEL_QUESTION_GROUPS, QUICK_SUGGESTIONS, RANDOMIZE_POOL } from '../data/suggestions';
import { StatusDot, STATUS_TEXT } from './ModelStatusBar';
import LevelBadge from './LevelBadge';
import { sourceLabel } from '../utils/modelStatus';

const SHORT_STATUS = { fine_tuned: 'Model online', other: 'Other model', mock: 'Mock mode', offline: 'Offline', checking: 'Checking…' };

export default function ChatPanel({ messages, onSend, isLoading = false, draft = null, status = { kind: 'checking' } }) {
  const [input, setInput] = useState('');
  const listRef = useRef(null);

  // Scroll only the message list (not the whole page) to its bottom. Smooth for a new message.
  // While draft words arrive (many times a second), jump straight there, so the scrolls do not fight.
  const scrollToEnd = (behavior) => {
    const list = listRef.current;
    if (list) list.scrollTo({ top: list.scrollHeight, behavior });
  };

  useEffect(() => {
    scrollToEnd('smooth');
  }, [messages, isLoading]);

  useEffect(() => {
    if (draft) scrollToEnd('auto');
  }, [draft]);

  const send = (text) => {
    const msg = (text ?? input).trim();
    if (!msg) return;
    onSend(msg);
    setInput('');
  };

  const handleKey = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      send();
    }
  };

  const handleRandomize = () => {
    const pick = RANDOMIZE_POOL[Math.floor(Math.random() * RANDOMIZE_POOL.length)];
    send(`Show me the ${pick} chord`);
  };

  return (
    <div className="font-chat min-w-0 flex-1 flex flex-col min-h-0 overflow-hidden">

      {/* ── FretBot label (mobile only) ── */}
      <div className="shrink-0 px-5 pt-4 pb-1 lg:hidden flex items-center gap-2">
        <p className="text-sm font-semibold" style={{ fontFamily: 'var(--font-acoustic)' }}>FretBot</p>
        <StatusDot kind={status.kind} />
        <span className={`text-xs ${STATUS_TEXT[status.kind] || ''}`}>{SHORT_STATUS[status.kind]}</span>
      </div>

      {/* ── Messages ── */}
      <div ref={listRef} className="min-h-24 flex-1 overflow-y-auto px-4 py-4 flex flex-col gap-4" role="log" aria-label="FretBot conversation" aria-live="polite">
        {messages.map((msg) => (
          <div
            key={msg.id}
            className={`flex ${msg.sender === 'user' ? 'justify-end' : 'justify-start'}`}
          >
            <div
              className={`max-w-[90%] sm:max-w-[85%] break-words rounded-2xl px-4 py-3 text-sm leading-relaxed ${
                msg.sender === 'user'
                  ? 'bg-primary text-primary-foreground rounded-br-sm'
                  : 'bg-bot-bubble text-bot-foreground rounded-bl-sm'
              }`}
            >
              <p className={msg.sender === 'user'
                ? 'mb-1 text-xs font-semibold opacity-75'
                : 'mb-2 inline-flex rounded-full border border-bot-accent/30 bg-bot-accent/10 px-2.5 py-1 text-xs font-semibold text-bot-accent'
              }>
                {msg.sender === 'user' ? 'You' : 'FretBot'}
              </p>
              {sourceLabel(msg.source) && (
                <p className="mb-2 text-xs text-muted-foreground">{sourceLabel(msg.source).text}</p>
              )}
              <p className="whitespace-pre-line">{msg.text}</p>
              {msg.level && (
                <div className="mt-3 flex flex-wrap items-center gap-2 text-xs">
                  <span className="font-semibold">Chord level:</span>
                  <LevelBadge level={msg.level.level} />
                  {msg.level.level > 1 && msg.level.hardest?.length > 0 && (
                    <span className="opacity-80">because of {msg.level.hardest.join(', ')}</span>
                  )}
                </div>
              )}
              {msg.suggestions?.length > 0 && (
                <div className="mt-3 flex flex-wrap gap-2">
                  {msg.suggestions.map((question) => (
                    <button
                      key={question}
                      type="button"
                      onClick={() => send(question)}
                      disabled={isLoading}
                      className="rounded-full border border-bot-accent/40 bg-bot-accent/10 px-3 py-1.5 text-left text-xs font-medium text-bot-accent transition-colors hover:bg-bot-accent/20 disabled:opacity-50"
                    >
                      {question}
                    </button>
                  ))}
                </div>
              )}
            </div>
          </div>
        ))}
        {isLoading && (
          <div className="flex justify-start">
            <div className="rounded-2xl rounded-bl-sm bg-bot-bubble px-4 py-3 text-sm text-bot-foreground" role="status">
              <p className="mb-2 inline-flex rounded-full border border-bot-accent/30 bg-bot-accent/10 px-2.5 py-1 text-xs font-semibold text-bot-accent">FretBot</p>
              <div className="flex items-center gap-3">
                <span className="flex gap-1 motion-safe:animate-pulse" aria-hidden="true">
                  <span className="size-1.5 rounded-full bg-bot-accent" />
                  <span className="size-1.5 rounded-full bg-bot-accent" />
                  <span className="size-1.5 rounded-full bg-bot-accent" />
                </span>
                <span>{draft?.retry ? 'Checking another answer…' : draft?.text ? 'Checking…' : 'Thinking…'}</span>
              </div>
              {/* The draft is faded: it has not passed the checks yet, and the checked answer replaces it. */}
              {draft?.text && !draft.retry && (
                <p className="mt-2 whitespace-pre-line italic opacity-50" aria-hidden="true">{draft.text}</p>
              )}
            </div>
          </div>
        )}
      </div>

      {/* ── Quick chord chips ── */}
      <div className="chat-shortcuts shrink-0 overflow-y-auto border-t border-border">
      <details className="px-4 py-3">
        <summary className="flex cursor-pointer items-center justify-between gap-2 text-sm font-semibold text-foreground">
          Choose a chord
          <span className="text-xs font-normal text-muted-foreground">Show / hide</span>
        </summary>
        <p className="mt-1 mb-3 text-xs text-muted-foreground">Tap a button to display it on the guitar.</p>
        <div className="grid grid-cols-4 sm:grid-cols-6 gap-2">
          {CHORD_QUICK_PICKS.map((chord) => (
            <button
              key={chord}
              onClick={() => send(`Show me the ${chord} chord`)}
              type="button"
              className="px-2 py-3 text-xs rounded-xl border border-border bg-muted text-foreground hover:bg-accent hover:text-accent-foreground active:scale-95 transition-all font-chat font-semibold"
            >
              {chord}
            </button>
          ))}
        </div>
      </details>

      {/* ── Suggestions dropdown ── */}
      <div className="px-4 pb-3">
        <label className="block text-xs text-muted-foreground">
          Need an idea? Pick an example, then send.
        <select
          className="mt-2 w-full min-w-0 bg-secondary text-foreground text-sm rounded-lg px-3 py-3 border border-border focus:outline-none focus:ring-2 focus:ring-ring"
          defaultValue=""
          onChange={(e) => {
            if (e.target.value) {
              setInput(e.target.value);
              e.target.value = '';
            }
          }}
        >
          <option value="" disabled>Choose an example question…</option>
          {MODEL_QUESTION_GROUPS.map((group) => (
            <optgroup key={group.heading} label={group.heading}>
              {group.questions.map((s) => (
                <option key={s} value={s}>{s}</option>
              ))}
            </optgroup>
          ))}
          <optgroup label="More examples">
            {QUICK_SUGGESTIONS.map((s, i) => (
              <option key={i} value={s}>{s}</option>
            ))}
          </optgroup>
        </select>
        </label>
      </div>
      </div>

      {/* ── Text input + Randomize + Send ── */}
      <div className="shrink-0 border-t border-border bg-secondary px-4 pt-3 pb-4">
        <p className="mb-2 text-xs font-semibold text-muted-foreground">Your question</p>
        <div className="flex flex-wrap gap-2">
        <input
          type="text"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={handleKey}
          placeholder="e.g. Show me a G chord"
          aria-label="Your question for FretBot"
          className="min-w-0 basis-full xl:basis-auto flex-1 bg-background text-foreground text-sm rounded-xl px-4 py-3 border border-border focus:outline-none focus:ring-2 focus:ring-ring placeholder:text-muted-foreground"
        />
        <button
          type="button"
          onClick={handleRandomize}
          title="Random chord"
          aria-label="Randomize chord"
          className="grid size-12 shrink-0 place-items-center bg-accent text-accent-foreground rounded-xl hover:opacity-85 active:scale-95 transition-all"
        >
          <svg viewBox="0 0 24 24" className="size-5" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true">
            <rect x="3" y="3" width="18" height="18" rx="4" />
            {[[8, 8], [16, 8], [12, 12], [8, 16], [16, 16]].map(([cx, cy]) => (
              <circle key={`${cx}-${cy}`} cx={cx} cy={cy} r="1.4" fill="currentColor" stroke="none" />
            ))}
          </svg>
        </button>
        <button
          type="button"
          onClick={() => send()}
          disabled={!input.trim()}
          className="flex-1 xl:flex-none shrink-0 px-5 py-3 bg-primary text-primary-foreground rounded-xl font-semibold text-sm hover:opacity-90 disabled:opacity-35 active:scale-95 transition-all"
        >
          Send
        </button>
        </div>
        <p className="mt-2 text-xs text-muted-foreground">Press Enter or tap Send to ask.</p>
      </div>
    </div>
  );
}
