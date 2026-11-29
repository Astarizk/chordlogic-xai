"""Chord levels: how hard each chord is for a beginner guitarist (the panel's question: "how do you know a chord is
for beginners?").

Every chord in the guitar dictionary (model_code/guitar_chords.py) gets one of three levels. The levels follow the
order in which the graded guitar exams bring in new chords (RSL Awards Debut and Grade 1, 2026; Rock School Guitar
syllabus, 2014; London College of Music Step 1 and Grade 1, 2019):

  Level 1  Beginner            the 8 open major and minor chords of Debut and Grade 1: A C D E G Am Dm Em
  Level 2  Beginner-plus       the other open shapes (7ths such as G7, m7 such as Am7, maj7 such as Cmaj7), the open
                               slash chords (C/G, D/F# ...) and the small beginner F. The exams add these at Grade 2
  Level 3  Early-intermediate  barre chords, where one finger presses several strings (Bm, F#m, Bb, F/C ...). The
                               exams add these at Grade 3

How a chord is read: the open or barre shape comes from the guitar dictionary, so a chord is Level 2 or 3 because of
how it is played, not because of its name. F is the one special case: it is a barre shape, but the dictionary gives
the small F on the top strings first, and the exams teach F at Grade 2, so it is Level 2.
A chord that is not in the dictionary (Cadd9, Dsus4, G5 ...) has no level, because the app does not teach it.

The analysis script for the paper's tables uses the same rule (ChordLogic DataPrePro & Model/tools/chord_levels/
level_rules.py). This file only labels chords: it does not change what the model writes or what the guardrail checks,
so the evaluated pipeline (model_code/app_pipeline.py and app_schema.py) stays exactly as it was tested.
"""

import settings  # noqa: F401  (puts model_code/ on the import path first)

import guitar_chords as gc

LEVEL_1 = ("A", "C", "D", "E", "G", "Am", "Dm", "Em")
SMALL_BARRE_LEVEL_2 = ("F",)  # barre, but taught early in its small form (guitar_chords.EASIER)

LABELS = {1: "Beginner", 2: "Beginner-plus", 3: "Early-intermediate"}
WHY = {
    1: "one of the first open chords beginners learn",
    2: "an open chord with an extra note or a different bass note, a good next step",
    3: "a barre chord: one finger presses several strings, so it takes more practice",
}
WHY_SMALL_F = "the easy F: a small barre on the two thinnest strings, usually the first barre a beginner tries"


def chord_level(chord):
    """1, 2 or 3 for a chord in the guitar dictionary, or None for a chord the app does not teach."""
    shape = gc.shape(chord)
    if shape is None:
        return None
    if chord in LEVEL_1:
        return 1
    if chord in SMALL_BARRE_LEVEL_2 or shape["type"] == "open":
        return 2
    return 3


def level_info(chord):
    """What the front end shows on a chord: {"level", "label", "why"}, or None for a chord with no level."""
    level = chord_level(chord)
    if level is None:
        return None
    why = WHY_SMALL_F if chord in SMALL_BARRE_LEVEL_2 else WHY[level]
    return {"level": level, "label": LABELS[level], "why": why}


def progression_level(chords):
    """The level of a whole answer: its hardest chord sets the level. None when no chord has a level.

    Example: G D Em C -> level 1 (Beginner); G D Bm C -> level 3 (Early-intermediate), because of Bm.
    """
    levels = {c: chord_level(c) for c in dict.fromkeys(chords or [])}
    known = {c: lv for c, lv in levels.items() if lv is not None}
    if not known:
        return None
    top = max(known.values())
    by_level = {str(lv): [c for c, x in known.items() if x == lv] for lv in (1, 2, 3)}
    return {"level": top, "label": LABELS[top], "chords": known, "by_level": by_level,
            "hardest": by_level[str(top)]}
