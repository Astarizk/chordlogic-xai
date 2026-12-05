"""Automatic checks of the stress test answers (results/*.jsonl). Prints the problems it finds and writes
results/checks.md (the tables for docs/STRESS_TEST_2026-12-05.md) and results/read_me.txt (every answer in full, for a
person to read)."""

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent))

import chord_library  # noqa: E402
import guitar_chords as gc  # noqa: E402
import music21_guard as m21g  # noqa: E402
import theory_facts as tf  # noqa: E402
import tutor  # noqa: E402
from intent import has_non_latin  # noqa: E402

RES = HERE / "results"


def load(name):
    path = RES / f"{name}.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()] \
        if path.exists() else []


def label(a):
    """The gray label the front end shows (src/utils/modelStatus.js sourceLabel)."""
    if a.get("status") == "safe_default":
        return "Safe Default"
    if a.get("intent") in ("learner_note", "help", "out_of_scope"):
        return ""
    return "Chord dictionary" if a.get("model") == "none" else ""


def problems(a):
    """The automatic checks of one answer."""
    out = []
    text, prog, key = a.get("text") or "", a.get("progression") or [], a.get("key")
    if "http" in a:
        return [f"http {a['http']}"]
    bad = [c for c in prog if not chord_library.in_study(c)]
    bad += [c for c in tutor.outside_study(text) if c not in bad]
    if bad:
        out.append(f"outside the 60: {bad}")
    if key and prog and a["intent"] in ("progression_generation", "next_chord"):
        off = [c for c in prog if not tf.in_key(c, key)]
        if off:
            out.append(f"not in {key}: {off}")
    if key and prog and a.get("roman_numerals"):
        try:
            want = m21g.roman_numerals(prog, key)
            if want != a["roman_numerals"]:
                out.append(f"numerals {a['roman_numerals']} != music21 {want}")
        except Exception as e:  # noqa: BLE001
            out.append(f"numerals not checked: {e}")
    if has_non_latin(text):
        out.append("non-English letters")
    if tutor._OFF_TOPIC_RE.search(text):
        out.append(f"song/artist words: {tutor._OFF_TOPIC_RE.search(text).group(0)}")
    if a.get("status") == "safe_default":
        out.append("safe default")
    return out


def short(text, n=220):
    return " ".join((text or "").split())[:n]


def same(a, b):
    return chord_library.chord_sound(a) == chord_library.chord_sound(b)


