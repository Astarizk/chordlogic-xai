# FretBot live spot checks, 2026-11-07

These are developer spot checks: a few messages typed to the running app to see how it behaves. They are **not evaluation
results**, and they are not part of Table 4.5 or any other measured result in the paper. Most questions were asked only
once, so the counts and times are too small to generalize from.

All files came from POST /api/generate on the real model: Llama 3.2 3B with the Run 3 LoRA adapter (SHA-256 starts
0e82b706) in 4-bit on an RTX 3050 6 GB laptop GPU.

| File | Commit | What it holds |
|---|---|---|
| `live_round1_be7623d.json` | be7623d | 23 answers: first check of the beginner phrases, new-key follow-ups, quotes and "Did you mean" |
| `live_round2_f744685.json` | f744685 | 28 answers: the same messages again, plus two more cases, after the review fixes |
| `live_round3_f744685.json` | f744685 | 21 answers: a second list of messages, which found the long-quote and "chrod" misses |
| `live_round4_fixes.json` | 757d1bc | 33 answers: the long quote, misspellings, cadence, easy F, plain chords, mood, and a regression pass |
| `live_round4_safe_default.json` | 757d1bc | 10 answers: "give me a progression in X": G major 3 times, then C, G, D, A and E major, A minor and E minor |

Each entry has the question (`q`), the time in seconds (`sec`), the route (`intent`), the key, the status, the retry count,
the chords (`prog`), any buttons (`suggestions`) and the full answer (`text`). Round 4 also has the model's original chords
(`plain`), the mood report (`mood`), the chord check report (`prog_report`) and whether the Safe Default was used (`safe`).

**Times:** the fixed replies in round 1 show about 2 seconds, probably a delay from the test script connecting through
`localhost`. A direct request took 0.02 seconds, and later rounds used 127.0.0.1. Model times in round 1 include that delay.

**Known problems in round 4:** a request for seventh chords got plain chords and a false claim that they were sevenths; one
E minor answer falsely said every chord was a barre chord; and plain chords turned the open B7 into the barre chord B.
