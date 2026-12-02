"""The concept test: varied wordings of beginner concept questions through the running back end.

    python concept_test.py results.jsonl

Each question should be read as the expected glossary term and answered from the glossary, with no model call. Start
FretBot with start_fretbot.cmd -Mode real first (in the repository root).
"""

import json
import statistics
import sys
import time
import urllib.request

URL = "http://localhost:8000/api/generate"
PAUSE_SECONDS = 3.2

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
            time.sleep(PAUSE_SECONDS)  # answers are instant, so stay under the back end's 20 requests a minute
            d = ask(message, session if follow else None)
            session = d["session_id"]
            report = d["validation_report"]
            row = {"message": message, "expected": expected, "intent": d["intent"], "concept": report.get("concept"),
                   "source": report.get("source"), "status": d["status"], "model": d["model"],
                   "seconds": round(d["timings_ms"]["total"] / 1000, 3), "answer": d["explanation"]}
            rows.append(row)
            out.write(json.dumps(row, ensure_ascii=False) + "\n")
            out.flush()
            print(f"{row['seconds']:6.3f}s {row['source']} {row['concept']} {message[:50]}", flush=True)
    routed = sum(expected in (r["concept"] or []) for r, (_, expected, _) in zip(rows, QUESTIONS))
    glossary = sum(r["source"] == "glossary" and r["model"] == "none" for r in rows)
    times = [r["seconds"] for r in rows]
    print(f"\n{len(rows)} questions | read as the expected term: {routed} | answered from the glossary: {glossary}")
    print(f"seconds: mean {statistics.mean(times):.3f}, max {max(times):.3f}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "concept_test_results.jsonl")
