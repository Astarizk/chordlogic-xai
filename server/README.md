# ChordLogic-XAI back end

FastAPI server behind FretBot. It reads what the learner asks for, turns away messages that are not about guitar,
runs the fine-tuned model (Llama-3.2-3B-Instruct, 4-bit, with the team's Run 3 LoRA adapter) on the music questions,
checks every model answer with the symbolic guardrail (rule-based theory checker, Music21, the 93-chord guitar
dictionary, Pydantic), falls back to a rule-built Safe Default when a check keeps failing, and keeps session memory as
JSON Lines files. Chord lookups, greetings, statements and off-topic messages are written by the program, with no model
call.

`model_code/` holds 13 files copied unchanged from the research project's `MODEL/Training Code/`: the code that
produced the paper's results. `model_code/SHA256SUMS.txt` lists their hashes, and `tests/test_model_code.py` fails if
one changes. Do not edit them here; change them in the research project, copy them again and update the hash.
One file differs from the code of the paper's test runs: `guitar_chords.py` now gives F as the small beginner shape
(`xx3211`) first and keeps the full barre in `FULL_SHAPES`. Those tests score chord names, not fret patterns, and the
dictionary still has 93 names, 31 open and 62 barre.

## Run it

Three modes:

| Mode | What answers | Needs |
|---|---|---|
| `mock` (default of the back end) | A stand-in: valid chords of the key and the rule engine's explanation. Answers say `"model": "mock"` | Any computer with Python 3.12+ |
| `real` | The fine-tuned model (final: Run 3, 4-bit) | An NVIDIA GPU (4 GB+; tested on a GTX 1650), the adapter folder, the GPU packages |
| `llamacpp` | The same Run 3 adapter through llama.cpp (`llamacpp_engine.py`) | A PC without an NVIDIA GPU (the AMD RX 6600 desktop), the `ChordLogic-Local` folder, Ollama's `llama3.2:3b` |

### On Windows: one terminal

`start_fretbot.cmd` in the repository root starts the back end and the front end together, and Ctrl+C stops both
(and llama.cpp's server). See `../HOW_TO_RUN.md`.

```bash
start_fretbot.cmd               # picks real on an NVIDIA GPU, llamacpp on the others
start_fretbot.cmd -Mode real    # force a mode: llamacpp, real or mock
start_fretbot.cmd -Mode mock    # front-end work, any computer
```

In llamacpp and mock modes the first run makes `server/.venv` and installs `requirements.txt` by itself. The tests
need `requirements-dev.txt` (see "Tests" below).

### Mock mode on Linux or macOS

```bash
cd server
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
CHORDLOGIC_MODEL_MODE=mock .venv/bin/python -m uvicorn app:app --port 8000
```

The front end (`npm run dev` in the repository root) then runs at http://localhost:3000. The Vite dev server
forwards `/api` to port 8000.

### Real mode (the GPU server)

On a Windows laptop with an NVIDIA GPU (the demo laptop), follow `../HOW_TO_RUN.md` and double-click
`start_fretbot.cmd` (it picks real mode on an NVIDIA GPU). On a Linux host:

1. Copy the adapter folder `chordlogic_final_lora_best/` (126 MB, from the research project:
   `MODEL/Results/retrain_2026-11-02/`) to the server. It is not in git.
2. Install the GPU packages (Linux, NVIDIA driver 580 or newer):

   ```bash
   python3.13 -m venv .venv
   .venv/bin/pip install torch==2.14.1 --index-url https://download.pytorch.org/whl/cu130
   .venv/bin/pip install -r requirements-gpu.txt
   ```

3. Start it:

   ```bash
   CHORDLOGIC_MODEL_MODE=real CHORDLOGIC_ADAPTER_DIR=/path/to/chordlogic_final_lora_best \
   CHORDLOGIC_ALLOWED_ORIGINS=https://your-front-end.example \
   .venv/bin/python -m uvicorn app:app --host 0.0.0.0 --port 8000
   ```

   The first start downloads the base model (about 6.4 GB, public, no token). Loading takes about 20 seconds on a
   T4 after that.

All settings are environment variables; `.env.example` lists them with their defaults.

## API

### `GET /api/health`

This shows which model is answering. The front end's status bar reads it every 15 seconds.

```json
{ "ok": true, "model": "real", "model_ready": true, "fine_tuned": true,
  "base_model": "unsloth/Llama-3.2-3B-Instruct", "adapter": "chordlogic_final_lora_best",
  "adapter_sha256": "0e82b706a1d47d606eb85ddc8242318637cc51a9c57e4290c606fba7a22a32ce",
  "adapter_is_run3": true, "device": "NVIDIA GeForce GTX 1650" }
```

`adapter_is_run3` is true only when the loaded `adapter_model.safetensors` has the SHA-256 of Run 3's file (in the
research project: `MODEL/Results/retrain_2026-11-02/chordlogic_final_lora_best/`). In mock mode `fine_tuned` is
false and the adapter fields are null.

The status bar has three states:
- green "Fine-tuned model online": real mode with the Run 3 adapter;
- amber "Mock mode" or "the adapter is NOT Run 3";
- red "Back end offline".

Each FretBot reply also says what produced it: the fine-tuned model, a Safe Default, mock, or the chord dictionary.

### `POST /api/generate`

The paper's main endpoint (Chapter III, "System Architecture and Deployment").

Request (`schemas.GenerateRequest`; unknown fields are rejected):

| Field | Type | Notes |
|---|---|---|
| `user_prompt` | string, 1–500 characters | required |
| `session_id` | string (UUID 4) | leave out on the first message; send back the one the answer returns |
| `key` | `"G major"`, `"F# minor"`, … | optional; wins over the key in the text |
| `genre` | `pop`, `rock`, `country` | optional |
| `difficulty` | `beginner` | optional (the only level) |
| `task_type` | an intent name (below) | optional; skips the intent rules |

Response (`schemas.GenerateResponse`, validated before it is sent):

| Field | Meaning |
|---|---|
| `status` | `ok`, or `safe_default` when the program had to write part of the answer |
| `intent` | `chord_lookup`, `progression_generation`, `progression_explanation`, `next_chord`, `concept`, `learner_note`, `help`, `out_of_scope` |
| `key`, `genre`, `difficulty` | what the answer used |
| `progression`, `roman_numerals` | the chords and their numerals in the key (Music21-checked) |
| `explanation` | the checked explanation |
| `chord_shapes` | for every chord shown: `name`, `frets` (low E → high E, -1 = not played), `base_fret`, `type`, `form`, `barres`, and its level: `level` (1, 2 or 3), `level_label`, `level_why` |
| `chord_level` | the level of the whole answer, set by its hardest chord: `level`, `label`, `chords` (each chord's level), `by_level`, `hardest`; `null` when the answer has no chords. See "Chord levels" below |
| `validation_report` | what was checked, what was rejected and why, the key's source, any model error |
| `retry_count`, `safe_default_triggered` | the guardrail's work on this answer |
| `memory_used` | whether session memory shaped the answer |
| `session_id` | the conversation's id |
| `model` | `real`, `mock`, or `none` (no model call: dictionary or fixed text) |
| `text`, `displayChord`, `relatedChords` | what FretBot shows (the front end reads these) |
| `suggestions` | questions to show as buttons when FretBot was not sure what was meant; otherwise empty |
| `timings_ms` | `total`, `model`, `memory_read`, `memory_write` (paper Table 4.8) |

Errors: `400` invalid input (only the field names are returned), `429` more than 20 requests a minute from one
session or address, `503` the model is still loading.

### `GET /api/session/{session_id}` and `DELETE /api/session/{session_id}`

These return or delete that session's memory records. After the user study, delete every session (Data Privacy Act
of 2012): remove the files in `CHORDLOGIC_SESSION_DIR`.

## What each intent does

| Intent | Example | How it is answered |
|---|---|---|
| `chord_lookup` | "Show me a C chord" | fixed text from the guitar dictionary; no model. F shows the small beginner shape first |
| `progression_generation` | "Give me a progression in G major" | `app_pipeline.answer_questions`, the two-step pipeline the paper's Table 4.5 measures (74.4% first-attempt compliance) |
| `progression_generation` with named chords | "Give me a progression with D and E" | `tutor.generate_around`: the same checks plus "must use these chords", 3 tries, then a progression the program builds around them. Not the path Table 4.5 measures |
| `progression_explanation` | "Explain C G Am F", "Why does it sound sad?", "What does V mean in D major?" | the pipeline's explanation step: computed facts in the question, the checker, 3 tries, then the rule engine's explanation |
| `next_chord` | "What comes after C G Am?" | the Stage 1 next-chord question with the JSON written up to the chord (greedy, as in the next-chord test); Music21 and the dictionary check the chord |
| `concept` | "What does home mean?", "What does it do?" | the term's fixed answer from `glossary.py`: what it is and what it does; no model |
| `concept` about one chord | "What is a G chord?" | its notes, kind and shape from Music21 and the guitar dictionary; no model |
| `chord_lookup` of a group | "Show me examples of barre chords", "What are the easiest beginner chords?" | a list of shapes from the guitar dictionary; no model |
| `learner_note` | "I know G, C and D" | saved to session memory; a short fixed reply about what was noted; no model |
| `help` | "Hi", "Teach me", "I'm new", "What is a tritone?", "How do I tune my guitar?" | a fixed reply: the welcome, first steps, "I don't know that word yet" with related terms, or "I'm not sure what you mean. Did you mean:" with buttons (`suggestions`); no model |
| `out_of_scope` | "Who won the game?", "Make me a sandwich" | a fixed reply that says it is outside FretBot's scope, then gives example questions; no model |

The intent, key, genre and chords are read with rules (`intent.py`), never by the model.

**The scope check** (`intent.on_topic`) runs before any model call. A message is on topic if it names a dictionary
chord or a chord FretBot does not support, uses a guitar or music word, is a short follow-up ("What comes next?"), or
is only a key name. A key name with other words is not enough ("the best Pokemon in C major"). Limits: these are word
rules, so a chord-shaped word can pass ("vitamin D and vitamin E" reads as two chords) and a message in another
language without a chord name gets the scope reply.

**FretBot's personality** (`engine.TEACHER_PROMPT`): friendly, beginner-focused, stays on guitar, and says politely when
something is outside its scope. It is used only for the replies the model writes in words on these live routes. The
paper's Table 4.5 test runs `app_pipeline.model_writers` with the training prompt, so changing this prompt does not
touch that test or its result; it does mean the app's explanations must be measured with this prompt
(see "Teacher prompt" below).

**The opening and closing** (`tutor.opening`, `tutor.closing`): the chat text puts a short line written by the program
before and after the model's checked answer: a reaction to what was asked, and one concrete next step (which shapes to
start with, with a barre warning only when the dictionary says a chord is a barre). They use only computed facts, and a
pattern is named as popular only when its numerals match (`FAMOUS_PATTERNS`). The response's `explanation` field stays
the model's checked text alone; `text` is what the chat shows.

