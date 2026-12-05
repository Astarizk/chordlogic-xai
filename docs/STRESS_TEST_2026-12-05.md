# FretBot stress test, 2026-12-05

This is defense material only. The paper does not change.

What was tested: version 2 (CHORDLOGIC_V2=1) on the real fine-tuned model on Jay's PC. The model is the Llama 3.2 3B base with the Run 3 LoRA adapter, run in llama.cpp on its own port 8091. Nothing ran on Colab.

What was not changed:
- the model;
- the prompts;
- model_code/;
- the evaluated version (CHORDLOGIC_V2=0).

All fixes are app rules in version 2, and each one has tests. The full suite passes: 1470 passed, 1 skipped.

What was asked:
- **104 hard questions (128 turns).** These cover next chord, progressions, explanations, typos and slang, Taglish, two asks in one message, follow-up chains, theory traps, songs, and prompt tricks.
- **A sweep of all 60 chords:**
  - "Show me X", "How to play X", "What key is X in?" and "Is X a hard chord?" (rules, 240 checks);
  - "What comes after X?" (rules, 60 checks);
  - on the model, 300 turns: "What comes after X?", then "why that one?", then "what's next?"; and "Give me a progression with X", then "make it easier".

Files are in `server/tests/stress/`:
- the runner: `stress_2026-12-05.py`;
- the checks and the per-chord table: `check_2026-12-05.py`;
- the before/after numbers: `metrics_2026-12-05.py`;
- the raw answers: `results/*.jsonl`;
- every answer as text: `results/read_me.txt`.

## Before / after numbers (128 question turns)

