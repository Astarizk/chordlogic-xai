"""Shorter answers (the 300-token limit, the sentence trim, the prompt line)."""

import settings
from engine import SHORT_ANSWER_LINE, TEACHER_PROMPT, trim_to_sentence


def test_a_cut_answer_goes_back_to_its_last_full_sentence():
    assert trim_to_sentence("G is home. D pulls back to G. Em is the sad") == "G is home. D pulls back to G."
    assert trim_to_sentence('Try "G - D - Em - C!" Then play it slowly and') == 'Try "G - D - Em - C!"'
    assert trim_to_sentence("Nice work. Keep going!") == "Nice work. Keep going!"
    assert trim_to_sentence("no full sentence here") == "no full sentence here"


def test_short_answers_are_the_default():
    assert settings.SHORT_ANSWERS and settings.EXPLAIN_MAX_TOKENS == 300
    assert TEACHER_PROMPT.endswith(SHORT_ANSWER_LINE)
