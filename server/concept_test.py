"""The concept test: varied wordings of beginner concept questions through the running back end and the real model.

    python concept_test.py results.jsonl

It reports how often the model's answer passed the checks on the first try, how often the glossary definition was
shown, and the times. Start the back end with start_real_model.cmd first. The answers are sampled, so they vary.
"""

import json
import statistics
import sys
import urllib.request

URL = "http://localhost:8000/api/generate"

# (message, expected glossary id); a message with "follow" continues the conversation of the message before it
QUESTIONS = [
    ("what is the home chord", "home", None),
    ('I want to specifically asked what the "Home Chord"', "home", None),
    ('what specifically is the meaning of the "Home Chord". What does it do?', "home", None),
    ("what does it do?", "home", "follow"),
    ("What is the tonic?", "home", None),
    ("what does tonic mean", "home", None),
    ("What is the dominant?", "dominant", None),
    ("can you explain the dominant chord to me", "dominant", None),
    ("what is the dominant in G major?", "dominant", None),
    ("What does subdominant mean?", "subdominant", None),
    ("what's the subdominant", "subdominant", None),
    ("What is a key?", "key", None),
    ("what does key mean in music", "key", None),
    ("what is a scale", "scale", None),
    ("I don't understand scales", "scale", None),
    ("What is an open chord?", "open", None),
    ("what does open chord mean", "open", None),
    ("What is a barre chord?", "barre", None),
    ("explain barre chords simply", "barre", None),
    ("what is a capo", "capo", None),
    ("What does a capo do?", "capo", None),
    ("What is a chord progression?", "progression", None),
    ("what does progression mean", "progression", None),
    ("What are Roman numerals?", "numerals", None),
    ("why are there numbers in the chords, what do the numerals mean", "numerals", None),
    ("What is the relative minor?", "relative", None),
    ("What is a seventh chord?", "seventh", None),
    ("what is a slash chord", "slash", None),
    ("What is the difference between major and minor chords?", "major_minor", None),
    ("What is a chord?", "chord", None),
    ("What is tension in music?", "tension", None),
]


def ask(message, session=None):
    body = {"user_prompt": message}
    if session:
        body["session_id"] = session
    request = urllib.request.Request(URL, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=300) as response:
        return json.load(response)


def main(path):
    rows, session = [], None
    with open(path, "w", encoding="utf-8") as out:
        for message, expected, follow in QUESTIONS:
            d = ask(message, session if follow else None)
            session = d["session_id"]
            report = d["validation_report"].get("explanation", {})
            row = {"message": message, "expected": expected, "intent": d["intent"],
                   "concept": d["validation_report"].get("concept"), "status": d["status"], "model": d["model"],
                   "tries": report.get("model_tries"), "source": report.get("source"), "rejected": report.get("rejected"),
                   "seconds": round(d["timings_ms"]["total"] / 1000, 1), "answer": d["explanation"]}
            rows.append(row)
            out.write(json.dumps(row, ensure_ascii=False) + "\n")
            out.flush()
            print(f"{row['seconds']:6.1f}s {row['status']:12} tries={row['tries']} {message[:50]}", flush=True)
    model = [r for r in rows if r["intent"] == "concept"]
    routed = sum(expected in (r["concept"] or []) for r, (_, expected, _) in zip(rows, QUESTIONS))
    first = sum(r["tries"] == 1 and r["status"] == "ok" for r in model)
    fallback = sum(r["status"] == "safe_default" for r in model)
    times = [r["seconds"] for r in model]
    print(f"\n{len(rows)} questions | read as the expected term: {routed} | concept route: {len(model)}")
    print(f"first-try pass: {first} ({100 * first / len(model):.0f}%) | glossary shown: {fallback} "
          f"({100 * fallback / len(model):.0f}%)")
    print(f"seconds: mean {statistics.mean(times):.1f}, median {statistics.median(times):.1f}, max {max(times):.1f}, "
          f"over 60 s: {sum(t > 60 for t in times)}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "concept_test_results.jsonl")
