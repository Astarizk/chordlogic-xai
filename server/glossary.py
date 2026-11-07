"""FretBot's beginner glossary: the fixed answer for each music word it can explain, with no model call.

The first 14 terms come from the removed friendly.py (commit e61d27d~1), tightened and split where one entry mixed two
ideas. Every chord and numeral named here is checked by tests/test_scope.py.

    label       how FretBot names the term
    definition  what it is, in plain words
    does        what it does; this alone answers the follow-up "What does it do?"
    next        one question the learner could ask next
"""

GLOSSARY = {
    "capo": {
        "label": "capo",
        "definition": "A capo is a small clamp you put across all the strings at one fret.",
        "does": "It raises the pitch of every string, so you can keep playing easy chord shapes in a higher key.",
        "next": "Show me a G chord"},
    "slash": {
        "label": "slash chord",
        "definition": "A slash chord is a chord with a chosen lowest note, written with a slash. In C/E, you play a C "
                      "chord with E as the lowest note, which is called the bass note.",
        "does": "It changes the lowest note you hear, which can make the move from one chord to the next sound smoother.",
        "next": "Show me a C/E chord"},
    "barre": {
        "label": "barre chord",
        "definition": "A barre chord is a chord where one finger, usually your index finger, presses more than one string "
                      "across a fret.",
        "does": "It lets you play chords that have no open shape, and you can move the same shape up the neck. Barre "
                "chords take practice, so most beginners learn open chords first.",
        "next": "Show me examples of barre chords"},
    "open": {
        "label": "open chord",
        "definition": "An open chord is a chord that lets some strings ring without a finger on them. Em, Am, C, G and D "
                      "are all open chords.",
        "does": "It gives you a full sound with fewer fingers, which makes open chords the easiest place to start.",
        "next": "What are the easiest beginner chords?"},
    "seventh": {
        "label": "seventh chord",
        "definition": "A seventh chord, like G7 or E7, adds one more note to a normal chord.",
        "does": "It makes the chord sound a bit bluesy or tense, and it usually wants to move on to the next chord.",
        "next": "Show me a G7 chord"},
    "relative": {
        "label": "relative minor",
        "definition": "The relative minor is the minor key that uses the same notes as a major key. Its home chord is "
                      "built on the sixth note of the major scale, so it is the vi chord. In C major, the relative minor "
                      "is Am.",
        "does": "It gives a softer, sadder color while staying in the same family of notes, so it mixes easily with the "
                "major key's chords.",
        "next": "Show me an Am chord"},
    "subdominant": {
        "label": "subdominant",
        "definition": "The subdominant is the IV chord of a key, built on the fourth note of the scale. In C major, the "
                      "subdominant is F.",
        "does": "It moves the music away from home without much tension.",
        "next": "What is the dominant?"},
    "dominant": {
        "label": "dominant",
        "definition": "The dominant is the V chord of a key, built on the fifth note of the scale. In C major, the dominant "
                      "is G.",
        "does": "It builds tension that pulls back to the home chord, so in C major, G wants to go back to C.",
        "next": "What is the home chord?"},
    "home": {
        "label": "home chord",
        "definition": "The home chord, also called the tonic, is the chord where the music feels finished and at rest, "
                      "like coming home. Every key has one. In C major the home chord is C, and in A minor it is Am.",
        "does": "It gives the music a place to start from and come back to. The other chords move away from it and pull "
                "back to it, and ending on it makes the music feel finished.",
        "next": "What is the dominant?"},
    "cadence": {
        "label": "cadence",
        "definition": "A cadence is the chord move at the end of a musical phrase, like a comma or a full stop in a "
                      "sentence. A common one goes from the V chord to the I chord, so in C major, G goes to C.",
        "does": "It tells your ear if the music is finished or has more to say. Landing on the home chord sounds "
                "finished, and stopping on the V chord sounds like it is waiting.",
        "next": "What is the dominant?"},
    "tension": {
        "label": "tension",
        "definition": "Tension is the feeling that a chord wants to move on, like a question waiting for an answer.",
        "does": "It keeps the music moving. The V chord has the most tension, and landing on the home chord next feels "
                "like a relief.",
        "next": "What is the dominant?"},
    "color": {
        "label": "color",
        "definition": "Color means the feeling a chord adds without pulling hard in any direction. Chords like vi and iii "
                      "add color.",
        "does": "It changes the feeling of the music without pulling it away from home or back to it.",
        "next": "What is the relative minor?"},
    "outside": {
        "label": "chord outside the key",
        "definition": "A chord outside the key uses a note that is not in the key's scale. It is not wrong.",
        "does": "It adds a surprise or a special color.",
        "next": "What is a key?"},
    "numerals": {
        "label": "Roman numerals",
        "definition": "Roman numerals, like I, IV, V and vi, number the chords of a key by the scale note each one starts "
                      "on. Capital letters are major chords and small letters are minor chords. In C major, I is C, IV is "
                      "F, V is G and vi is Am.",
        "does": "They let you describe a progression in any key with the same numbers, so you can move it to another key "
                "easily.",
        "next": "What is the home chord?"},
    "progression": {
        "label": "chord progression",
        "definition": "A chord progression is a list of chords played one after another, usually on repeat, like C, G, Am "
                      "and F.",
        "does": "It gives a song its backbone. Most songs are built from one or two progressions.",
        "next": "Give me a beginner chord progression in G major"},
    "key": {
        "label": "key",
        "definition": "A key is a family of chords that sound like they belong together, built around one home chord. In "
                      "the key of C major, the home chord is C.",
        "does": "It tells you which chords and notes will sound right together in a song.",
        "next": "What is the home chord?"},
    "major_minor": {
        "label": "major and minor chords",
        "definition": "Major chords and minor chords differ by one note: the middle note of a minor chord is one fret lower "
                      "than in the major chord.",
        "does": "That one note changes the feeling. Major chords sound bright and happy, and minor chords sound softer and "
                "a little sad.",
        "next": "Show me an Am chord"},
    "chord": {
        "label": "chord",
        "definition": "A chord is three or more notes played at the same time. On guitar you hold down some strings with "
                      "your fingers and strum, and the notes ring together.",
        "does": "It gives the harmony that goes under a song, and changing chords is what moves the song along.",
        "next": "What are the easiest beginner chords?"},
    "scale": {
        "label": "scale",
        "definition": "A scale is the set of notes a key uses, played in order. The C major scale is C, D, E, F, G, A and "
                      "B.",
        "does": "It gives a key its notes, and the chords of the key are built from those notes.",
        "next": "What is a key?"},
}

DEFAULT_SUGGESTIONS = ("home chord", "key", "open chord", "barre chord")


def suggestions_for(term):
    """Glossary terms that share a word with an unknown term, or the usual starting points."""
    words = set(term.lower().split())
    related = [g["label"] for g in GLOSSARY.values() if words & set(g["label"].lower().split())]
    return (related or list(DEFAULT_SUGGESTIONS))[:4]
