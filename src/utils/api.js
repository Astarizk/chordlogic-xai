// ================================================================
// api.js — Calls to the ChordLogic-XAI back end (server/)
// ================================================================
//
// The back end's address comes from VITE_API_BASE (see .env.example).
// Leave it empty in development: the Vite dev server forwards /api
// to http://localhost:8000 (vite.config.js).
//
// The session id from the first answer is kept in sessionStorage, so
// the back end's session memory follows the learner until the tab closes.
//
// Streaming (VITE_STREAM, on unless it is "0"): the answer comes from
// /api/generate/stream, which first sends a draft of the explanation
// while the model writes it, then the checked answer. Only the checked
// answer has passed the guardrail; the draft is shown as "checking".
// ================================================================

const API_BASE = (import.meta.env.VITE_API_BASE || '').replace(/\/$/, '');
const STREAM = import.meta.env.VITE_STREAM !== '0';
const SESSION_KEY = 'chordlogic-session-id';
export const MAX_PROMPT_CHARS = 500;

function readSessionId() {
  try {
    return sessionStorage.getItem(SESSION_KEY);
  } catch {
    return null; // storage blocked (private window): every message starts a new session
  }
}

function saveSessionId(id) {
  try {
    sessionStorage.setItem(SESSION_KEY, id);
  } catch {
    // storage blocked: nothing to save
  }
}

function forgetSessionId() {
  try {
    sessionStorage.removeItem(SESSION_KEY);
  } catch {
    // storage blocked
  }
}

async function post(path, userPrompt, sessionId) {
  return fetch(`${API_BASE}${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ user_prompt: userPrompt, ...(sessionId ? { session_id: sessionId } : {}) }),
  });
}

// Sends the question. If the stored session id is refused (400), starts a new session once.
async function send(path, userPrompt) {
  const sessionId = readSessionId();
  let response = await post(path, userPrompt, sessionId);
  if (response.status === 400 && sessionId) {
    forgetSessionId();
    response = await post(path, userPrompt, null);
  }
  if (!response.ok) {
    throw new Error(`FretBot API error ${response.status}`);
  }
  return response;
}

// GET /api/health — which model is answering (see modelStatus.js)
export async function getHealth() {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 5000);
  try {
    const response = await fetch(`${API_BASE}/api/health`, { signal: controller.signal, cache: 'no-store' });
    if (!response.ok) throw new Error(`health ${response.status}`);
    return await response.json();
  } finally {
    clearTimeout(timer);
  }
}

// Reads the stream's lines of JSON. onDraft gets { text } or { retry: true }.
async function readStream(response, onDraft) {
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  for (;;) {
    const { value, done } = await reader.read();
    buffer += decoder.decode(value || new Uint8Array(), { stream: !done });
    const lines = buffer.split('\n');
    buffer = lines.pop();
    for (const line of lines) {
      if (!line.trim()) continue;
      const event = JSON.parse(line);
      if (event.type === 'draft') onDraft?.({ text: event.text });
      else if (event.type === 'retry') onDraft?.({ retry: true });
      else if (event.type === 'final') return event.answer;
      else throw new Error('FretBot stream error');
    }
    if (done) throw new Error('FretBot stream ended without an answer');
  }
}

// Returns the back end's checked answer (server/README.md lists every field).
// onDraft (optional) shows the unchecked draft while the model writes.
export async function generate(userPrompt, onDraft) {
  let data;
  if (STREAM && typeof ReadableStream !== 'undefined') {
    const response = await send('/api/generate/stream', userPrompt);
    data = await readStream(response, onDraft);
  } else {
    const response = await send('/api/generate', userPrompt);
    data = await response.json();
  }
  if (data.session_id) saveSessionId(data.session_id);
  return data;
}
