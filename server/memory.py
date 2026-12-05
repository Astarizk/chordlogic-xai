"""Session-based conversational memory (paper, Ch. III "Session-based Conversational Memory").

Each conversation has a session_id (uuid.uuid4()). Its memory is one JSON Lines file, data/sessions/<session_id>.jsonl,
with the paper's record fields: session_id, memory_id, timestamp_utc, memory_type, content, source_turns,
importance_score, expires_after_session. The memory is read only at inference time; it never changes the model.

  Trigger      count_prompt_tokens(messages) counts the active conversation with the model's tokenizer (an estimate in
               mock mode). Above SESSION_COMPRESSION_THRESHOLD = int(0.75 * MAX_PROMPT_TOKENS) the older turns are
               summarized (summarize_session_context) into records and leave the active conversation.
  Statements   A learner's explicit statement ("I know G, C and D", "I like country", "I can't play barre chords") is
               saved at once, because it is the context the later turns need (version 1 addition to the paper's
               trigger; it is still a task-relevant summary, never the raw message).
  Retrieval    load_session_memory(session_id) reads only that session's file. retrieve() ranks its records by
               memory_type, keyword overlap with the new message and importance_score (no vector database).
  Prompt       context_block() is the paper's "Relevant learner context" block for the system prompt.

The active conversation (the recent turns and the last answer) is kept in the server's memory only and is lost on a
restart; the JSONL records stay on disk until DELETE /api/session/{id} removes them.
"""

import json
import re
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from intent import find_chords, find_genre

MEMORY_TYPES = ("learner_profile", "known_chords", "preferred_genre", "current_goal", "prior_progression",
                "correction", "system_note")
ALWAYS_RELEVANT = {"learner_profile", "known_chords", "preferred_genre", "correction"}
SESSION_ID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
KEEP_TURNS = 4            # turns that stay in the active conversation after a summary
IDLE_SECONDS = 6 * 3600   # an active conversation untouched this long is dropped from the server's memory
_WORD_RE = re.compile(r"[a-z][a-z0-9#/]*")  # words and chord names, read from the lower-cased text
_STOP = {"the", "a", "an", "and", "or", "to", "in", "of", "is", "it", "me", "my", "i", "you", "what", "how", "do",
         "can", "this", "that", "for", "with", "on", "be", "are", "learner", "chord", "chords"}


def new_session_id():
    return str(uuid.uuid4())


def valid_session_id(session_id):
    return bool(session_id and SESSION_ID_RE.match(session_id))


def _now():
    return datetime.now(timezone.utc).isoformat()


def _words(text):
    return set(_WORD_RE.findall(text.lower())) - _STOP


def _join(items):
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def learner_statements(text):
    """[(memory_type, content, importance)] for the explicit learner statements in one message."""
    out = []
    t = text.replace("’", "'")
    m = re.search(r"\bI (?:know|can play|already (?:know|play)|have learned|learned)\b(.*)", t)
    if m and find_chords(m.group(1)):
        out.append(("known_chords", f"The learner knows {_join(list(dict.fromkeys(find_chords(m.group(1)))))}.", 0.9))
    m = re.search(r"\bI (?:can't|cannot|can not|don't know how to) play\b(.*)", t, re.I)
    if m:
        if re.search(r"\bbarre", m.group(1), re.I):
            out.append(("correction", "The learner cannot play barre chords yet; avoid them unless asked.", 0.9))
        elif find_chords(m.group(1)):
            names = _join(list(dict.fromkeys(find_chords(m.group(1)))))
            out.append(("correction", f"The learner cannot play {names} yet; avoid it unless asked.", 0.9))
    genre = find_genre(t)
    if genre and re.search(r"\bI (?:like|love|prefer|enjoy|mostly play|listen to|play)\b", t, re.I):
        out.append(("preferred_genre", f"The learner prefers {genre} music.", 0.8))
    m = re.search(r"\bI(?:'m| am) (?:a |an )?(?:complete |total |absolute )?(beginner|intermediate|new to (?:the )?guitar|"
                  r"just starting)", t, re.I)
    if m:
        level = "intermediate" if m.group(1).lower() == "intermediate" else "beginner"
        out.append(("learner_profile", f"The learner is {'an' if level == 'intermediate' else 'a'} {level}.", 0.8))
    m = re.search(r"\bI (?:want|would like|need|am trying) to (learn|practi[cs]e|play|get better at)\b([^.?!]{3,60})",
                  t, re.I)
    if m:
        out.append(("current_goal", f"The learner wants to {m.group(1).lower()}{m.group(2).rstrip()}.", 0.6))
    return out


def summarize_session_context(turns):
    """Task-relevant records from older turns: the progressions the learner was given or asked about, and the key
    the learner has been working in. turns: [{"role", "content", "turn", "answer"?}]."""
    records, keys = [], []
    for t in turns:
        a = t.get("answer")
        if t["role"] == "assistant" and a and a.get("progression"):
            keys.append(a["key"])
            records.append(("prior_progression",
                            f"Earlier the learner worked on {' - '.join(a['progression'])} in {a['key']}.", 0.6,
                            [t["turn"]]))
    if keys:
        common = max(set(keys), key=keys.count)
        records.append(("current_goal", f"The learner has been practising in {common}.", 0.6,
                        [t["turn"] for t in turns if (t.get("answer") or {}).get("key") == common]))
    return records


