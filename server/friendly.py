"""The words around the model's answer, written by the program for a beginner.

The model's explanation keeps the wording of its training answers, and it is checked by the guardrail. This module
adds what a tutor would say around it, built only from fixed texts and the computed theory facts, so it is correct by
construction:
  acknowledge()     a short reply to what the learner said ("Got it, you're new to this, so I'll keep it simple.")
  concept_answer()  plain answers to "What is an A minor?", "What does 'relative to home' mean?" and the like
  summary()         one plain sentence about the progression ("In short: Am is home, F and G add color, ...")
  numerals_note()   what the Roman numerals in brackets mean (once per session)
  next_step()       one suggestion of what to ask or play next
  compose()         the chat text of one answer, from these parts and the model's checked explanation
"""

import re

import settings  # noqa: F401  (puts model_code/ on the import path first)

import guitar_chords as gc
import theory_facts as tf

GLOSSARY = {
    "home": "Every key has a home chord (musicians call it the tonic). It's the chord where the music feels finished "
            "and at rest, like coming home. \"Its place relative to home\" just means how a chord feels compared with "
            "that home chord: at rest (home), wandering away, tense (wanting to go back), or adding color.",
    "tension": "Some chords sound like a question that wants an answer. That's tension. The V chord (or V7) is the "
               "strongest one: it pulls your ear back to the home chord, and playing home next feels like a relief.",
    "away": "A chord that \"moves away from home\" (like the IV chord) takes the music on a short trip. It isn't tense; "
            "it just feels like you've stepped out of the house for a while.",
    "color": "\"Color\" chords (like vi, iii or VII) change the mood without pulling hard in any direction. The vi chord "
             "is called the relative minor: a softer, sadder partner of the home chord.",
    "outside": "A chord from \"outside the key\" uses a note that isn't in the key's scale. It isn't wrong; it adds a "
               "surprise or a special color.",
    "numerals": "The Roman numerals (I, IV, V, vi and so on) number the chords by the step of the scale they start on, "
                "counting from home. Capital letters are major chords, small letters are minor chords. In C major, "
                "I = C, IV = F, V = G and vi = Am. The same numbers work in every key, which is why musicians use them.",
    "progression": "A chord progression is simply a list of chords played one after another, usually on repeat, like "
                   "C – G – Am – F. Most songs are built from one or two progressions.",
    "key": "A key is a family of chords that sound like they belong together, built around one home chord. For "
           "example, the key of A minor is the family whose home chord is Am.",
    "major_minor": "Major chords sound bright and happy; minor chords sound softer and a little sad. The difference is "
                   "one note: the middle note of a minor chord is one fret lower than in the major chord.",
    "chord": "A chord is three or more notes played at the same time. On guitar you hold down some strings with your "
             "fingers and strum, and the notes ring together.",
    "barre": "A barre chord is one where a single finger (usually your index finger) presses several strings at once "
             "across one fret. They take practice, so most beginners start with open chords.",
    "open": "An open chord lets some strings ring without being pressed. Open chords are the easiest place to start: "
            "Em, Am, C, G and D are all open chords.",
    "seventh": "A seventh chord (like G7 or E7) adds one more note to a normal chord. It sounds a bit bluesy or tense, "
               "and it usually wants to move on to the next chord.",
    "scale": "A scale is the set of notes a key uses, played in order. The chords of a key are built from those notes.",
}
GROUP_PHRASE = {"home": ("is home", "are home"), "away": ("moves away from home", "move away from home"),
                "color": ("adds color", "add color"), "outside": ("comes from outside the key", "come from outside the key")}
QUALITY_SOUND = {"": "Major chords sound bright and happy.", "m": "Minor chords sound softer and a little sad.",
                 "7": "It's a seventh chord: it sounds a bit bluesy and wants to move on.",
                 "m7": "It's a minor seventh chord: soft and smooth.",
                 "maj7": "It's a major seventh chord: dreamy and gentle."}
QUALITY_NAME = {"": "major", "m": "minor", "7": "dominant 7th", "m7": "minor 7th", "maj7": "major 7th"}


