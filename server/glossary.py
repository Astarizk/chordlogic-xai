"""FretBot's beginner glossary: one checked definition for each music word it can explain.

The definition is sent to the model as the facts of a concept question, and it is the Safe Default when the model's
answers keep failing the checks. The first 14 terms come from the removed friendly.py (commit e61d27d~1), tightened and
split where one entry mixed two ideas. Every chord named here is checked by tests/test_scope.py.

    label       how FretBot names the term
    definition  the facts, in plain words
    on_term     words an answer must use to count as being about this term
    next        one question the learner could ask next
"""

GLOSSARY = {
    "capo": {
        "label": "capo",
        "definition": "A capo is a small clamp you put across all the strings at one fret. It raises the pitch of every "
                      "string, so you can keep playing easy chord shapes in a higher key.",
        "on_term": r"\bcapos?\b|\bclamp\b",
        "next": "Show me a G chord"},
    "slash": {
        "label": "slash chord",
        "definition": "A slash chord is a chord with a chosen lowest note, written with a slash. In C/E, you play a C "
                      "chord with E as the lowest note, which is called the bass note.",
        "on_term": r"\bslash\b|\bbass\b|\blowest note\b",
        "next": "Show me a C/E chord"},
    "barre": {
        "label": "barre chord",
        "definition": "A barre chord is a chord where one finger, usually your index finger, presses more than one "
                      "string across a fret. Barre chords take practice, so most beginners learn open chords first.",
        "on_term": r"\bbarre\b|\bbar chords?\b",
        "next": "Show me examples of barre chords"},
    "open": {
        "label": "open chord",
        "definition": "An open chord is a chord that lets some strings ring without a finger on them. Open chords are "
                      "the easiest place to start, and Em, Am, C, G and D are all open chords.",
        "on_term": r"\bopen\b",
        "next": "What are the easiest beginner chords?"},
    "seventh": {
        "label": "seventh chord",
        "definition": "A seventh chord, like G7 or E7, adds one more note to a normal chord. It sounds a bit bluesy or "
                      "tense, and it usually wants to move on to the next chord.",
        "on_term": r"\bseventh\b|\b7th\b|\b[A-G]7\b",
        "next": "Show me a G7 chord"},
    "relative": {
        "label": "relative minor",
        "definition": "The relative minor is the minor key that uses the same notes as a major key. Its home chord is "
                      "built on the sixth note of the major scale, so it is the vi chord. In C major, the relative minor "
                      "is Am, a softer and sadder partner of C.",
        "on_term": r"\brelative\b",
        "next": "Show me an Am chord"},
    "subdominant": {
        "label": "subdominant",
        "definition": "The subdominant is the IV chord of a key, built on the fourth note of the scale. It moves the "
                      "music away from home without much tension. In C major, the subdominant is F.",
        "on_term": r"\bsubdominant\b|\bIV\b|\baway from home\b",
        "next": "What is the dominant?"},
    "dominant": {
        "label": "dominant",
        "definition": "The dominant is the V chord of a key, built on the fifth note of the scale. It builds tension "
                      "that pulls back to the home chord. In C major, the dominant is G, and it pulls back to C.",
        "on_term": r"\bdominant\b|\bV\b",
        "next": "What is the home chord?"},
    "home": {
        "label": "home chord",
        "definition": "The home chord, also called the tonic, is the chord where the music feels finished and at rest, "
                      "like coming home. Every key has one, and the other chords keep pulling back to it. In C major the "
                      "home chord is C, and in A minor it is Am.",
        "on_term": r"\bhome\b|\btonic\b",
        "next": "What is the dominant?"},
    "tension": {
        "label": "tension",
        "definition": "Tension is the feeling that a chord wants to move on, like a question waiting for an answer. The "
                      "V chord has the most tension, because it pulls back to the home chord.",
        "on_term": r"\btension\b|\btense\b|\bpull",
        "next": "What is the dominant?"},
    "color": {
        "label": "color",
        "definition": "Color means the feeling a chord adds without pulling hard in any direction. Chords like vi and iii "
                      "add color, while the home chord feels at rest.",
        "on_term": r"\bcolou?r\b",
        "next": "What is the relative minor?"},
    "outside": {
        "label": "chord outside the key",
        "definition": "A chord outside the key uses a note that is not in the key's scale. It is not wrong. It adds a "
                      "surprise or a special color.",
        "on_term": r"\boutside\b|\bborrowed\b|\bchromatic\b",
        "next": "What is a key?"},
    "numerals": {
        "label": "Roman numerals",
        "definition": "Roman numerals, like I, IV, V and vi, number the chords of a key by the scale note each one starts "
                      "on. Capital letters are major chords and small letters are minor chords. In C major, I is C, IV is "
                      "F, V is G and vi is Am.",
        "on_term": r"\bnumerals?\b|\bnumber",
        "next": "What is the home chord?"},
    "progression": {
        "label": "chord progression",
        "definition": "A chord progression is a list of chords played one after another, usually on repeat, like C, G, Am "
                      "and F. Most songs are built from one or two progressions.",
        "on_term": r"\bprogressions?\b",
        "next": "Give me a beginner chord progression in G major"},
    "key": {
        "label": "key",
        "definition": "A key is a family of chords that sound like they belong together, built around one home chord. In "
                      "the key of C major, the home chord is C.",
        "on_term": r"\bkeys?\b",
        "next": "What is the home chord?"},
    "major_minor": {
        "label": "major and minor chords",
        "definition": "Major chords sound bright and happy, and minor chords sound softer and a little sad. The difference "
                      "is one note: the middle note of a minor chord is one fret lower than in the major chord.",
        "on_term": r"\bmajor\b|\bminor\b",
        "next": "Show me an Am chord"},
    "chord": {
        "label": "chord",
        "definition": "A chord is three or more notes played at the same time. On guitar you hold down some strings with "
                      "your fingers and strum, and the notes ring together.",
        "on_term": r"\bchords?\b|\bnotes?\b",
        "next": "What are the easiest beginner chords?"},
    "scale": {
        "label": "scale",
        "definition": "A scale is the set of notes a key uses, played in order. The C major scale is C, D, E, F, G, A and "
                      "B. The chords of a key are built from those notes.",
        "on_term": r"\bscales?\b",
        "next": "What is a key?"},
}

DEFAULT_SUGGESTIONS = ("home chord", "key", "open chord", "barre chord")


def suggestions_for(term):
    """Glossary terms that share a word with an unknown term, or the usual starting points."""
    words = set(term.lower().split())
    related = [g["label"] for g in GLOSSARY.values() if words & set(g["label"].lower().split())]
    return (related or list(DEFAULT_SUGGESTIONS))[:4]