class SessionMemory:
    def __init__(self, folder, max_prompt_tokens, count_tokens):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.threshold = int(0.75 * max_prompt_tokens)  # paper: SESSION_COMPRESSION_THRESHOLD
        self.count_tokens = count_tokens
        self._lock = threading.Lock()
        self._active = {}

    # ---- the JSONL store ----------------------------------------------------------------------------------
    def _file(self, session_id):
        if not valid_session_id(session_id):
            raise ValueError("invalid session_id")
        return self.folder / f"{session_id}.jsonl"

    def load_session_memory(self, session_id):
        path = self._file(session_id)
        if not path.exists():
            return []
        with self._lock, open(path, encoding="utf-8") as f:
            records = [json.loads(line) for line in f if line.strip()]
        return [r for r in records if r.get("session_id") == session_id]  # never another session's record

    def remember(self, session_id, memory_type, content, source_turns, importance, expires=True):
        """Append one record (unless the same content is already stored). Returns the record or None."""
        assert memory_type in MEMORY_TYPES
        if any(r["content"] == content for r in self.load_session_memory(session_id)):
            return None
        record = {"session_id": session_id, "memory_id": f"mem_{uuid.uuid4().hex[:12]}", "timestamp_utc": _now(),
                  "memory_type": memory_type, "content": content, "source_turns": list(source_turns),
                  "importance_score": round(float(importance), 2), "expires_after_session": bool(expires)}
        with self._lock, open(self._file(session_id), "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
        return record

    def delete(self, session_id):
        path = self._file(session_id)
        with self._lock:
            self._active.pop(session_id, None)
            existed = path.exists()
            if existed:
                path.unlink()
        return existed

    # ---- the active conversation --------------------------------------------------------------------------
    def state(self, session_id):
        now = time.time()
        with self._lock:
            for sid in [s for s, st in self._active.items() if now - st["seen"] > IDLE_SECONDS]:
                del self._active[sid]
            st = self._active.setdefault(session_id, {"turns": [], "turn_no": 0, "last": None, "seen": now})
            st["seen"] = now
            return st

    def add_turn(self, session_id, role, content, answer=None):
        st = self.state(session_id)
        st["turn_no"] += 1
        st["turns"].append({"role": role, "content": content, "turn": st["turn_no"], "answer": answer})
        if answer and answer.get("progression"):
            st["last"] = {"key": answer["key"], "progression": list(answer["progression"]), "kind": "progression"}
            if answer.get("picked"):  # version 2: the chord a "What comes after" answer chose, for "why that one?"
                st["last"]["picked"] = answer["picked"]
        elif answer and answer.get("concept"):  # "What does it do?" follows on from the last term explained
            st["last"] = dict(st["last"] or {}, concept=list(answer["concept"]), kind="concept")
        elif answer and answer.get("lookup"):  # "How about D?" follows on from the last chord shown
            st["last"] = dict(st["last"] or {}, kind="lookup", chord=answer["lookup"])
        elif answer and answer.get("subject"):  # "What is A major?" then "How about G major?" asks the same about G major
            st["last"] = dict(st["last"] or {}, kind="subject", chord=answer["subject"])
        return st["turn_no"]

    def note_statements(self, session_id, text, turn):
        return [r for kind, content, imp in learner_statements(text)
                if (r := self.remember(session_id, kind, content, [turn], imp))]

    def count_prompt_tokens(self, session_id):
        msgs = [{"role": t["role"], "content": t["content"]} for t in self.state(session_id)["turns"]]
        return self.count_tokens(msgs) if msgs else 0

    def compress_if_needed(self, session_id):
        """Summarize the older turns once the conversation passes the threshold. Returns the new records."""
        if self.count_prompt_tokens(session_id) <= self.threshold:
            return []
        st = self.state(session_id)
        old, st["turns"] = st["turns"][:-KEEP_TURNS], st["turns"][-KEEP_TURNS:]
        return [r for kind, content, imp, turns in summarize_session_context(old)
                if (r := self.remember(session_id, kind, content, turns, imp))]

    # ---- retrieval ----------------------------------------------------------------------------------------
    def retrieve(self, session_id, query, limit=5):
        """The records worth showing the model for this message, best first."""
        records = self.load_session_memory(session_id)
        latest = {}
        for r in records:  # one record per type for profile and genre: the newest wins
            if r["memory_type"] in ("learner_profile", "preferred_genre"):
                latest[r["memory_type"]] = r["memory_id"]
        q = _words(query)
        scored = []
        for r in records:
            if r["memory_type"] in latest and latest[r["memory_type"]] != r["memory_id"]:
                continue
            overlap = len(q & _words(r["content"]))
            if r["memory_type"] not in ALWAYS_RELEVANT and overlap == 0:
                continue
            if r["importance_score"] < 0.5:
                continue
            scored.append((r["importance_score"] + 0.15 * overlap + (0.2 if r["memory_type"] in ALWAYS_RELEVANT else 0),
                           r["timestamp_utc"], r))
        scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
        return [r for _, _, r in scored[:limit]]

    @staticmethod
    def context_block(records):
        if not records:
            return ""
        lines = "\n".join(r["content"] for r in records)
        return f"Relevant learner context (use it only when it fits the current request):\n{lines}"

    @staticmethod
    def preferred_genre(records):
        for r in records:
            if r["memory_type"] == "preferred_genre":
                return find_genre(r["content"])
        return None