def main():
    lines, read = [], []
    # ---- the hard questions
    # the questions were asked twice: before the fixes (questions) and after them (questions_after)
    before = {(r["id"], i): a for r in load("questions") for i, a in enumerate(r["turns"])}
    qs = load("questions_after") or load("questions")
    lines.append("## Hard questions: automatic checks (after the fixes; before the fixes in the last column)\n")
    lines.append("| id | ask | intent | label | status | s | auto-check problems | before the fixes |")
    lines.append("|---|---|---|---|---|---|---|---|")
    for item in qs:
        for i, a in enumerate(item["turns"]):
            p = problems(a)
            b = before.get((item["id"], i)) or {}
            was = f"{b.get('intent')} / {b.get('status')}" if b else ""
            lines.append(f"| {item['id']} | {a['ask'][:70]} | {a.get('intent')} | {label(a)} | {a.get('status')} | "
                         f"{a['seconds']} | {'; '.join(p)} | {was} |")
            read.append(f"=== {item['id']} | {a['ask']}\n[{a.get('intent')} | {a.get('status')} | key {a.get('key')} | "
                        f"{a.get('progression')} | {a.get('roman_numerals')} | {a['seconds']}s]\n{a.get('text')}\n")
    # ---- the 60-chord sweep
    rules = {r["id"]: r["turns"][0] for r in load("rules")}
    chords = {r["id"]: r["turns"] for r in load("chords")}
    retested = {r["id"]: r["turns"] for r in load("chords_retest")}
    chords.update(retested)  # a failed sweep item asked again on the fixed code
    lines.append("\n## The 60 chords\n")
    lines.append("| chord | lookup | how to play | key ask | hard ask | next + follow-ups | progression + easier | "
                 "model s |")
    lines.append("|---|---|---|---|---|---|---|---|")
    fails = []
    for x in chord_library.VOCABULARY:
        row, secs = [x], 0.0
        show, how = rules.get(f"show-{x}"), rules.get(f"howto-{x}")
        want = gc.shape(x)["frets"] if gc.shape(x) else None
        ok = show and show["intent"] == "chord_lookup" and show["displayChord"] == x and \
            show["shapes"].get(x) == want and label(show) == "Chord dictionary"
        row.append("ok" if ok else "FAIL")
        if not ok:
            fails.append((x, "lookup", show))
        ok = how and how["intent"] == "chord_lookup" and f"How to play {x}" in how["text"] and \
            how["shapes"].get(x) == want
        row.append("ok" if ok else "FAIL")
        if not ok:
            fails.append((x, "how to play", how))
        for kind, word in (("key", "key"), ("hard", "Level")):
            a = rules.get(f"{kind}-{x}")
            ok = a and a["intent"] == "chord_lookup" and word in a["text"].split("\n\n")[0] and a["model"] == "none"
            row.append("ok" if ok else "FAIL")
            if not ok:
                fails.append((x, f"{kind} ask", a))
        nxt = chords.get(f"next-{x}")
        if nxt:
            first, why, again = nxt
            secs += sum(t["seconds"] for t in nxt)
            new = (first.get("progression") or [None])[-1]
            why_says = bool(new) and new in (why.get("text") or "")
            again_extends = (again.get("progression") or [])[:len(first.get("progression") or [])] == \
                first.get("progression")
            issues = problems(first) + [f"why: {p}" for p in problems(why)] + [f"next: {p}" for p in problems(again)]
            if first["intent"] != "next_chord":
                issues.append(f"route {first['intent']}")
            if not why_says:
                issues.append(f"why-that-one does not name {new} ({why['intent']})")
            if again["intent"] != "next_chord" or not again_extends:
                issues.append(f"what's next did not follow on ({again['intent']} {again.get('progression')})")
            mark = " (retest)" if f"next-{x}" in retested else ""
            row.append(("ok" if not issues else "; ".join(issues)[:120]) + mark)
            if issues:
                fails.append((x, "next chain", nxt))
        else:
            row.append("not run")
        prg = chords.get(f"prog-{x}")
        if prg:
            first, easier = prg
            secs += sum(t["seconds"] for t in prg)
            issues = problems(first) + [f"easier: {p}" for p in problems(easier)]
            if first["intent"] not in ("progression_generation", "progression_explanation"):
                issues.append(f"route {first['intent']}")
            elif first["intent"] == "progression_generation" and not any(same(c, x) for c in first["progression"]):
                issues.append(f"{x} missing from {first['progression']}")
            if easier["progression"] and not tutor.all_open(easier["progression"]):
                issues.append(f"easier has barre chords {easier['progression']}")
            if easier.get("key") != first.get("key") and "moved from" not in (easier.get("text") or ""):
                issues.append("easier moved key without saying so")
            if easier["intent"] != "progression_generation":
                issues.append(f"easier route {easier['intent']}")
            mark = " (retest)" if f"prog-{x}" in retested else ""
            row.append(("ok" if not issues else "; ".join(issues)[:120]) + mark)
            if issues:
                fails.append((x, "progression chain", prg))
        else:
            row.append("not run")
        row.append(f"{secs:.0f}")
        lines.append("| " + " | ".join(row) + " |")
    for x, what, turns in fails:
        read.append(f"### FAIL {x} {what}")
        for a in (turns if isinstance(turns, list) else [turns]):
            if a:
                read.append(f"> {a['ask']}\n[{a.get('intent')} | {a.get('status')} | key {a.get('key')} | "
                            f"{a.get('progression')} | {a.get('roman_numerals')}]\n{a.get('text')}\n")
    for item in load("chords"):
        for a in item["turns"]:
            read.append(f"=== {item['id']} | {a['ask']}\n[{a.get('intent')} | {a.get('status')} | key {a.get('key')} | "
                        f"{a.get('progression')} | {a.get('roman_numerals')} | {a['seconds']}s]\n{a.get('text')}\n")
    (RES / "checks.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (RES / "read_me.txt").write_text("\n".join(read), encoding="utf-8")
    safe = sum(a.get("status") == "safe_default" for r in qs for a in r["turns"])
    print(f"{len(fails)} chord-sweep failures; {safe} Safe Defaults in {sum(len(r['turns']) for r in qs)} question "
          "turns; tables in results/checks.md")
    ids = sorted({f"{'next' if what == 'next chain' else 'prog'}-{x}" for x, what, _ in fails
                  if what in ("next chain", "progression chain")})
    (RES / "failed_ids.txt").write_text("\n".join(ids) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
