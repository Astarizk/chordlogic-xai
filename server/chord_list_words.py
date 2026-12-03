"""The words FretBot reads in a chord list question ("Show me all the chords", "what are the hard chords?",
"difficult chords"). FretBot is English only. Add a word to a list here and the chord list answer understands it. Use lowercase and no
punctuation. A phrase of two or more words works too ("major seventh").

How a message is read (intent.find_chord_list):
  1. It must be about chords: one of CHORD_WORDS (small typos such as "chrods" or "cords" are fixed first).
  2. It must not ask for something the model or another answer handles: NOT_A_LIST words (a progression, a song,
     "what goes with", "explain" ...). Those still go to the fine-tuned model or the chord lookup.
  3. Then the filters below are read. With no filter it is the list of all 60 chords.

Tests: tests/test_chord_list_words.py. Run them after changing this file.
"""

# The chord word. Typos one letter away from "chord" or "chords" are fixed before this.
CHORD_WORDS = ("chord", "chords")

# Words that make a message a request to see a list ("show", "list", "what are the ...").
LIST_WORDS = ("all", "every", "list", "lists", "show", "display", "give", "see", "which", "what", "know", "have",
              "available", "there", "examples", "example", "some", "many", "teach", "learn", "pls", "please")

# Chord levels (server/chord_levels.py): 1 = Beginner, 2 = Beginner-plus, 3 = Early-intermediate (barre chords)
LEVEL_WORDS = {
    1: ("easy", "easier", "easiest", "beginner", "beginners", "basic", "basics", "simple", "simpler", "simplest",
        "first", "starter", "starting", "level 1", "lvl 1"),
    2: ("medium", "intermediate", "moderate", "middle", "in between", "beginner plus", "beginner-plus",
        "next level", "level 2", "lvl 2"),
    3: ("hard", "harder", "hardest", "difficult", "advanced", "tough", "toughest", "tricky", "trickiest",
        "challenging", "complicated", "complex", "early intermediate",
        "early-intermediate", "level 3", "lvl 3"),
}

# Chord types. The longer names are checked first, so "minor 7th" is m7, not minor.
TYPE_WORDS = {
    "maj7": ("maj7", "major 7th", "major seventh", "major 7", "maj 7"),
    "m7": ("m7", "min7", "minor 7th", "minor seventh", "minor 7", "min 7"),
    "7": ("7th", "7ths", "seventh", "sevenths", "dominant", "dominant 7th", "dom7"),
    "": ("major", "majors", "maj"),
    "m": ("minor", "minors", "min"),
    "slash": ("slash",),
}

# Shapes: an open chord rings open strings; a barre chord has one finger across several strings.
SHAPE_WORDS = {
    "open": ("open",),
    "barre": ("barre", "barres", "bar", "barred"),
}

# Small words a chord list question may have. If a message has any other word ("what is the HOME chord"), it is
# asking something else, so it goes to the usual answers and the model. Add a word here if a real list question
# is missed because of it.
OTHER_OK_WORDS = (
    "a", "an", "the", "of", "in", "on", "to", "for", "me", "i", "my", "you", "your", "us", "we", "do", "does", "did",
    "is", "are", "am", "be", "can", "could", "would", "will", "should", "may", "want", "wanna", "need", "like", "please",
    "plz", "pls", "thanks", "thank", "hi", "hello", "hey", "fretbot", "guitar", "acoustic", "chords", "chord", "level",
    "levels", "lvl", "1", "2", "3", "key", "of", "type", "types", "kind", "kinds", "only", "just", "also", "too", "and",
    "or", "with", "any", "how", "many", "one", "ones", "s", "play", "playing", "learn", "learning", "know", "now",
    "again", "more", "most", "least", "possible", "different", "name", "names", "full", "whole", "entire",
    "everything", "every", "beginner", "available", "there", "here", "can't", "cant", "ok", "okay", "so", "um", "uh",
    "tell", "about",
)

# These words mean the question is about something else, so it is not a chord list.
NOT_A_LIST = ("progression", "progressions", "song", "songs", "go with", "goes with", "go well",
              "go together", "sound good", "after", "next chord", "comes", "follow", "follows", "explain", "why",
              "mean", "means", "meaning", "difference", "vs", "versus", "compare", "strum", "strumming", "tune",
              "tuning", "pop", "rock", "country", "happy", "sad", "write", "compose", "make me", "create",
              # "which of these chords is the hardest?" asks about chords already given, not the library
              "this", "these", "those", "them", "it")