def _join(items):
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def chord_name(chord):
    root, q, bass = tf.CHORD_PARTS_RE.match(chord).groups()
    return f"{root} {QUALITY_NAME[q or '']}" + (f" with {bass} in the bass" if bass else "")


def chord_notes(chord):
    root, q, bass = tf.CHORD_PARTS_RE.match(chord).groups()
    spell = tf.FLAT_SPELLING if "b" in root else tf.SHARP_SPELLING
    notes = [root] + [spell[(tf.PITCH_CLASS[root] + i) % 12] for i in tf.INTERVALS[q or ""][1:]]
    return notes + ([bass] if bass and bass not in notes else [])


def how_to_play(chord):
    s = gc.shape(chord)
    strings = " ".join("x" if f < 0 else str(f) for f in s["frets"])
    where = "an open chord" if s["type"] == "open" else f"a barre chord, with the barre at fret {s['base_fret']}"
    return f"On guitar it's {where}. Strings from low E to high E: {strings} (x = don't play, 0 = open string)."


# ---- the parts ---------------------------------------------------------------------------------------------

def acknowledge(saved, text):
    """saved: the memory records written for this message (memory.learner_statements)."""
    parts = []
    for r in saved:
        kind, content = r["memory_type"], r["content"]
        if kind == "learner_profile" and "beginner" in content:
            parts.append("Got it, you're new to this, so I'll keep it simple.")
        elif kind == "known_chords":
            parts.append(f"Nice, you already know {content.removeprefix('The learner knows ').rstrip('.')}.")
        elif kind == "preferred_genre":
            parts.append(f"{content.removeprefix('The learner prefers ').rstrip('.').capitalize()}, great choice.")
        elif kind == "correction":
            parts.append("Thanks for telling me, I've noted what you find hard.")
        elif kind == "current_goal":
            parts.append("Noted, I'll keep your goal in mind.")
    if not parts and re.search(r"\b(?:don'?t|do not) (?:know|understand|get)\b|confus|lost\b", text, re.I):
        parts.append("No worries, let me put it more simply.")
    return " ".join(dict.fromkeys(parts))


def concept_answer(req, include_subject=True):
    """The plain answers for the chord and the terms the message asks about (empty if none)."""
    out = []
    if req.subject and include_subject:
        c = req.subject
        q = tf.CHORD_PARTS_RE.match(c).group(2) or ""
        text = (f"{c} ({chord_name(c)}) is a chord: the notes {_join(chord_notes(c))} played together. "
                f"{QUALITY_SOUND[q]} {how_to_play(c)}")
        if req.subject_key:
            family = [x for x in dict.fromkeys(tf.key_chord_names(req.subject_key, tf.KEY_CHORDS)) if gc.shape(x)][:6]
            text += (f"\n\"{req.subject_key[0].upper() + req.subject_key[1:]}\" is also the name of a key: a family of "
                     f"chords that sound good together with {c} as home, such as {_join(family)}.")
        out.append(text)
    for cid in req.concepts:
        if cid == "major_minor" and req.subject:
            continue  # the chord answer already says how it sounds
        out.append(GLOSSARY[cid])
    return "\n\n".join(out)


def summary(prog, key):
    """'In short: Am is home, F and G add color, and E7 pulls you back to Am.' from the rule engine's chord jobs."""
    groups = {}
    for c in dict.fromkeys(prog):
        groups.setdefault(tf.role(c, key)[3], []).append(c)
    home = groups.get("home") or [tf.key_chord_names(key, tf.KEY_CHORDS)[0]]
    parts = []
    for g in ("home", "away", "color", "outside"):
        if groups.get(g):
            parts.append(f"{_join(groups[g])} {GROUP_PHRASE[g][len(groups[g]) > 1]}")
    if groups.get("tension"):
        verb = "pulls" if len(groups["tension"]) == 1 else "pull"
        parts.append(f"{_join(groups['tension'])} {verb} you back to {home[0]}")
    if not groups.get("home"):
        parts.insert(0, f"home in {key} is {home[0]} (it isn't in this progression)")
    return "In short: " + (_join(parts) if len(parts) > 1 else parts[0]) + "."


