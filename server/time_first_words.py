r"""Times the stream endpoint: how long until the first draft words appear, and until the checked answer.

Start FretBot first (start_fretbot.cmd). Then, in another terminal, run from the server folder:
    .venv\Scripts\python time_first_words.py
"""

import json
import statistics
import sys
import time
import urllib.request

URL = "http://localhost:8000/api/generate/stream"
QUESTIONS = ["Explain G D Em C in G major", "Give me a beginner chord progression in G major"]
ROUNDS = 3


def ask(text):
    body = json.dumps({"user_prompt": text}).encode("utf-8")
    req = urllib.request.Request(URL, data=body, headers={"Content-Type": "application/json"})
    start = time.perf_counter()
    first = None
    with urllib.request.urlopen(req, timeout=600) as r:
        for line in r:
            event = json.loads(line)
            if event["type"] == "draft" and first is None:
                first = time.perf_counter() - start
            if event["type"] in ("final", "error"):
                return first, time.perf_counter() - start, event.get("answer", {})
    return first, time.perf_counter() - start, {}


def main():
    for q in QUESTIONS:
        firsts, totals = [], []
        for _ in range(ROUNDS):
            first, total, answer = ask(q)
            totals.append(total)
            if first is not None:
                firsts.append(first)
            shown = f"{first:5.2f} s" if first is not None else "  none "
            print(f"first words {shown}  checked answer {total:5.2f} s  status={answer.get('status')}  "
                  f"retries={answer.get('retry_count')}  {q}")
            time.sleep(4)  # stay under the rate limit
        if firsts:
            print(f"  median: first words {statistics.median(firsts):.2f} s, checked answer {statistics.median(totals):.2f} s")


if __name__ == "__main__":
    sys.exit(main())
