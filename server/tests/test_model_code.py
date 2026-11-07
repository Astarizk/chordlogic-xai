"""model_code/ must stay byte-identical to the project's MODEL/Training Code/ files behind the paper's results."""

import hashlib
from pathlib import Path

import guitar_chords as gc

MODEL_CODE = Path(__file__).resolve().parents[1] / "model_code"


def test_model_code_unchanged():
    for line in (MODEL_CODE / "SHA256SUMS.txt").read_text().splitlines():
        digest, name = line.split(maxsplit=1)
        data = (MODEL_CODE / name.lstrip("*")).read_bytes()
        assert hashlib.sha256(data).hexdigest() == digest, f"{name} differs from the paper's code"


def test_chord_dictionary_is_correct():
    assert gc.check_shapes() == [] and len(gc.ALLOWED_GUITAR_CHORDS) == 93
    kinds = [e["type"] for e in gc.ALLOWED_GUITAR_CHORDS.values()]
    assert (kinds.count("open"), kinds.count("barre")) == (31, 62)


def test_the_beginner_f_comes_first():
    assert gc.shape("F") == {"frets": [-1, -1, 3, 2, 1, 1], "base_fret": 1, "type": "barre",
                             "form": "small barre (beginner F)"}
    assert gc.FULL_SHAPES["F"]["frets"] == [1, 3, 3, 2, 1, 1]
    assert set(gc.sounded_pcs(gc.FULL_SHAPES["F"]["frets"])) == set(gc.sounded_pcs(gc.shape("F")["frets"]))