def numerals_note():
    return ("(These Roman numerals count each chord's step from home: capital letters are major chords, small letters "
            "are minor chords. Ask \"What are Roman numerals?\" for more.)")


def direct_answer(req, prog, key):
    """The one-line answer to a numeral or role question, from the rule engine ("In D major, V is A: ...")."""
    chord = None
    if req.explanation_type == "numeral" and req.numeral:
        chord = next((c for c in prog if tf.chord_numeral(c, key) == req.numeral), None)
    elif req.explanation_type == "role" and req.focus in prog:
        chord = req.focus
    if not chord:
        return ""
    num, _, job, group, _ = tf.role(chord, key)
    job = tf.strip_outside(job) if group == "outside" else job
    return f"In {key}, {chord} is the {num} chord: {job}."


def next_step(intent, prog, key, req):
    plain = [c for c in dict.fromkeys(prog) if "/" not in c]
    barres = [c for c in plain if gc.shape(c) and gc.shape(c)["type"] == "barre"]
    if intent in ("progression_generation", "progression_explanation"):
        if barres:
            return (f"Want to see {barres[0]} on the fretboard? It's the hardest one here. Or ask me what any one "
                    f"chord does.")
        return "Try it slowly, four strums per chord. Want me to explain any one chord in more detail?"
    if intent == "next_chord":
        return "Want to keep going? Ask \"What comes next?\" again."
    if intent in ("chord_lookup", "concept") and (req.subject or plain):
        c = req.subject or plain[0]
        q = tf.CHORD_PARTS_RE.match(c).group(2) or ""
        k = req.subject_key or f"{tf.CHORD_PARTS_RE.match(c).group(1)} {'minor' if q in ('m', 'm7') else 'major'}"
        return f"Want a simple progression that uses {c}? Ask \"Give me a progression in {k}\"."
    if intent == "concept":
        return "Want to see it in a real progression? Ask \"Explain C G Am F\"."
    return ""


# ---- one chat text ------------------------------------------------------------------------------------------

def compose(intent, out, req, saved, user_text, state):
    """The chat text of one answer. state: the session's active state (remembers if the numerals were explained)."""
    if intent == "learner_note":
        return out["text"]  # it already says what was noted
    blocks = [acknowledge(saved, user_text)]
    prog, nums, key = out.get("progression") or [], out.get("roman_numerals") or [], out.get("key")
    # "What does Em do here?" asks for Em's role, not what Em is; "What is an A minor?" asks what it is
    asks_what_it_is = intent == "concept" or bool(req.subject_key) or req.subject not in prog
    concepts = (concept_answer(req, include_subject=asks_what_it_is)
                if intent in ("concept", "progression_explanation", "progression_generation") else "")
    numerals_line = ""
    if nums:
        numerals_line = f"In numbers: {' – '.join(nums)}."
        if not state.get("numerals_explained") and "numerals" not in req.concepts:
            numerals_line += " " + numerals_note()
            state["numerals_explained"] = True
    if intent == "concept":
        blocks.append(concepts or out["text"])
    elif intent == "progression_generation":
        blocks += [concepts, f"Here's a simple progression in {key}: {' – '.join(prog)}.", numerals_line,
                   summary(prog, key), "More detail:\n" + out["explanation"] + out.get("note", "")]
        if out["status"] == "safe_default":
            blocks.append("(My first ideas didn't pass my music-theory checks, so this is a safe, well-known "
                          "progression.)")
    elif intent == "progression_explanation":
        blocks += [concepts, direct_answer(req, prog, key),
                   f"Here's what these chords do in {key}: {' – '.join(prog)}.", numerals_line,
                   summary(prog, key), "More detail:\n" + out["explanation"] + out.get("note", "")]
    else:
        blocks.append(out["text"])
    blocks.append(next_step(intent, prog, key or "", req))
    return "\n\n".join(b for b in blocks if b)
