"""The API's request and response (paper, Ch. III: "The main API endpoint is POST /api/generate").

Request: session_id, user_prompt, optional key, genre, difficulty and task_type.
Response: status, intent, progression, roman_numerals, explanation, chord_shapes, validation_report, retry_count,
safe_default_triggered, memory_used and session_id (the paper's fields), plus the fields the React front end reads
(text, displayChord, relatedChords) and the chord levels (chord_levels.py: a level on each chord shape, and
chord_level for the whole answer). FastAPI validates every response with these models before it is sent.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

import settings
from intent import INTENTS

KEY_PATTERN = r"^[A-G][#b]? (major|minor)$"


class GenerateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: str | None = Field(default=None, description="Omit on the first message; the answer returns one.")
    user_prompt: str = Field(min_length=1, max_length=settings.MAX_PROMPT_CHARS)
    key: str | None = Field(default=None, pattern=KEY_PATTERN)
    genre: Literal["pop", "rock", "country"] | None = None
    difficulty: Literal["beginner"] | None = None
    task_type: Literal[INTENTS] | None = None


class ChordShape(BaseModel):
    """The guitar dictionary entry (model_code/guitar_chords.py) plus what the fretboard view draws."""
    name: str
    frets: list[int] = Field(min_length=6, max_length=6)   # low E -> high E; -1 = not played, 0 = open
    base_fret: int = Field(ge=0)
    type: Literal["open", "barre"]
    form: str
    barres: list[dict] = []                               # {fret, fromString, toString, finger}, string 0 = low E
    level: Literal[1, 2, 3] | None = None                 # chord_levels.py: 1 Beginner, 2 Beginner-plus,
    level_label: str | None = None                        # 3 Early-intermediate
    level_why: str | None = None


class ProgressionLevel(BaseModel):
    """The level of a whole answer (chord_levels.progression_level): the hardest chord sets it."""
    level: Literal[1, 2, 3]
    label: str
    chords: dict[str, Literal[1, 2, 3]]                   # every chord of the answer and its level
    by_level: dict[str, list[str]]                        # "1", "2", "3" -> the chords of that level
    hardest: list[str]                                    # the chords that set the level


class GenerateResponse(BaseModel):
    status: Literal["ok", "safe_default"]
    intent: Literal[INTENTS]
    key: str | None
    genre: str | None
    difficulty: Literal["beginner"] = "beginner"          # the paper's field (app_schema.AppAnswer), unchanged
    chord_level: ProgressionLevel | None = None           # the real level of these chords (None: no chords)
    progression: list[str]
    roman_numerals: list[str]
    explanation: str
    chord_shapes: dict[str, ChordShape]
    validation_report: dict
    retry_count: int = Field(ge=0)
    safe_default_triggered: bool
    memory_used: bool
    session_id: str
    model: Literal["real", "llamacpp", "mock", "none"]
    text: str
    displayChord: str | None
    relatedChords: list[str]
    suggestions: list[str] = []                           # questions to tap when FretBot was not sure what was meant
    timings_ms: dict[str, float]


class HealthResponse(BaseModel):
    """What the front end's status bar shows. fine_tuned = the LoRA adapter is loaded on the GPU; adapter_is_run3 =
    its weights file is exactly Run 3's (SHA-256 match)."""
    ok: bool
    model: Literal["real", "llamacpp", "mock"]
    model_ready: bool
    fine_tuned: bool = False
    base_model: str | None = None
    adapter: str | None = None
    adapter_sha256: str | None = None
    adapter_is_run3: bool = False
    device: str | None = None
    version: Literal["v2", "evaluated"] = "v2"           # settings.V2: version 2, or the evaluated version
