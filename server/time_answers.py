r"""Times FretBot's answers so we can compare before and after a speed change.

Start FretBot first (start_fretbot.cmd in the repository root). Then, in another terminal, run from the server folder:
    .venv\Scripts\python time_answers.py
It asks the same questions 3 times each and prints the seconds per answer.
It also reads the llama.cpp log and prints how fast the model writes (tokens per second).
"""

import json
import re
import statistics
import sys
import time
import urllib.request
from pathlib import Path

URL = "http://localhost:8000/api/generate"
QUESTIONS = [
    "Show me a G chord",
    "Give me a beginner chord progression in G major",
    "Explain G D Em C in G major",
    "What comes after G D Em?",
]
ROUNDS = 3
LOG = Path(__file__).resolve().parent / "data" / "llama-server.log"


def ask(text):
    body = json.dumps({"user_prompt": text}).encode("utf-8")
    req = urllib.request.Request(URL, data=body, headers={"Content-Type": "application/json"})
    start = time.perf_counter()
    with urllib.request.urlopen(req, timeout=600) as r:
        answer = json.loads(r.read().decode("utf-8"))
    return time.perf_counter() - start, answer


def main():
    log_start = LOG.stat().st_size if LOG.exists() else 0
    rows = []
    for q in QUESTIONS:
        times = []
        for _ in range(ROUNDS):
            seconds, answer = ask(q)
            times.append(seconds)
            print(f"{seconds:6.2f} s  status={answer.get('status')}  retries={answer.get('retry_count')}  {q}")
            time.sleep(4)  # stay under the rate limit
        rows.append((q, statistics.median(times)))

    print("\nMedian seconds per question")
    for q, t in rows:
        print(f"  {t:6.2f} s  {q}")
    print(f"  Average of medians: {statistics.mean(t for _, t in rows):.2f} s")

    if LOG.exists():
        with open(LOG, encoding="utf-8", errors="replace") as f:
            f.seek(log_start)
            text = f.read()
        # Log lines look like "... | task 24 |        eval time =  3805.29 ms /  119 tokens (..., 31.01 tokens per second)"
        gen = [float(x) for x in re.findall(r"\|\s+eval time =.*?([\d.]+) tokens per second", text)]
        # Skip prompts of 1 token: those were already in the cache, so their speed means nothing.
        prompt = [float(x) for n, x in re.findall(r"prompt eval time =.*?/\s*(\d+) tokens.*?([\d.]+) tokens per second",
                                                  text) if int(n) > 1]
        if gen:
            print(f"\nModel writing speed: {statistics.median(gen):.1f} tokens/s (median of {len(gen)} calls)")
        if prompt:
            print(f"Prompt reading speed: {statistics.median(prompt):.1f} tokens/s (median of {len(prompt)} calls)")


if __name__ == "__main__":
    sys.exit(main())
