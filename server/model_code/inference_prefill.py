"""Prefilled answers: the program writes the start of the model's JSON answer, the model writes the rest.
Added 2026-10-14 (NOT IN PAPER - an inference method, no training value changes).

Why: after Stage 2 the model answers a next-chord question in sentences instead of the Stage 1 JSON (the first
run's next-chord accuracy after Stage 2 was 0% because no answer was JSON). The chord knowledge is still there: when
the start of the JSON is given, Stage 2 picks the right chord about as often as Stage 1 (extra_eval.py --suite topk).

Two ways to start the answer:
  "start"  - only the task: {"task": "next_chord   (ANSWER_PREFIX). The model writes everything else. A test on the
             GTX 1650 PC (2026-10-14) showed this is not enough for Stage 2: 2 of 8 answers turned into
             {"task": "next_chord": "progression_generation", ... (its MF-Skills habit), i.e. broken JSON.
  "fields" - everything the app already knows from the question - task, genre, section, key and the chords so far -
             up to "prediction": " (next_chord_field_prefix). The model writes only the chord; the program closes
             the JSON (close_field_answer). Nothing from the right answer is given (unlike extra_eval.py's top-k
             test, which also gave the key_confidence of the held-out song). This is the app's method.

    from inference_prefill import next_chord_field_prefix, prompt_ids, close_field_answer
    prefix = next_chord_field_prefix("genre: rock; section: chorus; key: B minor; ...; progression_so_far: A G Bm C")
    ids = prompt_ids(messages, tokenizer, prefix)              # system + user, the assistant header, then the prefix
    text = close_field_answer(prefix, tokenizer.decode(model.generate(..., max_new_tokens=FIELD_MAX_NEW_TOKENS)[0][len(ids):],
                                                       skip_special_tokens=True))   # valid JSON with the chord

Both prefixes end on a token boundary of the way the training answers were tokenized (check_token_boundary(),
check_field_boundary()), so the model continues from a point it has seen in training.
"""

# =====================================================================================================
# PLAIN-ENGLISH GUIDE - starting the answer for the model
# -----------------------------------------------------------------------------------------------------
#   ANSWER_PREFIX              the first characters of the JSON answer for each task type ("start")
#   next_chord_field_prefix()  the JSON of a next-chord answer up to the chord, from the question alone ("fields")
#   close_field_answer()       field prefix + the chord the model wrote + the closing "} = valid JSON
#   prompt_text() / prompt_ids()  the chat (fixed date) up to the answer, plus the prefix - as text / token ids
#   full_answer()              prefix + what the model wrote ("start")
#   check_token_boundary() / check_field_boundary()   the prefix ends where the training tokens would
# =====================================================================================================

import json

import config
from dataset_prep import record_to_messages, render_chat

# The "task" value of each task's JSON answer (the Chordonomicon outputs, and the app format of the MF-Skills JSON
# examples for progression_generation). The closing quote is left out: in the training text the closing quote is
# tokenized together with the comma after it ('",'), so stopping before it keeps the tokens the model was trained on.
ANSWER_PREFIX = {
    "next_chord_prediction": '{"task": "next_chord',
    "progression_continuation": '{"task": "progression_continuation',
    "progression_generation": '{"task": "progression_generation',
}
FIELD_MAX_NEW_TOKENS = 12  # a chord name is at most ~6 tokens ("C#maj7/G#"), then the closing quote


def parse_question(input_text):
    """'genre: rock; section: chorus; key: B minor; difficulty: beginner; progression_so_far: A G Bm C' -> dict."""
    fields = {}
    for part in input_text.split(";"):
        if ":" in part:
            k, v = part.split(":", 1)
            fields[k.strip()] = v.strip()
    return fields


def next_chord_field_prefix(input_text):
    """The answer's JSON up to the chord, in the training answers' field order and spacing, built only from the
    question. key_confidence (a number computed from the whole held-out song) is left out."""
    q = parse_question(input_text)
    known = {"task": "next_chord", "genre": q["genre"], "section": q["section"], "key": q["key"],
             "progression_so_far": q["progression_so_far"].split()}
    return json.dumps(known, ensure_ascii=False)[:-1] + ', "prediction": "'


def close_field_answer(prefix, generated):
    """The chord the model wrote (up to its closing quote), then the JSON closed by the program. The chord is written
    as a JSON string (escaped), so the answer is always valid JSON; whether it is a real chord is scored separately."""
    chord = generated.split('"', 1)[0].strip()
    return prefix + json.dumps(chord, ensure_ascii=False)[1:] + "}"


def prompt_text(messages, tokenizer, prefix=""):
    """System + user message as the model sees them (fixed date), the assistant header, then the prefix."""
    return render_chat(messages, tokenizer, add_generation_prompt=True) + prefix


def prompt_ids(messages, tokenizer, prefix=""):
    """Token ids of prompt_text(). The rendered text already holds <|begin_of_text|>, so no special tokens are added."""
    return tokenizer(prompt_text(messages, tokenizer, prefix), add_special_tokens=False,
                     return_tensors="pt")["input_ids"][0]


def full_answer(prefix, generated):
    return (prefix or "") + generated


def check_token_boundary(record, tokenizer, prefix):
    """True if the tokens of (prompt + prefix) are exactly the first tokens of the whole training example
    (prompt + the record's own answer). Then the model continues from a point it has seen in training."""
    messages = record_to_messages(record)
    whole = tokenizer.apply_chat_template(messages, tokenize=True, return_dict=True,
                                          **config.CHAT_TEMPLATE_KWARGS)["input_ids"]
    start = prompt_ids(messages[:-1], tokenizer, prefix).tolist()
    return whole[:len(start)] == start


def check_field_boundary(record, tokenizer):
    """The same for the field prefix: (prompt + field prefix) must be the first tokens of (prompt + field prefix +
    the right chord + the rest of a training answer), i.e. the cut after '"prediction": "' is a token boundary."""
    messages = record_to_messages(record)[:-1]
    prefix = next_chord_field_prefix(record["input"])
    gold = json.loads(record["output"])["prediction"]
    start = prompt_ids(messages, tokenizer, prefix).tolist()
    whole = prompt_ids(messages, tokenizer, prefix + gold + '", "full_progression": [').tolist()
    return whole[:len(start)] == start