**The glossary** (`glossary.py`): a fixed answer for each term FretBot can explain, covering what it is and what it does,
with no model call. The model was not trained on these questions: a test of 31 wordings through the model with the
definition as its facts (2026-11-07) passed the checks first time 55% of the time, and about 10 of its 23 own answers
still held a wrong sentence, so the answers are fixed. `concept_test.py` runs those wordings through the running back end
and reports which term each was read as.

**Follow-ups** (`memory.add_turn`): the session keeps the last concept as well as the last progression, whichever came
last, so "What does it do?" gives that term's role.

**Follow-ups in a new key** (`intent.read_key_follow_up`, `tutor.concept_in_key`): "how about A major", "what about G",
"and in E minor" and "in D" follow the last answer. After a concept, the term is repeated for that key, with chords from
the theory code, numerals checked by Music21 and the scale from Music21; a term that does not change with the key says so.
After a progression, the model writes a new one in that key. After a chord, the new chord is shown.

**Quotes** (`intent.without_long_quotes`): quoted text of more than 5 words is ignored when reading a message, such as
FretBot's own answer pasted back. Shorter quotes stay, because they are usually the term asked about, and so does a quoted list of chords. Pasted text with no
quote marks is still read.

**Plain chords** (`tutor.plain_chords`): on the live route, the model's seventh chords become plain chords (Gmaj7 to G,
D7 to D, Em7 to Em) before the checks and the explanation, and neighbours that become the same chord are merged. The report
keeps what the model wrote (`plain_chords`). A learner who asks for sevenths, names chords or gives a progression keeps them.
The evaluated pipeline (`app_pipeline.py`) is unchanged, so the paper's results measured the model's own chords.

