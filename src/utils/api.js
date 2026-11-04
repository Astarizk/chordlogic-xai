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
// ================================================================

const API_BASE = (import.meta.env.VITE_API_BASE || '').replace(/\/$/, '');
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

async function post(userPrompt, sessionId) {
  return fetch(`${API_BASE}/api/generate`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ user_prompt: userPrompt, ...(sessionId ? { session_id: sessionId } : {}) }),
  });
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

// POST /api/generate — returns the back end's answer (server/README.md lists every field)
export async function generate(userPrompt) {
  const sessionId = readSessionId();
  let response = await post(userPrompt, sessionId);

  if (response.status === 400 && sessionId) {
    // a stored session id the server does not accept: start a new session once
    try {
      sessionStorage.removeItem(SESSION_KEY);
    } catch {
      // storage blocked
    }
    response = await post(userPrompt, null);
  }
  if (!response.ok) {
    throw new Error(`FretBot API error ${response.status}`);
  }

  const data = await response.json();
  if (data.session_id) saveSessionId(data.session_id);
  return data;
}
