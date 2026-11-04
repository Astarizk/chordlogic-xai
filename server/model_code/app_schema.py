"""The app's answer schema (paper, Ch. III validation table: "Pydantic BaseModel validates required fields: task, key,
genre, progression, explanation, difficulty"). Added 2026-10-17.

The six required fields are the paper's JSON answer (l.469). The program adds the fields the paper's text and schema
tests name: the Roman-numeral analysis, the playable chord shapes, the validation report, the retry count and the
status ("safe_default" after the retry limit, paper: "returns status=safe_default and stops reprompting").
The session_id of the paper's API schema belongs to the web app (FastAPI), not to this answer.
"""

from typing import Literal

from pydantic import BaseModel, Field


class ChordShape(BaseModel):
    frets: list[int] = Field(min_length=6, max_length=6)
    base_fret: int = Field(ge=0)
    type: Literal["open", "barre"]
    form: str


class AppAnswer(BaseModel):
    task: Literal["progression_generation"]
    key: str = Field(pattern=r"^[A-G][#b]? (major|minor)$")
    genre: str
    progression: list[str] = Field(min_length=3, max_length=8)
    explanation: str = Field(min_length=20)
    difficulty: Literal["beginner"]
    roman_numerals: list[str]
    chord_shapes: dict[str, ChordShape]
    status: Literal["ok", "safe_default"]
    retry_count: int = Field(ge=0)
    validation_report: dict


def schema_errors(answer_json):
    """[] if the answer passes the schema, else the Pydantic error messages."""
    from pydantic import ValidationError
    try:
        AppAnswer.model_validate_json(answer_json)
        return []
    except ValidationError as e:
        return [f"{'.'.join(str(x) for x in err['loc'])}: {err['msg']}" for err in e.errors()]