**Mood** (`intent.MOOD_WORDS`, `tutor.use_asked_mood`): on the progression route, a mood word replaces the model's sentence
about the overall mood with one sentence from the program. It compares the mood with the key's major or minor mode, says
"usually", and suggests the relative key if they do not fit. A sad request with no key uses A minor. This is a rule, not
something the model learned, and the mode of a key is only a rough guide to how a progression sounds.

**Misspellings** (`intent.misspelled_music_words`): one wrong letter in a long guitar word ("chrod") counts as that word and
gets "Did you mean", unless it is a real word listed in `REAL_WORDS` ("chores").

**Did you mean** (`tutor.guess_questions`): a guitar message no rule can read gets up to 3 buttons built from the words it
recognised. Each is a question FretBot can answer (a test checks this). Off-topic messages keep the scope reply.

**Live checks** (`tutor.live_problems`): the routes where the model writes also reject internal names ("chordonomicon"),
"in this song", bass-note claims without a slash chord, "No barre chords are needed" when a chord is a barre, "the barre
chord D" when D is open, and barre or capo tips when every chord is open. These are in `tutor.py`, not
`model_code/theory_facts.py`, because that file is the checker behind the paper's measured results and must stay as it
was. A claim that passes `theory_facts.check` can therefore be rejected here.

