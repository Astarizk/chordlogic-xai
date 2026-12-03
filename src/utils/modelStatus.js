// ================================================================
// modelStatus.js — Is FretBot answering with the fine-tuned model?
// ================================================================
//
// useModelStatus() asks the back end's GET /api/health every 15 s and
// returns one of these kinds:
//   'fine_tuned' — the fine-tuned model is loaded on the GPU and its
//                  adapter file is exactly Run 3's (SHA-256 match),
//                  or (llama.cpp mode) Run 3's adapter in llama.cpp format
//   'other'      — a model is loaded, but its adapter is NOT Run 3's
//   'mock'       — no model: a stand-in answers (front-end work only)
//   'offline'    — the back end does not answer
//   'checking'   — the first check is still running
// sourceLabel() says what produced one FretBot reply.
// ================================================================

import { useCallback, useEffect, useState } from 'react';
import { getHealth } from './api.js';

const POLL_MS = 15000;

export function describeStatus(health, error) {
  if (error) {
    return {
      kind: 'offline',
      label: 'Back end offline',
      detail: 'FretBot cannot answer. Start the back end (server/README.md).',
    };
  }
  if (!health) {
    return { kind: 'checking', label: 'Checking the back end…', detail: '' };
  }
  if (health.model === 'mock') {
    return {
      kind: 'mock',
      label: 'Mock mode — answers are NOT from the fine-tuned model',
      detail: 'No model is loaded. A stand-in writes the chords and the rule engine writes the explanations.',
    };
  }
  const sha = health.adapter_sha256 ? `adapter SHA-256 ${health.adapter_sha256.slice(0, 12)}…` : 'no adapter';
  if (health.model === 'llamacpp' && health.fine_tuned && health.adapter_is_run3) {
    // Run 3's adapter converted for llama.cpp (its hash is checked against the converted file): runs on an AMD
    // GPU. The 4-bit base file is Ollama's, not the one of the paper's tests.
    return {
      kind: 'fine_tuned',
      label: 'Fine-tuned model online (llama.cpp)',
      detail: `Llama 3.2 3B (4-bit GGUF) + the final Run 3 adapter in llama.cpp format, on ${health.device}`,
    };
  }
  if (health.fine_tuned && health.adapter_is_run3) {
    return {
      kind: 'fine_tuned',
      label: 'Fine-tuned model online',
      detail: `Llama-3.2-3B + Run 3 LoRA adapter (${sha}) on ${health.device}`,
    };
  }
  return {
    kind: 'other',
    label: 'Model online — but the adapter is NOT Run 3',
    detail: `${health.adapter || 'unknown adapter'} (${sha}) on ${health.device || 'unknown device'}`,
  };
}

export function useModelStatus() {
  const [health, setHealth] = useState(null);
  const [offline, setOffline] = useState(false);

  // State changes only when the answer changes: App re-renders on every state change,
  // and a re-render remounts the chat panel (it would clear a half-typed question).
  const refresh = useCallback(async () => {
    try {
      const next = await getHealth();
      setHealth((prev) => (JSON.stringify(prev) === JSON.stringify(next) ? prev : next));
      setOffline(false);
    } catch {
      setOffline(true);
    }
  }, []);

  useEffect(() => {
    refresh();
    const timer = setInterval(refresh, POLL_MS);
    return () => clearInterval(timer);
  }, [refresh]);

  return { ...describeStatus(health, offline), health, refresh };
}

// What produced one reply (the back end's "model" and "status" fields)
export function sourceLabel(source) {
  if (!source) return null;
  if (source.model === 'mock') return { text: 'Mock — not the fine-tuned model', kind: 'mock' };
  if (source.chordList) {
    if (source.model === 'real' || source.model === 'llamacpp') {
      if (source.status === 'safe_default') {
        return { text: "List from chord library — the model's note failed the checks, so it is left out", kind: 'other' };
      }
      return { text: 'Fine-tuned model · list from chord library · checked by guardrail', kind: 'fine_tuned' };
    }
    if (source.modelOffline) return { text: 'Chord library only — the model is offline', kind: 'checking' };
  }
  if (source.model === 'real' || source.model === 'llamacpp') {
    if (source.status === 'safe_default') {
      return { text: 'Safe Default — the model\'s answer failed the checks; the rule engine wrote part of it', kind: 'other' };
    }
    return { text: 'Fine-tuned model · checked by the guardrail', kind: 'fine_tuned' };
  }
  return { text: 'Chord dictionary / fixed text — no model needed', kind: 'checking' };
}