| measure | version 2, before the fixes | version 2, after the fixes |
|---|---|---|
| right kind of answer (route) | 110/128 (85.9%) | 128/128 (100%) |
| Safe Default shown | 11/128 (8.6%) | 4/128 (3.1%) |
| answers with an automatic-check problem | 1/128 | 1/128 (C F# keeps the chromatic F#, see M5) |
| median seconds (model answers) | 4.0 | 3.9 |

The automatic checks are:
- chords outside the 60;
- chords outside the key;
- numerals checked against Music21;
- non-English text;
- song or artist words.

What answered the questions after the fixes: the model answered 80 of 128 turns. The rules alone answered the other 48: lookups, key and level asks, numeral facts, scope replies and English-only replies.

Model sweep, 300 turns: Safe Default went from 44 before the fixes to 23 after them. That count is the full sweep, with the failed items asked again on the fixed code.

Rule checks: all 300 pass. Before the fixes, all 60 key asks and all 60 hard asks failed (see H6).

## Holes found, ranked by severity

Severity: 1 = wrong music fact, 2 = wrong route or ignored question, 3 = Safe Default too often, 4 = vague or weak.

| # | sev | question | what came back (before) | cause | status |
|---|---|---|---|---|---|
| H1 | 1 | What is the parallel minor of D major? | "The parallel minor of D major is G." | rules sent it to the model | fixed (theory code: D minor) |
| H2 | 1 | Why is Bb in C major? | "Bb … it is the tonic (home chord)"; "open shape Bb" | model | fixed (fixed text from the theory code) |
| H3 | 1 | Explain why Bm is the V of G | explained Bm–G in B minor; the wrong claim was not corrected | rules | fixed ("Not quite: Bm is the iii … the V is D") |
| H4 | 1 | What comes after G# C# D#? | "a good next chord is Eb" (D# again) and key "Ab major" | rules | fixed (same-chord check; the key keeps the sharp spelling) |
| H5 | 1 | Answers that named shapes | "the open shapes C# and G#" (they are barre chords) | model | fixed (the wrong sentence is dropped) |
| H6 | 2 | What key is Bm in? / Is Bm a hard chord? (all 60 chords) | only the chord shape | rules | fixed (keys and level from the code) |
| H7 | 2 | Explain I V vi IV in E / Explain ii V I in Bb | "outside what I can help with" | rules | fixed |
| H8 | 2 | What is the V of Eb? / Which chord is the IV of F#? / What is the bVII in D? | the shape of Eb, or a D-major explanation | rules | fixed (numeral facts, no model) |
| H9 | 2 | what is the second chord? / change the third chord / show me how to play it (after a progression) | "I don't know 'second chord'" | rules | fixed |
| H10 | 2 | Explain the circle of fifths / How do I modulate from C to G? / capo / secondary dominant | out of scope, or a C–G explanation | rules | fixed (short fixed answers) |
| H11 | 2 | GIVE ME A PROGRESSION IN E MINOR / show me a g chrod / gimme dat sad vibe chords bro / Am I playing it right? | wrong route ("A in E minor", "can't read that chord") | rules | fixed (all caps, typos, slang mood, "Am I") |
| H12 | 2 | Show me C and give me a progression in D | explained C in D major | rules | fixed (gives the D progression and offers C) |
| H13 | 2 | Give me the chords of Let It Be / Write me lyrics / Who invented the guitar? | invented song chords; a made-up history | rules | fixed (honest fixed replies) |
| H14 | 2 | Anong chord ang madali? / other languages | non-English answers | rules | fixed (English-only reply) |
| H15 | 2 | why that one? (after "What comes after E?") | re-explained the whole progression | rules | fixed ("I picked A after E because A is the IV chord …") |
| H16 | 2 | Give me a jazz / blues progression | the style was silently ignored | rules | fixed (says so; blues names I, IV and V) |
| H17 | 2 | Give me a 2 / 20 chord progression | a 4 or 7 chord answer, no word about it | rules | fixed (a note says why) |
| H18 | 2 | Give me a beginner progression with barre chords | open chords only | rules | fixed |
| H19 | 3 | make it easier / make it sadder | Safe Default most of the time (the model kept writing F, Bm or Gm) | rules too strict | fixed (barre chords left out when 3 open chords remain) |
| H20 | 3 | What comes after E / Em / Am? | Safe Default: "Next, find D, the V chord" in E major made the whole answer fail | rules too strict | fixed (only that sentence is dropped) |
| H21 | 3 | What comes after Am7 / Fmaj7 / Gmaj7 / Bbmaj7? | the Safe Default was the home chord again (Am7 → Am) | rules | fixed (the Safe Default is now the V chord) |
| H22 | 2 | A long message with 3 questions (sore fingers, what to learn, strumming) | answers only the chord part (G – C) | rules | not fixed (one ask per message) |
| H23 | 3 | What comes after C# / D# / G# / A# / A#m / D#7 / G#7 / A#7? | Safe Default every time | model (see M1) | not fixed |

## Model-quality holes (not fixed by rules)

| # | what the model does | example | recommendation |
|---|---|---|---|
| M1 | In sharp-named keys it predicts a common open chord that is not in the key. The Music21 check rejects it and the Safe Default is shown. | C# major → "B"; G# major → "E"; A# minor → "B" (logged as model_chord in the report) | Add training examples in C#, D#, G# and A# spellings. For the app, a later rule could ask in the flat spelling (Db, Eb, Ab, Bb) and spell the answer back. |
| M2 | After a seventh chord it often repeats the same chord. | Am7 → "Am7", Fmaj7 → "Fmaj7" | The rules now catch it and play the V chord. More varied next-chord training data would help. |
| M3 | It adds "Next, find X" sentences about chords that are not in the progression, sometimes with a wrong numeral. | E major: "Next, find D, the V chord" (B is the V) | The guard catches it and drops the sentence. Training answers without these sentences would help. |
| M4 | Its mood words are vague or wrong. | "the dark chord G"; "wistful" for a bright I–IV | Low risk, because the words come from the facts list. Leave it. |
| M5 | It gave one wrong job that the checker did not catch. | C F#: "F#, with the same job as C: the tonic" (first run) | A checker rule for "same job as X" sentences (not done; it did not happen again in the rerun). |
| M6 | It does not follow length or "different chords" well. | "make it easier" gives 2 different chords; "Give me a progression with A7" gives D–A7–A | The rules reject and retry. More 3-chord to 8-chord training examples. |
| M7 | Its practice tips are sometimes odd. | "start with a pick, then with a finger"; "use a capo" for Bm | Low risk. The shape and barre checks drop the wrong ones. |

## The 60 chords

Lookup, how to play, key ask and hard ask are rules (no model). Next and progression are the real model. "(retest)" means the item failed on the first sweep and was asked again on the fixed code. The result shown is the retest. Every row that is not "ok" is a Safe Default: no wrong fact reached the user.

| chord | lookup | how to play | key ask | hard ask | next + follow-ups | progression + easier | model s |
|---|---|---|---|---|---|---|---|
| C | ok | ok | ok | ok | ok | ok | 22 |
| C# | ok | ok | ok | ok | safe default; next: safe default (retest) | ok | 19 |
| D | ok | ok | ok | ok | ok | ok | 18 |
| D# | ok | ok | ok | ok | safe default; next: safe default (retest) | ok | 18 |
| E | ok | ok | ok | ok | ok (retest) | ok (retest) | 18 |
| F | ok | ok | ok | ok | ok | ok | 18 |
| F# | ok | ok | ok | ok | ok | ok | 19 |
| G | ok | ok | ok | ok | ok | ok | 20 |
| G# | ok | ok | ok | ok | safe default; next: safe default (retest) | ok (retest) | 18 |
| A | ok | ok | ok | ok | ok | ok | 16 |
| A# | ok | ok | ok | ok | safe default; next: safe default (retest) | ok | 20 |
| B | ok | ok | ok | ok | ok | ok | 15 |
| Cm | ok | ok | ok | ok | ok | ok (retest) | 18 |
| C#m | ok | ok | ok | ok | ok | ok | 25 |
| Dm | ok | ok | ok | ok | ok | ok | 19 |
| D#m | ok | ok | ok | ok | ok | ok (retest) | 20 |
| Em | ok | ok | ok | ok | ok (retest) | ok | 19 |
| Fm | ok | ok | ok | ok | ok | ok | 19 |
| F#m | ok | ok | ok | ok | ok | ok | 22 |
| Gm | ok | ok | ok | ok | ok | ok | 19 |
| G#m | ok | ok | ok | ok | ok | ok | 18 |
| Am | ok | ok | ok | ok | ok (retest) | ok (retest) | 18 |
| A#m | ok | ok | ok | ok | safe default; next: safe default (retest) | easier: safe default (retest) | 25 |
| Bm | ok | ok | ok | ok | ok | ok (retest) | 20 |
| C7 | ok | ok | ok | ok | ok | easier: safe default (retest) | 21 |
| C#7 | ok | ok | ok | ok | ok | ok | 21 |
| D7 | ok | ok | ok | ok | ok | ok | 20 |
| D#7 | ok | ok | ok | ok | safe default; next: safe default (retest) | ok (retest) | 19 |
| E7 | ok | ok | ok | ok | ok | ok | 20 |
| F7 | ok | ok | ok | ok | ok | ok | 27 |
| F#7 | ok | ok | ok | ok | ok | ok | 21 |
| G7 | ok | ok | ok | ok | ok | ok | 24 |
| G#7 | ok | ok | ok | ok | next: safe default (retest) | ok (retest) | 18 |
| A7 | ok | ok | ok | ok | ok | ok (retest) | 19 |
| A#7 | ok | ok | ok | ok | safe default; next: safe default (retest) | ok | 17 |
| B7 | ok | ok | ok | ok | ok | ok | 21 |
| Am7 | ok | ok | ok | ok | safe default (retest) | ok | 18 |
| Dm7 | ok | ok | ok | ok | ok | ok | 19 |
| Em7 | ok | ok | ok | ok | ok | ok (retest) | 24 |
| Bm7 | ok | ok | ok | ok | safe default (retest) | ok (retest) | 18 |
| Gm7 | ok | ok | ok | ok | ok | ok | 22 |
| Cm7 | ok | ok | ok | ok | safe default (retest) | ok (retest) | 18 |
| F#m7 | ok | ok | ok | ok | ok | ok | 22 |
| C#m7 | ok | ok | ok | ok | ok | ok | 20 |
| Cmaj7 | ok | ok | ok | ok | ok | ok | 24 |
| Dmaj7 | ok | ok | ok | ok | ok | ok | 21 |
| Fmaj7 | ok | ok | ok | ok | safe default (retest) | ok | 22 |
| Gmaj7 | ok | ok | ok | ok | safe default (retest) | ok | 18 |
| Amaj7 | ok | ok | ok | ok | ok | ok (retest) | 26 |
| Emaj7 | ok | ok | ok | ok | ok | ok | 22 |
| Bbmaj7 | ok | ok | ok | ok | safe default (retest) | ok | 19 |
| Ebmaj7 | ok | ok | ok | ok | ok | ok | 20 |
| C/E | ok | ok | ok | ok | ok | ok | 22 |
| C/G | ok | ok | ok | ok | ok | ok (retest) | 24 |
| D/F# | ok | ok | ok | ok | ok | ok | 22 |
| G/B | ok | ok | ok | ok | ok | ok | 21 |
| G/D | ok | ok | ok | ok | ok | ok | 19 |
| F/C | ok | ok | ok | ok | ok | ok | 22 |
| Am/C | ok | ok | ok | ok | ok | ok | 17 |
| Em/B | ok | ok | ok | ok | ok | ok (retest) | 21 |

How to run it again (server folder): `.venv\Scripts\python tests\stress\stress_2026-12-05.py questions_after`, then `check_2026-12-05.py` and `metrics_2026-12-05.py`.