**Dropped tips** (`tutor.drop_wrong_tips`): a sentence whose only problem is a wrong barre or capo tip is removed instead
of costing a whole new answer, if the rest passes every check and at least two sentences are left. The closing written by
the program already gives a correct next step. The response lists them in `validation_report.dropped_sentences`.

**The log** names why the guardrail rejected an answer: the reasons on the `generate` line (`rejected={...}`), each
rejected try with the start and end of the model's text, and each dropped sentence in full. The learner's message is not
logged, though a model answer can repeat words from it.

When no key is named, a progression request uses the key the learner has been practising in (session memory) or C
major, a request with named chords uses a key that holds them, and an explanation reads the key from the chords.

## Chord levels

`chord_levels.py` gives every chord of the guitar dictionary a level, in the order the graded guitar exams teach them
(RSL Awards Debut and Grade 1; Rock School Grades 2 and 3; London College of Music Step 1 and Grade 1):

| Level | Label | Chords | How the program reads it |
|---|---|---|---|
| 1 | Beginner | A, C, D, E, G, Am, Dm, Em | the 8 first open chords (a fixed list) |
| 2 | Beginner-plus | the other open shapes (A7, B7, C7, D7, E7, G7, Am7, Bm7, Dm7, Em7, the open maj7 chords), the open slash chords, and F | `type: "open"` in the dictionary, plus the small beginner F |
| 3 | Early-intermediate | every barre chord (Bm, F#m, Bb, C#m, Gm, F/C …) | `type: "barre"` in the dictionary |

A chord outside the dictionary (Cadd9, Dsus4, G5) has no level. The levels only label the answer: the model, the
guardrail and the paper's pipeline (`model_code/`) are unchanged, and `difficulty` stays `"beginner"` as in the
paper's schema. The analysis behind the paper's level tables uses the same rule
(`ChordLogic DataPrePro & Model/tools/chord_levels/`). Tests: `tests/test_levels.py`.

## Session memory

The paper specifies this in Chapter III, "Session-based Conversational Memory"; the code is in `memory.py`.

- Each conversation has a `session_id` (`uuid.uuid4()`). Its records are one file, `<session_id>.jsonl`, with the
  paper's fields: `session_id`, `memory_id`, `timestamp_utc`, `memory_type`, `content`, `source_turns`,
  `importance_score`, `expires_after_session`.
- **Statements:** a learner's explicit statement ("I know G, C and D", "I like country", "I can't play barre
  chords", "I'm a beginner") is saved as a record at once.
- **Compression:** when the conversation passes `int(0.75 * MAX_PROMPT_TOKENS)` tokens (768 by default), the older
  turns are summarized into `prior_progression` and `current_goal` records, and the last 4 turns stay active.
- **Retrieval:** only that session's file is read. Records are ranked by type, keyword overlap with the new message
  and importance. Up to 5 go into the system prompt as a "Relevant learner context" block. A preferred genre also
  fills the genre of a next-chord question.
- The model's weights never change. The active turns live in the server's memory only and are lost on a restart.

## Tests

```bash
cd server
.venv/Scripts/python -m pip install -r requirements-dev.txt   # once: pytest and httpx
.venv/Scripts/python -m pytest -q        # mock mode, no GPU
```

The tests cover:

- the schema, and `400`/`429`/CORS behaviour;
- every intent;
- the Safe Default (always-failing model, and a model that raises an error);
- session memory: the JSONL fields, same-session retrieval, no cross-session leakage, compression at 75%, deletion;
- that `model_code/` matches its hashes;
- the chord levels: every dictionary chord has one, they follow the open and barre shapes, and every answer carries
  them (`tests/test_levels.py`);
- the scope check, the fixed replies with no model call, named chords, and the messages behind the 2026-11-07 fixes
  (`tests/test_scope.py`).

Load test for Table 4.8: `locustfile.py` (instructions inside).

## Known limits of version 1

- **Chord levels:** many answers labelled `difficulty: "beginner"` use barre chords (Level 3), for example Bm in
  D major or C#m in E major. In the paper's 500 test answers, 65% have a Level 3 chord. `chord_level` shows this
  honestly; the model and the checks do not yet prefer Level 1 chords.

- **Genre:** progression generation uses the evaluated app question, which has no genre. A requested genre is
  recorded in the answer but not given to the model (`validation_report.genre_note`).
- **Memory block:** the "Relevant learner context" block is new to the model's prompt; the 74.4% was measured
  without it. Table 4.6 measures memory; switch the block off with `CHORDLOGIC_MEMORY_IN_PROMPT=0`.
- **Real mode:** tested on a GTX 1650 (2026-11-06 and 11-07): the Run 3 adapter confirmed; a progression in 40–58 s,
  an explanation in 28 s, a next chord in 6 s. The mock tests do not load the model. On the host, compare the Safe
  Default rate with the Colab test (2.8%).
- **Teacher prompt:** FretBot's replies in words use `engine.TEACHER_PROMPT` with "{" banned. The paper's 74.4% and
  97.6% were measured with the training prompt; re-measure before reporting the app as it is now.
- **One GPU answer at a time:** a lock serializes model calls. This is enough for 1–5 learners at once (the study's
  load).
- **Intent rules:** they cover the request types above. Guitar messages with no task get the welcome text; messages
  that are not about guitar get the scope reply. The rules have not been tested on real learners' free-form questions.
- **Named chords:** the question asks the model to use the chords, which is not the evaluated wording, so this route is
  outside the paper's 74.4%. "Very happy" and other moods are not read when choosing chords.
