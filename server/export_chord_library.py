"""Writes the chord library (chord_library.py) to src/data/chordLibrary.json for the web page.

Run it again after any change to chord_library.py, guitar_chords.py or chord_levels.py:
    .venv/Scripts/python export_chord_library.py          (Windows; Linux: .venv/bin/python)
tests/test_chord_library.py fails if the file is out of date.
"""

import json
from pathlib import Path

from chord_library import build_library

OUT = Path(__file__).resolve().parent.parent / "src" / "data" / "chordLibrary.json"


def library_json():
    return json.dumps(build_library(), indent=1) + "\n"


if __name__ == "__main__":
    OUT.write_text(library_json(), encoding="utf-8", newline="\n")
    print(f"wrote {len(build_library())} chords to {OUT}")
