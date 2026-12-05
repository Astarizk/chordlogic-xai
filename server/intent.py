"""Reads a learner's message with rules: the intent, the key, the genre and the chords (the "intent-aware" part of
the platform). The model is never asked to classify a request; it only writes the chords and explanations of the
request the program has read.

Intents:
  chord_lookup             "Show me a C chord", "How do I play Bm?"        -> the chord dictionary, no model
  progression_generation   "Give me a progression in G major"              -> the evaluated two-step pipeline
                           "Give me a progression with D and E"            -> the model must use those chords
  progression_explanation  "Explain C G Am F", "Why does it sound sad?"    -> the explanation step, facts + checker
  next_chord               "What comes after C G Am?"                      -> the Stage 1 next-chord question
  concept                  "What does home mean?", "What does it do?"      -> the glossary's fixed answer, no model
                           "What is a G chord?"                            -> the dictionary and Music21, no model
  learner_note             "I know G, C and D", "I like country"           -> saved to session memory; a fixed reply
  help                     greetings, "how do I start?", an unknown term,  -> a fixed reply, no model
                           guitar messages with no task
  out_of_scope             "Who won the game?", "Make me a sandwich"       -> a fixed scope reply, no model
"""

# =====================================================================================================
# PLAIN-ENGLISH GUIDE
# -----------------------------------------------------------------------------------------------------
#   find_key()     "in G major", "A minor", "key of Em", "in D" -> "G major" / "A minor" / "E minor" / "D major"
#   find_chords()  the chord names of the message that are in the guitar dictionary (93 beginner chords)
#   infer_key()    the key that holds most of a progression's chords (when the learner names no key)
#   read_request() all of it -> a Request: the intent and everything the answer needs
# =====================================================================================================

import re
import unicodedata
from dataclasses import dataclass, field

import settings  # noqa: F401  (puts model_code/ on the import path first)

import chord_list_words as clw
import guitar_chords as gc
import theory_facts as tf

INTENTS = ("chord_lookup", "progression_generation", "progression_explanation", "next_chord", "concept", "learner_note",
           "help", "out_of_scope")
GENRES = ("pop", "rock", "country")
EXPLANATION_TYPES = ("function", "steps", "why", "role", "numeral")

NUMERAL = r"(?:b|#)?(?:VII|VI|IV|V|III|II|I|vii|vi|iv|v|iii|ii|i)(?:maj7|7)?"
_KEY_WORD_RE = re.compile(r"(?<![A-Za-z0-9#/])([A-Ga-g])(#|b|-sharp| sharp|-flat| flat)?\s?(major|minor|maj|min)\b",
                          re.I)
# A key name cannot be followed by another chord name: "in G D Em C" is a list of chords, not the key of G.
_KEY_SHORT_RE = re.compile(r"\b(?:in|key of|key)\s+(?:the\s+key\s+of\s+)?([A-G][#b]?)(m)?(?![A-Za-z0-9#/])"
                           r"(?!\s+[A-G][#b]?(?:maj7|m7|m|7)?(?:/[A-G][#b]?)?(?:\s|,|-|\?|\.|$))")
# "a chord progression of Bm" names the key B minor; "the progression of G, D and C" is a list of chords
_PROGRESSION_OF_RE = re.compile(r"\bprogressions?\s+(?:of|for|on|from)\s+([A-G][#b]?)(m)?(?![A-Za-z0-9#/])"
                                r"(?!\s*(?:[,–—-]|\band\b)?\s*[A-G][#b]?(?:maj7|m7|m|7)?(?:/[A-G][#b]?)?(?:\s|,|-|\?|\.|$))")
_NUMERAL_SEQ_RE = re.compile(rf"(?<![A-Za-z#]){NUMERAL}(?:\s*[-–—,]\s*{NUMERAL})+(?![A-Za-z0-9])")
_NUMERAL_ASK_RE = re.compile(rf"(?:\bnumeral\s+|\b(?:does|is)\s+(?:the\s+)?)({NUMERAL})(?![A-Za-z0-9])"
                             rf"|(?<![A-Za-z#])({NUMERAL})\s+(?:chord\s+)?(?:mean|stand|refer|point)")
_UNSUPPORTED_RE = re.compile(r"(?<![A-Za-z0-9#/])[A-G][#b]?(?:m|maj)?(?:add\d+|sus\d?|dim7?|aug|m7b5|6|9|11|13|°|\+)"
                             r"(?![A-Za-z0-9])")
# Only the question words ignore case: a chord name must keep its capital ("a" is not the chord A).
_FOCUS_RE = re.compile(rf"(?i:role of|purpose of|function of|job of|what does|why is|why does this progression include"
                       rf"|what part does|how does|what is)\s+(?i:the\s+)?({tf.CHORD})(?:\s+chord)?\b"
                       rf"(?=\s+(?:do|play|mean|used|fit|work|add|chord|in|here|$)|[?.!,]|$)")

_HELP_RE = re.compile(r"^\s*(?:hi|hello|hey|hola|kumusta|good (?:morning|afternoon|evening)|help|what can you do|"
                      r"thanks?|thank you)\b", re.I)
# ---- the scope check: is the message about guitar, chords or music theory? (read before any model call)
_MUSIC_RE = re.compile(r"\b(?:guitars?|acoustic|chords?|progressions?|frets?|fretboard|barres?|strum\w*|picking|capo|"
                       r"tun(?:e|es|ing)|scales?|keys?|music\w*|theory|songs?|riffs?|notes?|melod\w+|harmon\w*|rhythm|"
                       r"beats?|tempo|tabs?|tablature|strings?|finger\w*|numerals?|major|minor|tonic|dominant|"
                       r"subdominant|cadence|sounds?|mood|beginners?|new to this|starting out|just started|"
                       r"(?:guitar|hold a|use a) pick|plectrum|practi[cs]e|capos?|arpeggios?|octaves?|intervals?|triads?|"
                       r"pentatonic|diminished|augmented|suspended|modes?|modulation|tritone|syncopation|fingerstyle|"
                       r"hammer-?ons?|pull-?offs?|vibrato|palm mut\w+|time signature|metronome|timbre|dissonan\w+|"
                       r"consonan\w+|transpos\w+|voicings?|inversions?)\b", re.I)
_MORE_RE = re.compile(r"\b(?:tell me more|what else|go on|more please)\b", re.I)
_WHAT_TERM_RE = re.compile(r"^\s*(?:what(?:'s|s| is| are)|define|what does)\s+(?:an?\s+|the\s+)?"
                           r"([A-Za-z][A-Za-z' -]{1,30}?)(?:\s+mean)?\s*[?.!]*\s*$", re.I)
_NOT_A_TERM_RE = re.compile(r"\b(?:best|good|better|right|easiest|your|my|this|that|it)\b", re.I)
# ---- messages that need a direct reply of their own
_QUESTION_CLAUSE_RE = re.compile(r"(?:^|[,.;!?]\s*)(?:how|what|why|which|where|when|can you|could you)\b|"
                                 r"\basked? (?:what|how|why)\b", re.I)
_START_RE = re.compile(r"\b(?:start|begin|get started|starting)\b.*\b(?:learn\w*|guitar|playing)\b|"
                       r"\bhow (?:do|can|should) i (?:learn|start|begin)\b|\bwhere (?:do|should) i (?:start|begin)\b",
                       re.I)
_BEGINNER_RE = re.compile(r"\bteach me\b|\bi'?m (?:a |an )?(?:complete |total |absolute )?(?:beginner|newbie|new)\b|"
                          r"\bi am (?:a |an )?(?:complete |total |absolute )?(?:beginner|newbie|new)\b|"
                          r"\bno (?:\w+ ){0,2}(?:experience|knowledge|background|language)\b|\bnever played\b(?: before)?|"
                          r"\bwhere (?:do|should|can) i start\b|\bhelp me learn\b|"
                          r"\bi (?:don'?t|do not) know anything\b", re.I)
_FOLLOW_UP_KEY_RE = re.compile(r"^\s*(?:(?:and\s+)?(?:how|what) about|and(?:\s+in)?|in)\b\s*(?:in\s+)?(?:(?:the\s+)?key of\s+|the\s+)?"
                               r"([A-Ga-g](?:#|b)?)(m| major| minor| maj| min)?(?:\s+(?:then|instead|please|too))?\s*[?.!]*\s*$",
                               re.I)
_LONG_QUOTE_RE = re.compile(r"\"[^\"]*(?:\"|$)")
MAX_QUOTE_WORDS = 5  # a short quote is usually the term asked about ("own place relative to home?" has 5 words)
# Long guitar words a learner may mistype. Words like scale, finger and major stay out: too many real words are one
# letter away from them (stale, singer, mayor).
SPELL_WORDS = ("chord", "chords", "guitar", "guitars", "progression", "progressions", "barre", "fretboard", "strumming",
               "arpeggio", "tablature", "pentatonic")
MIN_SPELL_LETTERS = 5
# Real words one letter away from those, so "do my chores" is not read as a guitar question.
REAL_WORDS = frozenset("chore chores chard chards barge barges barrel barrels barred barren barry barrie barra".split())
# Mood words a learner may ask for. Each one is read as bright or sad, the only difference the key can show.
MOOD_WORDS = {**dict.fromkeys(("happy", "bright", "cheerful", "joyful", "upbeat", "hopeful", "uplifting"), "bright"),
              **dict.fromkeys(("sad", "melancholic", "melancholy", "gloomy", "dark", "sorrowful", "mournful", "somber",
                               "sombre", "depressing", "heartbroken"), "sad")}
_MOOD_RE = re.compile(rf"\b({'|'.join(MOOD_WORDS)})\b", re.I)
# "make it sadder": the word with -er, read as the plain mood word
MORE_MOOD_WORDS = {"sadder": "sad", "happier": "happy", "brighter": "bright", "darker": "dark", "gloomier": "gloomy",
                   "more cheerful": "cheerful", "more melancholic": "melancholic", "more upbeat": "upbeat"}
_MORE_MOOD_RE = re.compile(rf"\b({'|'.join(MORE_MOOD_WORDS)})\b", re.I)


def find_mood(text):
    """The mood word of a message ("sad", or "sad" for "sadder"), or None."""
    found = _MOOD_RE.search(text)
    if found:
        return found.group(1).lower()
    more = _MORE_MOOD_RE.search(text) if settings.V2 else None
    return MORE_MOOD_WORDS[more.group(1).lower()] if more else None
_CONFUSED_RE = re.compile(r"\b(?:don'?t|do not) (?:understand|get)\b|\bconfus\w*|\bwhat do you mean\b|\bi'?m lost\b|"
                          r"\bexplain (?:that|it) again\b", re.I)
_GROUP_WORDS = (("barre", r"barre|bar"), ("seventh", r"7th|seventh"), ("minor", r"minor"), ("major", r"major"),
                ("easy", r"open|easy|easiest|simple|simplest|beginner|first"))
_GROUP_RES = [(name, re.compile(rf"\b(?:{rx})\b[\w ]{{0,20}}\bchords\b", re.I)) for name, rx in _GROUP_WORDS]
# "Show me a barre chord", "show a barre": one chord of that type. Not "a minor chord", where "a" could be the chord A.
_ONE_OF_GROUP_RES = [(name, re.compile(rf"\b(?:an?|one)\s+(?:{rx})(?:\s+chord\b|\s*[.!?]?\s*$)", re.I))
                     for name, rx in _GROUP_WORDS if name in ("barre", "seventh", "easy")]
_LIST_ASK_RE = re.compile(r"\b(?:examples?|list|all|some|show|display|give me|how do i play|easiest|simplest)\b", re.I)
_EASY_ASK_RE = re.compile(r"\b(?:which|what) chords?\b.*\b(?:easy|easiest|first|start|beginners?)\b", re.I)
# ---- chord list questions ("Show me all the chords", "what are the hard chords?"). The words are in chord_list_words.py.
_LIST_TYPO_TARGETS = ("chord", "chords")
_LIST_TYPO_SKIP = frozenset(("chorus",))  # a real word one letter away from "chords"
# "What are 7th chords?", "What is a chord?": what they ARE, left to the concept answer
_WHAT_IS_RE = re.compile(r"^(?:what\s+is|what\s+are|whats|what\s+s)\s+(.*)$")
# "a barre chord", "one minor chord": one chord of a type, left to the examples answer (CHORD_GROUPS in tutor.py)
_ONE_CHORD_RE = re.compile(r"\b(?:a|an|one)\s+(?:\w+\s+){0,2}chord\b(?!\s+list)")
# A key in a list question counts only with these words ("all chords in G"). "Give me chords in G" is a progression.
_KEY_LIST_WORDS = ("all", "every", "list", "which", "what")
# version 2: "show me the chords in A minor" and "I want to learn the chords in G" ask for the list too
_KEY_LIST_WORDS_V2 = ("show", "see", "display", "learn", "teach")
# version 2: "hard chord recommendation", "suggest some difficult chords", "and then?" also ask for a list
_LIST_WORDS_V2 = ("recommend", "recommends", "recommended", "recommendation", "recommendations", "suggest", "suggests",
                  "suggested", "suggestion", "suggestions", "idea", "ideas", "then", "good")
_FILLER_WORDS = frozenset(
    "a about again am an and are at be can could do does explain fretbot for good hello help hey hi hola how i im in is it "
    "kumusta me more morning afternoon evening much my next of on please po simple simpler simply so tell thank thanks "
    "that the there these this those to u what whats when why with you your comes come after means mean feel feels sad "
    "happy bright make lot give show play something anything one suggest recommend important work works used use "
    "matter called go else have said".split())
_CONCEPT_ASK_RE = re.compile(r"\b(?:means?|meaning|define|definition|relative to|understand)\b", re.I)
# ---- progression requests: a word for a progression, or a verb that makes one and something to make
_PROGRESSION_ASK_RE = re.compile(r"\b(?:progressions?|chords? (?:for|to|in)|chord (?:changes|sequence|pattern)|"
                                 r"go (?:well )?together|(?:songs?|music|tunes?|pieces?) in)\b", re.I)
# "What chords go with G?", "Which chords go well with Am?": a progression in that chord's key
_GOES_WITH_RE = re.compile(rf"\b(?:chords?|what|which)\b.{{0,20}}?\bgo(?:es)? (?:well |nicely |best )?with "
                           rf"({tf.CHORD})(?![A-Za-z0-9#/])", re.I)
_BUILD_RE = re.compile(r"\b(?:give me|suggest|recommend|generate|create|make (?:me|us|a|an|some)|write|compose|"
                       r"practi[cs]e|what (?:can|should|could) i play)\b", re.I)
_BUILD_OBJECT_RE = re.compile(r"\b(?:chords?|songs?|riffs?|tunes?|something|anything|one)\b", re.I)
_USE_CHORDS_RE = re.compile(r"\b(?:use|uses|using|with|include|includes|including|contains?|containing|around|"
                            r"featur\w+)\b", re.I)
# "with" must name a chord close to "progression": "a progression in any key with the same numbers" uses no chords
_USES_CHORDS_RE = re.compile(rf"(?i:progressions?\b.{{0,40}}?\b(?:use|uses|using|with|include|includes|including|"
                             rf"contains?|containing|around|featur\w+)|\b(?:use|using|with|include|including)\b.{{0,60}}?"
                             rf"\bprogressions?\b)(?:\s+(?i:the\s+|chords?\s+))*\s*(?-i:{tf.CHORD})(?![A-Za-z0-9#/])|"
                             rf"(?i:\b(?:use|using|with|include|including)\b)\s+(?i:the\s+|chords?\s+)*(?-i:{tf.CHORD})"
                             rf"(?![A-Za-z0-9#/]).{{0,60}}?(?i:\bprogressions?\b)")
_ABOUT_CHORDS_RE = re.compile(r"\b(?:explanation|meaning|analysis|breakdown)\b", re.I)
MAX_REQUIRED_CHORDS = 7  # room for the home chord in a progression of at most 8
_NEXT_RE = re.compile(r"\b(?:next chord|what comes (?:next|after)|comes next|what (?:chord )?(?:should|could|would|can)"
                      r" (?:come|go|follow)|follows?|after|predict|continue)\b", re.I)
# Version 2 (settings.V2) also reads "what's next", "and then?" and "what now?" as next-chord questions
_NEXT_V2_RE = re.compile(_NEXT_RE.pattern[:-3] + r"|what'?s next|what is next|then what|what now|next one|play next|"
                         r"and then(?=\s*[?.!]*\s*$))\b", re.I)
# A short follow-up of the last answer: "how do I play it?", "make it sadder", "the minor one", "an easier one".
# It counts as a guitar message only when there is a last answer to follow.
_FOLLOW_UP_RE = re.compile(r"\b(?:it|this|that|these|those|them|one|ones|version|again|another|instead|more|else|"
                           r"easier|harder|simpler|sadder|happier|brighter|darker|slower|faster|next|then)\b", re.I)
MAX_FOLLOW_UP_WORDS = 10
# Version 2: "a G# chord progression": the chord right before "chord progression" names the key
_CHORD_PROGRESSION_KEY_RE = re.compile(r"(?<![A-Za-z0-9#/])([A-G][#b]?)(m)?\s+chord\s+progressions?\b")
# Version 2: "give me another one", "one more", "a different one": a new progression in the same key as the last one
_ANOTHER_RE = re.compile(r"\b(?:another|one more|different|new|again|else|similar)\b", re.I)
# Version 2: "explain the progression", "explain these chords": the progression of the last answer
_THE_PROGRESSION_RE = re.compile(r"\b(?:the|that|this|my|your|these|those) (?:progression|chords)\b", re.I)
_CHORD_WORD_RE = re.compile(r"\bchords?\b", re.I)
# Version 2: "What key is Bm in?", "Which key does G7 belong to?": a question about one chord's keys
_WHAT_KEY_RE = re.compile(r"\b(?:what|which)\s+keys?\b", re.I)
# Version 2: "Is Bm a hard chord?", "how hard is F", "what level is C#m": a question about one chord's level
_HOW_HARD_RE = re.compile(r"\b(?:is|are)\b.*\b(?:hard|difficult|easy|tough|beginner)\b|"
                          r"\bhow (?:hard|difficult|easy|tough)\b|\blevel\b", re.I)

# Version 2 teacher advice. The model answers these with facts the program works out (tutor.do_advice).
# "Bm is too hard. What can I play instead?": an easier chord with the same job
_EASIER_CHORD_RE = re.compile(r"\btoo (?:hard|difficult|tough)\b|\bcan'?t play\b|\bcannot play\b|\binstead\b|"
                              r"\beasier (?:chord|one|version|way)\b|\balternative\b|\breplace\b|\bsubstitute\b|"
                              r"\bswap\b", re.I)
# "How do I switch from G to C faster?", "changing between Am and F"
_SWITCH_RE = re.compile(r"\b(?:switch|chang|mov|go|get|transition)\w*\b[^.?!]*\b(?:from|between)\b", re.I)
# "Which chords in G major should I learn first?"
_LEARN_FIRST_RE = re.compile(r"\b(?:learn|practi[cs]e|start|begin|play)\w*\b[^.?!]*\bfirst\b|"
                             r"\bwhere (?:should|do) I (?:start|begin)\b", re.I)
# "Why does Em sound sad in G major?"
_WHY_CHORD_RE = re.compile(r"\bwhy (?:does|do|is|would|can)\b", re.I)
# "What is the job of the V chord here?"
_JOB_NUMERAL_RE = re.compile(rf"\b(?:job|role|function|purpose|use)\s+of\s+(?:the\s+)?({NUMERAL})(?![A-Za-z0-9])")
# "Why does D lead back to G?": G is the home chord, so the key is G major
_RESOLVE_TO_RE = re.compile(rf"\b(?:leads?|go(?:es)?|resolves?|moves?|pulls?|returns?)\b[^.?!]*?\bto (?:the )?"
                            rf"({tf.CHORD})(?![A-Za-z0-9#/])")
# "Make it easier" after a progression
_EASIER_FOLLOW_RE = re.compile(r"\b(?:easier|simpler|more easy|less (?:hard|difficult)|too (?:hard|difficult))\b",
                               re.I)
# "the minor one", "a seventh version": the last chord shown, with another quality
_QUALITY_SWITCH_RE = re.compile(r"\b(minor|major|7th|seventh)\b", re.I)
QUALITY_SUFFIX = {"minor": "m", "major": "", "7th": "7", "seventh": "7"}
_EXPLAIN_RE = re.compile(r"\b(?:explain|why|what job|jobs?|function|role|analy[sz]e|analysis|step[- ]by[- ]step|"
                         r"break (?:it|this|these|that)? ?down|what does|mean|how do these|how does|sounds?|feel|mood|"
                         r"theory|harmon\w*|purpose|work together)\b", re.I)
_PROGRESSION_RE = re.compile(r"\b(?:progressions?|chords? for|song|give me|suggest|recommend|generate|create|make|"
                             r"practi[cs]e|write|compose|go (?:well )?together)\b", re.I)
_LOOKUP_RE = re.compile(r"\b(?:show|how (?:do|to|can|would|should) (?:i |you )?play|how is .{1,20} played|finger\w*|"
                        r"shapes?|diagram|display|look like|play the)\b", re.I)
_STATEMENT_RE = re.compile(r"\bI(?:'m| am| know| can play| already play| have learned| learned| like| love| prefer|"
                           r" enjoy| mostly play| can't| cannot| can not| don't| want| would like| need)\b")
_THIS_RE = re.compile(r"\b(?:it|this|that|these|those|them)\b", re.I)
# "I want to play ... that starts with Bm and the rest is G": the learner describes a progression to build
_BUILD_CUE_RE = re.compile(r"\b(?:start(?:s|ing)?|begin(?:s|ning)?) (?:with|on)\b|\bthen\b|\b(?:the )?rest\b", re.I)
_STARTS_WITH_RE = re.compile(rf"\b(?:start(?:s|ing)?|begin(?:s|ning)?) (?:with|on) (?:an? |the )?({tf.CHORD})"
                             rf"(?![A-Za-z0-9#/])")
_WANT_RE = re.compile(r"\bI(?: want| would like|'d like| need)\b")
# "I want to play Bm", "I need help with F": a wish that names a chord or a key is a task, not only a note
# (version 2 only; the goal is still saved to session memory)
_WISH_RE = re.compile(r"\bI(?: want| would like|'d like| need| wanna)\b|\b(?:help|teach) me\b|\bcan I learn\b", re.I)
# concept questions ("What is a chord?", "What does 'relative to home' mean?"): answered by friendly.py's rule texts
CONCEPTS = (  # (id, pattern); ids are glossary.GLOSSARY's; the most specific terms come first
    ("capo", r"\bcapos?\b"),
    ("slash", r"\bslash chords?\b|\bbass notes?\b"),
    ("barre", r"\bbarre|\bbar chords?"),
    ("open", r"\bopen (?:chord|shape|string)s?"),
    ("seventh", r"\bseventh|\b7th\b|\b7 chords?"),
    ("relative", r"\brelative (?:minor|major)\b|\bsubmediant\b"),
    ("subdominant", r"\bsubdominant\b|moves? away|away from home|pre-?dominant"),
    ("dominant", r"\bdominant\b"),
    ("cadence", r"\bcadences?\b"),
    ("home", r"relative to home|place relative|home chord|\bhome\b|\btonic\b|comes? to rest|\bresol(?:ve|ution)"),
    ("tension", r"\btension\b|lean forward|wants? to (?:go|resolve)|\bpulls?\b"),
    ("color", r"\bcolou?r\b|subtonic|\bmediant\b"),
    ("outside", r"borrowed|outside (?:of )?the key|chromatic"),
    ("numerals", r"roman numerals?|\bnumerals?\b|the (?:numbers|letters) (?:in|after)|\(i\b|\(I\b"),
    ("progression", r"what(?:'s|s| is| are)(?: a| the)? (?:chord )?progressions?\b|progressions? mean|meaning of (?:a |the )?"
                    r"(?:chord )?progression"),
    ("key", r"what(?:'s|s| is| does)(?: a| the)? key\b|what key means|\bkeys? mean|meaning of (?:a |the )?key\b"),
    ("major_minor", r"(?:minor|major) chords?\b(?! progression)|difference between (?:a )?(?:major|minor)"),
    ("chord", r"what(?:'s|s| is| are)(?: a)? chords?\b(?! progression)|what does chord mean|meaning of (?:a |the )?chord\b"),
    ("scale", r"\bscales?\b"),
)
_CONCEPT_RES = [(cid, re.compile(rx, re.I)) for cid, rx in CONCEPTS]
_ASK_RE = re.compile(r"\b(?:what|whats|explain|meaning|means?|define|definition|tell me about|don'?t (?:know|understand|"
                     r"get)|do not (?:know|understand|get)|confus\w*|simpl\w*|why)\b|\?", re.I)
_GENERATE_RE = re.compile(r"\b(?:give me|suggest|recommend|generate|create|make me|write|compose)\b", re.I)
_SUBJECT_RE = re.compile(r"\b[Ww]hat(?:'s|s| is| are| does)\s+(?:an?\s+|the\s+)?"  # "A minor" before the chord "A"
                         rf"(?:([A-G])(#|b|-sharp| sharp|-flat| flat)?\s?(major|minor)\b|({tf.CHORD})(?![A-Za-z0-9#/]))")
_STEPS_RE = re.compile(r"step[- ]by[- ]step|\bsteps?\b|one step|walk me through", re.I)
_WHY_RE = re.compile(r"\bwhy\b|\bsounds?\b|\bfeel\w*|\bmood\b", re.I)


@dataclass
class Request:
    intent: str
    key: str | None = None
    key_source: str = "none"            # text / request / inferred / session / memory / default / none
    genre: str | None = None
    chords: list[str] = field(default_factory=list)
    focus: str | None = None            # the one chord a question is about
    numeral: str | None = None
    explanation_type: str = "function"
    unsupported: list[str] = field(default_factory=list)
    uses_last: bool = False             # "explain it": the progression of the previous answer
    concepts: list[str] = field(default_factory=list)  # CONCEPTS ids the message asks about
    subject: str | None = None          # "What is an A minor?" -> "Am" (the chord asked about)
    subject_key: str | None = None      # ... and "A minor" when it was named like a key
    must_include: list[str] = field(default_factory=list)  # "a progression with D and E": chords the answer must use
    starts_with: str | None = None      # "... that starts with Bm": the chord the progression should start on
    chord_group: str | None = None      # "examples of barre chords": which list of chords to show ("list" = chord library)
    chord_filter: dict | None = None    # the chord list filters (find_chord_list): level, type, shape and key
    topic: str | None = None            # a help message with its own reply: "start", "confused" or "unknown_term"
    term: str | None = None             # the word FretBot does not know ("What is a tritone?")
    follow_up: bool = False             # "What does it do?": the concept of the previous answer
    key_follow_up: bool = False         # "How about A major?": the same concept in another key
    mood: str | None = None             # "a happy progression": the mood word, read on the progression route only
    easier: bool = False                # "Make it easier" after a progression (version 2)
    advice: str | None = None           # version 2 teacher advice: easier_chord, switch, learn_first, why_chord, need_key
    also_show: str | None = None        # version 2: "Show me C and give me a progression in D": the chord to show too
    junk: list[str] = field(default_factory=list)  # version 2: words like $"#1*#Am that are not clean chord names
    another: bool = False               # version 2: "give me another one" after a progression (same key, new chords)
    chord_ask: str | None = None        # version 2: a lookup that asks "key" (what key is it in) or "level" (is it hard)


# Version 2: "c chord pls", "g7 chord": a chord name typed in lowercase, right before the word "chord". A lone "a" is
# left alone, because "a chord" is the article ("am chord" and "a7 chord" are chords).
_LOWER_CHORD_RE = re.compile(r"(?<![A-Za-z0-9#/])([a-g])(#|b)?(maj7|m7|m|7)?(?=\s+chords?\b)")


# "how to play bm", "teach me the em": a chord name right after play, learn, show me or teach me
_LOWER_AFTER_VERB_RE = re.compile(r"\b((?:play|learn|show me|teach me)\s+(?:the\s+)?)([a-g])(#|b)?(maj7|m7|m|7)?"
                                  r"(?![A-Za-z0-9#/'])")


# "a chord progression of g#", "the key of bb": a key name in lowercase right after these words
_LOWER_KEY_RE = re.compile(r"\b((?:progressions?\s+(?:of|in|for|on)|key of)\s+)([a-g])(#|b)?(m)?(?![A-Za-z0-9#/'])")


def capitalize_chord_names(text):
    def fix(m):
        if m.group(1) == "a" and not (m.group(2) or m.group(3)):
            return m.group(0)
        return m.group(1).upper() + (m.group(2) or "") + (m.group(3) or "")

    def fix_after_verb(m):
        if m.group(2) == "a" and not (m.group(3) or m.group(4)):
            return m.group(0)  # "play a song", "a progression for a beginner"
        return m.group(1) + m.group(2).upper() + (m.group(3) or "") + (m.group(4) or "")
    text = _LOWER_AFTER_VERB_RE.sub(fix_after_verb, _LOWER_CHORD_RE.sub(fix, text))
    return _LOWER_KEY_RE.sub(fix_after_verb, text)


# ---- version 2: FretBot answers only in English -------------------------------------------------------------------
_LANGUAGES = ("japanese|nihongo|chinese|mandarin|cantonese|korean|tagalog|filipino|bisaya|cebuano|ilocano|spanish|"
              "french|german|italian|portuguese|russian|arabic|hindi|thai|vietnamese|indonesian|malay|dutch|turkish|"
              "polish|greek|hebrew|swedish|norwegian|danish|finnish|ukrainian|bengali|urdu|tamil|persian|farsi|swahili")
# "in Japanese", "to Tagalog", "Korean translation", "translate", "en español". Not "a Spanish guitar" or
# "in Japanese style": those are about music.
_OTHER_LANGUAGE_RE = re.compile(
    rf"\b(?:in|into|to|speak|speaking|answer|reply|write)\s+(?:the\s+|in\s+)?(?:{_LANGUAGES})\b"
    r"(?!\s+(?:style|guitar|scales?|music|modes?|sound|feel|flavou?r|songs?|progressions?|chords?))|"
    rf"\b(?:{_LANGUAGES})\s+(?:language|translation|version|please)\b|\btranslat(?:e|ed|ing|ion|ions)\b|"
    r"\b(?:other|another|different) languages?\b|\bin my (?:own )?language\b|"
    r"\ben (?:español|espanol|français|francais|inglés|ingles)\b|\bauf deutsch\b|\bsa tagalog\b", re.I)
# Letters whose names start with these are fine. Any other letter (Japanese, Chinese, Korean, Cyrillic, Greek, Arabic,
# Thai and others) is another script.
_LATIN_LETTER_NAMES = ("LATIN", "FEMININE ORDINAL", "MASCULINE ORDINAL", "MICRO SIGN")


def has_non_latin(text):
    """True if the text has a letter that is not a Latin letter ("コード", "аккорд", "和弦")."""
    return any(ch.isalpha() and not unicodedata.name(ch, "").startswith(_LATIN_LETTER_NAMES) for ch in text)


def asks_other_language(text):
    """True for a message in another script, or one that asks for another language ("in Japanese", "translate")."""
    return has_non_latin(text) or bool(_OTHER_LANGUAGE_RE.search(text))


# ---- version 2: chord names with junk stuck to them ----------------------------------------------------------------
# A chord name in the message must be a clean name: G#, C#m, F#m7, D/F#, Bb. A word with symbols or numbers stuck to
# a chord letter ($"#1*#Am, Am123, ##G, G#$) is not a chord, and neither is a word made only of symbols ($#@).
_JUNK_SYMBOLS = set("$%^&*@#~|\\<>{}[]=+_`\"")
_TOKEN_SPLIT_RE = re.compile(r"[\s,–—]+|(?<=[A-Za-z0-9#])-(?=[A-Za-z])")
_EDGE_PUNCT = ".,!?;:'\"()“”‘’"
# Real chord names outside the study's list (E5, C7#9, G13, Dsus4) are not junk: they get the "not in my list" reply.
_OTHER_CHORD_NAME_RE = re.compile(r"[A-G][#b]?(?:m|maj|min|dim|aug|sus|add)?\d{1,2}(?:[#b]\d{1,2}|sus\d|add\d{1,2})*"
                                  r"(?:/[A-G][#b]?)?")


_STUCK_SIGNS = set("#/!?;:")


def junk_chord_tokens(text):
    """The words of the message that look like a chord name with junk stuck to it, or are only symbols."""
    junk = []
    for raw in _TOKEN_SPLIT_RE.split(text):
        token = raw.strip(_EDGE_PUNCT)
        if not token or tf.CHORD_RE.fullmatch(token) or _UNSUPPORTED_RE.fullmatch(token) \
                or _OTHER_CHORD_NAME_RE.fullmatch(token):
            continue
        letter = bool(re.search(r"[A-G]", token))
        digit = any(ch.isdigit() for ch in token)
        symbols = any(ch in _JUNK_SYMBOLS for ch in token)
        only_symbols = not any(ch.isalnum() for ch in token)
        # #Am, Am$, C##, G!x, D//F#, an emoji stuck to a chord: a sign inside the word that a chord name does not have
        stuck = any(not ch.isalnum() and (ch in _STUCK_SIGNS or ch in _JUNK_SYMBOLS or
                                          unicodedata.category(ch).startswith("S")) for ch in token)
        if (stuck and (letter or digit)) or (symbols and only_symbols) or (letter and digit):
            junk.append(raw)
    return junk


def without_junk(text, junk):
    """The text with the junk words blanked out."""
    for token in junk:
        text = text.replace(token, " ", 1)
    return re.sub(r"\s{2,}", " ", text).strip()


def normalize(text):
    return text.replace("♯", "#").replace("♭", "b").replace("–", "-").replace("—", "-").replace("’", "'").strip()


def _key_name(root, acc, mode):
    acc = {"": "", "#": "#", "b": "b"}.get(
        (acc or "").strip().lower().replace("-", "").replace("sharp", "#").replace("flat", "b"), "")
    mode = "minor" if mode.lower().startswith("min") or mode == "m" else "major"
    name = f"{root.upper()}{acc} {mode}"
    return name if f"{root.upper()}{acc}" in tf.PITCH_CLASS else None


def find_keys(text):
    """Every key the text names, in order: [(key name, (start, end) of the words)]. "A minor" named twice is two
    entries, so none of its letters is later read as the chord A."""
    hits = [(_key_name(m.group(1), m.group(2), m.group(3)), m.span()) for m in _KEY_WORD_RE.finditer(text)]
    taken = [s for _, s in hits]
    for m in [*_KEY_SHORT_RE.finditer(text), *_PROGRESSION_OF_RE.finditer(text)]:
        if not any(a < m.end() and m.start() < b for a, b in taken):
            hits.append((_key_name(m.group(1)[0], m.group(1)[1:], "minor" if m.group(2) else "major"), m.span()))
    return sorted([h for h in hits if h[0]], key=lambda h: h[1][0])


def find_key(text):
    """(key name, (start, end) of the words that named it) of the first key in the text, or (None, None)."""
    keys = find_keys(text)
    return keys[0] if keys else (None, None)


def without_keys(text, keys):
    """The text with every key phrase blanked out (same length, so positions stay valid)."""
    for _, (a, b) in keys:
        text = text[:a] + " " * (b - a) + text[b:]
    return text


def find_concepts(text):
    return [cid for cid, rx in _CONCEPT_RES if rx.search(text)]


def find_subject(text):
    """("Am", "A minor") for "What is an A minor?", ("C", None) for "What is a C chord?", else (None, None)."""
    m = _SUBJECT_RE.search(text)
    if not m:
        return None, None
    if m.group(4):
        return (m.group(4), None) if gc.shape(m.group(4)) else (None, None)
    key = _key_name(m.group(1), m.group(2), m.group(3))
    if not key:
        return None, None
    chord = tf.key_chord_names(key, tf.KEY_CHORDS)[0]
    return (chord, key) if gc.shape(chord) else (None, None)


def find_genre(text):
    m = re.search(r"\b(pop|rock|country)\b", text, re.I)
    return m.group(1).lower() if m else None


def find_chords(text):
    """The dictionary chords named in the text, in order. A capital A that starts a sentence ("A good progression")
    and the note names of strings ("the E string") are not chords."""
    out = []
    for m in tf.CHORD_RE.finditer(text):
        name, before, after = m.group(0), text[:m.start()], text[m.end():]
        if name == "A" and re.search(r"(?:^|[.!?]\s+)$", before) and re.match(r"\s+[a-z]", after) \
                and not re.match(r"\s+chord\b", after):
            continue
        if re.match(r"\s+strings?\b", after):
            continue
        if settings.V2 and name == "Am" and re.match(r"\s+I\b", after):
            continue  # "Am I playing it right?": the words "am I", not the chord Am
        if gc.shape(name):
            out.append(name)
    return out


def numerals_to_chords(seq, key):
    """'I - V - vi - IV' in G major -> ['G', 'D', 'Em', 'C'] (diatonic numerals only; None if one is not)."""
    names = {tf.chord_numeral(c, key): c for c in
             tf.key_chord_names(key, tf.KEY_CHORDS) + tf.key_chord_names(key, tf.KEY_SEVENTHS)}
    parts = re.split(r"\s*[-,]\s*|\s+", seq.strip()) if settings.V2 else re.split(r"\s*[-,]\s*", seq)
    chords = [names.get(n.strip()) for n in parts]
    return chords if all(chords) else None


MAJOR_TONICS = ("C", "G", "D", "A", "E", "B", "F#", "Db", "Ab", "Eb", "Bb", "F")
MINOR_TONICS = ("A", "E", "B", "F#", "C#", "G#", "Eb", "Bb", "F", "C", "G", "D")


def infer_key(chords):
    """The key holding the most chords; ties go to the key whose tonic chord opens the progression, then ends it,
    then to the mode of the first chord."""
    first_minor = bool(re.match(r"^[A-G][#b]?m(?!aj)", chords[0]))

    def score(key):
        tonic = tf.key_chord_names(key, tf.KEY_CHORDS)[0]
        same = lambda c: tf.PITCH_CLASS[tf.CHORD_PARTS_RE.match(c).group(1)] == tf.PITCH_CLASS[tonic.rstrip("m")] \
            and (c.rstrip("7").endswith("m") and "maj" not in c) == tonic.endswith("m")  # noqa: E731
        return (sum(tf.in_key(c, key) for c in chords), same(chords[0]), same(chords[-1]),
                key.endswith("minor") == first_minor)

    keys = [f"{t} major" for t in MAJOR_TONICS] + [f"{t} minor" for t in MINOR_TONICS]
    return max(keys, key=score)


def _content_words(text):
    return [w for w in re.findall(r"[a-z']+", text.lower().replace("'", "")) if w not in _FILLER_WORDS]


def one_letter_off(word, target):
    """True if the word is the target with one letter changed, missing or extra, or two neighbours swapped."""
    if word == target or abs(len(word) - len(target)) > 1:
        return False
    if len(word) == len(target):
        wrong = [i for i in range(len(word)) if word[i] != target[i]]
        return len(wrong) == 1 or (len(wrong) == 2 and wrong[1] == wrong[0] + 1
                                   and word[wrong[0]] == target[wrong[1]] and word[wrong[1]] == target[wrong[0]])
    short, long = sorted((word, target), key=len)
    return any(long[:i] + long[i + 1:] == short for i in range(len(long)))


def misspelled_music_words(text):
    """The guitar words a message seems to mistype: "chrod" -> ["chord"]. Words under 5 letters are too easy to confuse."""
    found = []
    for word in re.findall(r"[a-z]+", text.lower()):
        if len(word) >= MIN_SPELL_LETTERS and word not in REAL_WORDS and word not in SPELL_WORDS:
            found += [target for target in SPELL_WORDS if one_letter_off(word, target)]
    return list(dict.fromkeys(found))


def without_long_quotes(text):
    """The message without long quoted text, such as FretBot's own answer pasted back. Short quotes stay, because they
    are usually the term asked about, and so does a quoted list of chords. If nothing useful is left without the quote
    ("what does ... mean"), the quote is the question, so it is read after all."""
    def keep(quote):
        words = quote.strip('"').replace(",", " ").replace("-", " ").split()
        return len(words) <= MAX_QUOTE_WORDS or all(tf.CHORD_RE.fullmatch(w) for w in words)

    plain = text.replace("“", '"').replace("”", '"')
    kept = _LONG_QUOTE_RE.sub(lambda m: m.group(0) if keep(m.group(0)) else " ", plain).strip()
    return kept if _content_words(kept) else plain


def is_beginner_ask(text):
    """"Teach me", "I'm new", "never played before": the first-steps guide. Other words must be about guitar, so "teach
    me math" and "I'm new to the city" stay out of scope."""
    found = _BEGINNER_RE.search(text)
    if not found:
        return False
    rest = _BEGINNER_RE.sub(" ", text)
    return bool(_MUSIC_RE.search(rest)) or not _content_words(rest)


def read_key_follow_up(text):
    """"How about A major?" -> ("A major", False); "and in G" -> ("G major", True). The flag says the words could also
    be a chord name ("how about D"). (None, False) if the message is not this kind of follow-up."""
    found = _FOLLOW_UP_KEY_RE.match(text)
    if not found:
        return None, False
    root, mode = found.group(1), (found.group(2) or "").strip().lower()
    key = _key_name(root[0], root[1:], "minor" if mode in ("m", "minor", "min") else "major")
    return key, mode in ("", "m")


def asks_for_progression(text, key=None):
    """"Give me a progression", "Write a song in G": the learner wants a progression written."""
    return bool(_PROGRESSION_ASK_RE.search(text) or (_BUILD_RE.search(text) and (key or _BUILD_OBJECT_RE.search(text))))


def find_chord_group(text):
    """"Show me examples of barre chords" -> "barre"; "Which chords are easy?" -> "easy"; "What are minor chords?" asks
    what they are, so it is left to the concept answer."""
    if _PROGRESSION_ASK_RE.search(text):
        return None
    if _EASY_ASK_RE.search(text):
        return "easy"
    if _LIST_ASK_RE.search(text):
        for name, rx in _GROUP_RES + _ONE_OF_GROUP_RES:
            if rx.search(text):
                return name
    return None


def _list_words(text):
    """The message in lowercase words, with typos of "chord"/"chords" ("chrods", "cords") and of the longer filter
    words ("beginer", "dificult") fixed."""
    words = re.sub(r"[^a-z0-9#/ -]+", " ", text.lower()).replace("-", " ").split()
    known = {w for group in (clw.CHORD_WORDS, clw.LIST_WORDS) for w in group}
    for group in (*clw.LEVEL_WORDS.values(), *clw.TYPE_WORDS.values(), *clw.SHAPE_WORDS.values()):
        known.update(w for phrase in group for w in phrase.split())
    long_targets = [w for w in known if len(w) >= 6 and w.isalpha()]
    swap_targets = [w for w in known if len(w) >= 4 and w.isalpha()]
    fixed = []
    for word in words:
        if word not in known and word not in REAL_WORDS and word not in _LIST_TYPO_SKIP and len(word) >= 4:
            if any(one_letter_off(word, t) or _two_letters_swapped(word, t) for t in _LIST_TYPO_TARGETS):
                word = "chords"
            else:
                word = next((t for t in long_targets if len(word) >= 6 and one_letter_off(word, t)),
                            next((t for t in swap_targets if _two_letters_swapped(word, t)), word))
        fixed.append(word)
    return " " + " ".join(fixed) + " "


def _two_letters_swapped(word, target):
    """True for "lsit" and "list": the same letters with two next to each other swapped."""
    if len(word) != len(target) or word == target:
        return False
    diff = [i for i, (a, b) in enumerate(zip(word, target)) if a != b]
    return (len(diff) == 2 and diff[1] == diff[0] + 1 and word[diff[0]] == target[diff[1]]
            and word[diff[1]] == target[diff[0]])


def _has(words, phrase):
    return f" {phrase} " in words


def _first_match(words, table):
    """The key of the first entry in table whose words appear, longest phrases first ("minor 7th" before "minor")."""
    phrases = sorted(((p, k) for k, group in table.items() for p in group), key=lambda pk: -len(pk[0]))
    return next((k for p, k in phrases if _has(words, p)), None)


def find_chord_list(text, key=None):
    """A request to see a list of chords, read with the words in chord_list_words.py, or None.

    Returns the filters: {"level": 1/2/3 or None, "type": "", "m", "7", "m7", "maj7", "slash" or None,
    "shape": "open"/"barre" or None, "key": the key named or None}. No filter = all 60 chords.
    Examples: "Show me all the chords" -> no filter; "what are the hard chords?" -> level 3; "difficult chords"
    -> level 3; "all 7th chords" -> type 7; "list all chords in G" -> key G major.
    Not a list: progressions, songs, "what goes with Am", "explain ...", "how do I play F", "a barre chord" and
    "what are 7th chords?" (that asks what they are)."""
    if settings.V2:
        text = re.sub(r"\bI'd\b", "I would", text, flags=re.I)  # "I'd like to see the barre chords"
        text = re.sub(r"\bhow about\b", "what about", text, flags=re.I)  # "how about harder chords?"
        # "both easy and hard", "easiest vs hardest", "from easiest to hardest", "eazy": the level words made plain
        text = re.sub(r"\b(?:eazy|ezy)\b", "easy", text, flags=re.I)
        text = re.sub(r"\beasyest\b", "easiest", text, flags=re.I)
        text = re.sub(r"\bdiff?icult?\b", "difficult", text, flags=re.I)
        text = re.sub(r"\b(?:vs|versus)\b\.?", "and", text, flags=re.I)
        text = re.sub(r"\bboth\b", " ", text, flags=re.I)
        text = re.sub(r"\bfrom (?:the )?(?:easiest|easy|simplest) to (?:the )?(?:hardest|hard|most difficult)\b",
                      "easy medium hard", text, flags=re.I)
        if _first_match(_list_words(text), clw.LEVEL_WORDS):
            text = re.sub(r"\bones\b", "chords", text, flags=re.I)  # "harder ones?"
    words = _list_words(text)
    if not any(_has(words, w) for w in clw.CHORD_WORDS) and not _has(words, "chord list"):
        return None
    if any(_has(words, w) for w in clw.NOT_A_LIST):
        return None
    if _has(words, "how") and not _has(words, "how many"):
        return None
    level = _first_match(words, clw.LEVEL_WORDS)
    # "a barre chord" asks for examples of one type (CHORD_GROUPS). "a difficult chord" names a level, so it gets the
    # list of that level. Level 1 words ("an easy chord") keep the examples answer.
    if _ONE_CHORD_RE.search(words) and not (settings.V2 and level in (2, 3)):
        return None
    kind = _first_match(words, clw.TYPE_WORDS)
    shape = _first_match(words, clw.SHAPE_WORDS)
    what_is = _WHAT_IS_RE.match(words.strip())
    if what_is and level is None:
        rest = set(what_is.group(1).split()) - {"a", "an", *clw.CHORD_WORDS}
        type_words = {w for group in (*clw.TYPE_WORDS.values(), *clw.SHAPE_WORDS.values()) for p in group
                      for w in p.split()}
        if rest <= type_words:  # "what are minor chords?" asks what they are; "what are THE minor chords?" is a list
            return None
    allowed = set(clw.OTHER_OK_WORDS) | set(clw.LIST_WORDS) | set(clw.CHORD_WORDS) | {
        w for group in (*clw.LEVEL_WORDS.values(), *clw.TYPE_WORDS.values(), *clw.SHAPE_WORDS.values())
        for p in group for w in p.split()}
    list_words = clw.LIST_WORDS + (_LIST_WORDS_V2 if settings.V2 else ())
    if set(words.split()) - allowed - set(list_words):
        return None  # another word ("what is the HOME chord") means it asks something else
    has_list_word = any(_has(words, w) for w in list_words)
    if not (has_list_word or level or kind is not None or shape):
        return None
    # "show me a minor chord" asks for one chord: the extra words count only with "chords" ("the chords in A minor")
    key_words = _KEY_LIST_WORDS + (_KEY_LIST_WORDS_V2 if settings.V2 and re.search(r"\bchords\b", words) else ())
    if key and not any(_has(words, w) for w in key_words):
        return None  # "give me chords in G" asks for a progression
    out = {"level": level, "type": kind, "shape": shape, "key": key}
    levels = all_levels(words) if settings.V2 else []
    if settings.V2 and (len(levels) > 1 or _ALL_LEVELS_RE.search(words)):
        # "the easiest and hardest chords", "hard and easy ones", "from easiest to hardest": every level asked
        out.update(level=None, levels=[1, 2, 3] if _ALL_LEVELS_RE.search(words) else levels)
    return out


# "from easiest to hardest", "all levels", "every level" (version 2)
_ALL_LEVELS_RE = re.compile(r"\b(?:from (?:the )?(?:easiest|easy|simplest) to (?:the )?(?:hardest|hard|most difficult)|"
                            r"all (?:the )?levels|every level|each level)\b")


def all_levels(words):
    """Every level the words name, longest phrases first, so "beginner plus" is only Level 2."""
    phrases = sorted(((p, k) for k, group in clw.LEVEL_WORDS.items() for p in group), key=lambda pk: -len(pk[0]))
    found = set()
    for phrase, level in phrases:
        if _has(words, phrase):
            found.add(level)
            words = words.replace(f" {phrase} ", " ")
    return sorted(found)


def is_pure_greeting(text):
    """A greeting or a request for help and nothing else ("Hi there!", not "Hi, who won the game?")."""
    return bool(_HELP_RE.match(text)) and not _content_words(text)


def on_topic(text, chord_text, keys, chords, unsupported):
    """The scope check: True if the message is about guitar, chords or music theory. A key name alone does not count
    when other words are left ("the best Pokemon in C major"). Short follow-ups such as "What comes next?" count."""
    if chords or unsupported or _MUSIC_RE.search(chord_text) or _NUMERAL_SEQ_RE.search(chord_text) \
            or (settings.V2 and keys and _NUMERAL_SPACE_SEQ_RE.search(chord_text)):
        return True
    if misspelled_music_words(chord_text):
        return True
    if find_subject(text)[0]:  # "What is the C major?"
        return True
    if _START_RE.search(text) or _CONFUSED_RE.search(text) or _MORE_RE.search(text) or is_beginner_ask(text):
        return True
    words = _content_words(chord_text)
    if keys and (not words or _NUMERAL_ASK_RE.search(chord_text)):
        return True
    concepts = find_concepts(text)
    if concepts and (_CONCEPT_ASK_RE.search(text) or len(words) <= 1):
        return True
    if find_genre(text) and _STATEMENT_RE.search(text):
        return True
    return not words and bool(_NEXT_RE.search(text) or _EXPLAIN_RE.search(text) or _THIS_RE.search(text))


def is_follow_up(text):
    """A short message that only makes sense after the last answer: "So what's next?", "make it sadder",
    "how do I play it?", "the minor one". The caller checks that there is a last answer."""
    words = re.findall(r"[A-Za-z']+", text)
    return 0 < len(words) <= MAX_FOLLOW_UP_WORDS and bool(
        _FOLLOW_UP_RE.search(text) or _NEXT_V2_RE.search(text) or find_mood(text) or _MORE_RE.search(text))


def switch_quality(chord, word):
    """"the minor one" after G -> Gm; "the major one" after Am -> A; "a seventh" after D -> D7. None if the
    dictionary has no such chord or nothing changes."""
    parts = tf.CHORD_PARTS_RE.match(chord)
    if not parts:
        return None
    new = parts.group(1) + QUALITY_SUFFIX[word.lower()]
    return new if new != chord and gc.shape(new) else None


def asks_to_build_with(text, chords, explain):
    """"Give me a progression with D and E": build a new progression that uses the chords, not explain them."""
    if not chords or len(set(chords)) > MAX_REQUIRED_CHORDS or _ABOUT_CHORDS_RE.search(text):
        return False
    build, asked = _BUILD_RE.search(text), _PROGRESSION_ASK_RE.search(text)
    if explain and not build:
        return False
    if len(set(chords)) == 1:  # "Give me a G chord" is a lookup
        return bool(asked and (build or _USES_CHORDS_RE.search(text)))
    return bool(build or (asked and _USES_CHORDS_RE.search(text)))


# ---- version 2: questions found in the stress test of 2026-12-05 --------------------------------------------------
# "I V vi IV in E", "ii V I in Bb": numerals with spaces between them (three or more)
_NUMERAL_SPACE_SEQ_RE = re.compile(rf"(?<![A-Za-z#]){NUMERAL}(?:\s+{NUMERAL}){{2,}}(?![A-Za-z0-9#])")
# "the V of G", "bVII in D", "the ii chord in A major", "Which chord is the IV of F#?"
_NUMERAL_OF_KEY_RE = re.compile(rf"(?<![A-Za-z#])({NUMERAL})\s+(?:chord\s+)?(?:of|in)\s+(?:the\s+key\s+of\s+)?"
                                rf"([A-G][#b]?)(?:\s*((?i:minor|major)|m(?![A-Za-z])))?(?![A-Za-z0-9#])")
# "chord number 5 in G", "the 4th chord of D", "chord 5 in A minor"
_DEGREE_OF_KEY_RE = re.compile(r"\bchord\s+(?:number\s+|no\.?\s*|#)?([1-7])\b|\b([1-7])(?:st|nd|rd|th)\s+chord\b", re.I)
# "the second chord", "the last one", "the first chord": a chord of the last progression
_ORDINALS = {"first": 0, "1st": 0, "second": 1, "2nd": 1, "third": 2, "3rd": 2, "fourth": 3, "4th": 3, "fifth": 4,
             "5th": 4, "sixth": 5, "6th": 5, "eighth": 7, "8th": 7, "last": -1, "final": -1}
_ORDINAL_RE = re.compile(rf"\b(?:the\s+)?({'|'.join(_ORDINALS)})\s+(?:chord|one)\b", re.I)
_CHANGE_RE = re.compile(r"\b(?:change|replace|swap|switch|different)\b", re.I)
_PLAY_IT_RE = re.compile(r"\bhow (?:do|can|should) i play (?:it|this|that|them|these)\b|\bshow me how to play (?:it|this|"
                         r"that|them|these)\b", re.I)
# Tagalog words that do not look like English words (Taglish messages with no chord get the English-only reply)
_TAGALOG_WORDS = frozenset("ano anong ang naman po paano pano ng mga madali gusto ko ba yung pwede kanta ito yan ikaw "
                           "mo nga lang talaga sana tulungan".split())
SCALE_STEPS = {"major": (0, 2, 4, 5, 7, 9, 11), "minor": (0, 2, 3, 5, 7, 8, 10)}
STEP_QUALITY = {"major": ("", "m", "m", "", "", "m", "dim"), "minor": ("m", "dim", "", "m", "m", "", "")}
_CHORD_TYPO_TARGETS = ("chord", "chords")


def fix_chord_typos(text):
    """"show me a g chrod" -> "show me a g chord": a word one letter away from chord or chords."""
    def fix(m):
        word = m.group(0)
        low = word.lower()
        if low in _CHORD_TYPO_TARGETS or low in REAL_WORDS or low in _LIST_TYPO_SKIP or len(low) < 4:
            return word
        for target in _CHORD_TYPO_TARGETS:
            if one_letter_off(low, target) or _two_letters_swapped(low, target):
                return target
        return word
    return re.sub(r"[A-Za-z]+", fix, text)


def fix_all_caps(text):
    """"GIVE ME A PROGRESSION IN E MINOR" -> "give me a progression in E minor". Words in capitals are read in
    lowercase, but chord names keep their capital (the A of "A minor" too, not the article "a")."""
    letters = [ch for ch in text if ch.isalpha()]
    if len(re.findall(r"[A-Za-z]+", text)) < 3 or not letters or sum(ch.isupper() for ch in letters) < 0.9 * len(letters):
        return text
    tokens = re.split(r"(\s+)", text)
    words = [t for t in tokens if t.strip()]
    out = []
    for i, token in enumerate(tokens):
        if not token.strip():
            out.append(token)
            continue
        core = token.strip(".,!?;:")
        tail = token[len(core):] if token.startswith(core) else ""
        pos = words.index(token) if token in words else -1
        nxt = words[pos + 1].lower().strip(".,!?;:") if 0 <= pos < len(words) - 1 else ""
        prev = words[pos - 1].lower() if pos > 0 else ""
        m = re.fullmatch(r"([A-G])([#B]?)(MAJ7|M7|M|7)?(/[A-G][#B]?)?", core)
        if m and not (core == "A" and nxt not in ("chord", "chords", "major", "minor", "m")) \
                and not (core == "AM" and prev == "i") and not (core == "BE" or core == "BED"):
            root, acc, q, bass = m.groups()
            q = {"MAJ7": "maj7", "M7": "m7", "M": "m", "7": "7"}.get(q or "", "")
            bass = (bass[:2] + bass[2:].lower().replace("B", "b")) if bass else ""
            out.append(root + acc.lower() + q + bass + tail)
        else:
            out.append(token.lower())
    return "".join(out)


def numeral_chord(numeral, key):
    """"V" in G major -> "D"; "bVII" in D major -> "C"; "ii7" in C major -> "Dm7". None if the numeral is not read."""
    m = re.fullmatch(r"(b|#)?(VII|VI|IV|V|III|II|I|vii|vi|iv|v|iii|ii|i)(maj7|7)?", numeral)
    if not m:
        return None
    acc, roman, seventh = m.groups()
    tonic, mode = key.split()
    by_name = {name: iv for iv, name in tf.NUMERAL_BY_INTERVAL[mode].items()}
    interval = by_name.get((acc or "") + roman.upper())
    if interval is None:
        return None
    minor = roman.islower()
    q = {"maj7": "maj7", "7": "m7" if minor else "7"}.get(seventh or "", "m" if minor else "")
    spell = tf.FLAT_SPELLING if (tonic in tf.FLAT_KEYS[mode] or "b" in tonic or acc == "b") else tf.SHARP_SPELLING
    return spell[(tf.PITCH_CLASS[tonic] + interval) % 12] + q


def degree_chord(degree, key):
    """The chord on a step of the key's scale: 5 in G major -> ("D", "V"); 7 in C major -> ("Bdim", "vii")."""
    tonic, mode = key.split()
    spell = tf.FLAT_SPELLING if (tonic in tf.FLAT_KEYS[mode] or "b" in tonic) else tf.SHARP_SPELLING
    q = STEP_QUALITY[mode][degree - 1]
    root = spell[(tf.PITCH_CLASS[tonic] + SCALE_STEPS[mode][degree - 1]) % 12]
    numeral = tf.chord_numeral(root + ("m" if q == "m" else ""), key) if q != "dim" else \
        tf.NUMERAL_BY_INTERVAL[mode][SCALE_STEPS[mode][degree - 1]].lower() + "°"
    return root + q, numeral


def replacement_chord(chord, key, prog):
    """"Change the third chord": another chord of the key with the same kind of job (home, away or tension), an open
    chord first. None if there is none."""
    group = tf.role(chord, key)[3]
    names = [c for c in tf.key_chord_names(key, tf.KEY_CHORDS) if c != chord and gc.shape(c)]
    same = [c for c in names if tf.role(c, key)[3] == group] or [c for c in names if c not in prog]
    same.sort(key=lambda c: (gc.shape(c)["type"] != "open", c in prog))
    return same[0] if same else None


# Scope edges: other instruments, history, lyrics and songs get their own fixed reply (FretBot has no facts for them)
_OTHER_INSTRUMENT_RE = re.compile(r"\b(?:piano|keyboards?|ukuleles?|uke|bass guitars?|electric bass|violins?|drums?|"
                                  r"flutes?|saxophones?|trumpets?|cellos?|harps?|banjos?|mandolins?)\b", re.I)
_HISTORY_RE = re.compile(r"\bwho (?:invented|made|created|discovered)\b|\bhistory of\b|\binvent(?:ed|ion) of\b|"
                         r"\bwhen was\b.*\binvented\b", re.I)
_LYRICS_RE = re.compile(r"\blyrics?\b|\bpoems?\b", re.I)
_KNOWN_SONG_RE = re.compile(r"\b(?:wonderwall|let it be|hallelujah|stairway to heaven|despacito|perfect by|"
                            r"knockin'? on heaven'?s door|hotel california|yesterday by)\b", re.I)
_SONG_TITLE_RE = re.compile(r"\b(?:chords?|tabs?)\s+(?:of|for|to)\s+(?:the\s+song\s+)?"
                            r"(?!(?:A|An|The|My|This|That|Your)\b)(?![A-G][#b]?(?:maj7|m7|m|7)?(?![A-Za-z]))[A-Z][a-z']+|"
                            r"\bsongs?\s+(?:by|called|named)\b")
_TITLE_CHORDS_RE = re.compile(r"^\s*((?:[A-Z][a-z']+\s+){1,4})chords?\s*[?.!]*\s*$")
# Theory words with a fixed answer worked out by the program
_PARALLEL_RE = re.compile(r"\bparallel (major|minor)\b(?:\s+(?:key\s+)?(?:of|for|to)\s+([A-G][#b]?)(?:\s*(minor|major|m(?![A-Za-z])))?)?",
                          re.I)
_CAPO_RE = re.compile(r"\bcapo\b(?:\s+(?:on|at))?(?:\s+(?:the\s+)?(?:fret\s+)?(\d{1,2})(?:st|nd|rd|th)?(?:\s+fret)?)", re.I)
_CIRCLE_RE = re.compile(r"\bcircle of (?:fifths|5ths|fourths|4ths)\b", re.I)
_MODULATE_RE = re.compile(r"\bmodulat\w*\b|\bchange (?:the )?key\b|\bkey change\b", re.I)
_SECONDARY_RE = re.compile(r"\bsecondary dominants?\b", re.I)
# "Is E major the dominant of A minor?": the job word, then the key
_FUNCTION_OF_KEY_RE = re.compile(r"\b(dominant|subdominant|tonic|home chord)\s+(?:chord\s+)?(?:of|in)\s+(?:the\s+key\s+of\s+)?"
                                 r"([A-G][#b]?)(?:\s*((?i:minor|major)|m(?![A-Za-z])))?(?![A-Za-z0-9#])", re.I)
FUNCTION_NUMERALS = {"major": {"dominant": "V", "subdominant": "IV", "tonic": "I", "home chord": "I"},
                     "minor": {"dominant": "V", "subdominant": "iv", "tonic": "i", "home chord": "i"}}


def is_song_request(t):
    """"Wonderwall chords", "the chords of Let It Be", "a song by ...": a song FretBot has no facts about."""
    if _KNOWN_SONG_RE.search(t) or _SONG_TITLE_RE.search(t):
        return True
    title = _TITLE_CHORDS_RE.match(t)
    if not title:
        return False
    words = title.group(1).lower().split()
    known = set(clw.CHORD_WORDS) | set(clw.LIST_WORDS) | set(clw.OTHER_OK_WORDS) | set(_FILLER_WORDS) | set(MOOD_WORDS)
    for group in (*clw.LEVEL_WORDS.values(), *clw.TYPE_WORDS.values(), *clw.SHAPE_WORDS.values()):
        known.update(w for phrase in group for w in phrase.split())
    return not any(w in known or _MUSIC_RE.search(w) or tf.CHORD_RE.fullmatch(w.capitalize()) for w in words)


def read_scope_and_theory(t, chords, keys):
    """Version 2: scope edges and theory words with a fixed answer. Returns a Request, or None."""
    if _OTHER_INSTRUMENT_RE.search(t):
        return Request(intent="help", topic="other_instrument", term=_OTHER_INSTRUMENT_RE.search(t).group(0).lower())
    if _HISTORY_RE.search(t):
        return Request(intent="help", topic="history")
    if _LYRICS_RE.search(t):
        return Request(intent="help", topic="lyrics")
    if is_song_request(t):
        return Request(intent="help", topic="song")
    if (par := _PARALLEL_RE.search(t)) and (par.group(2) or keys):
        if par.group(2):
            mode = "minor" if (par.group(3) or "").lower() in ("m", "minor") else "major"
            key = _key_name(par.group(2)[0], par.group(2)[1:], mode)
        else:
            key = keys[0][0]
        if key:
            return Request(intent="help", topic="theory_parallel", key=key, term=par.group(1).lower())
    if (capo := _CAPO_RE.search(t)) and (chords or keys):
        shape = chords[0] if chords else tf.key_chord_names(keys[0][0], tf.KEY_CHORDS)[0]
        return Request(intent="help", topic="theory_capo", chords=[shape], numeral=capo.group(1))
    if _CIRCLE_RE.search(t):
        return Request(intent="help", topic="theory_circle")
    if _MODULATE_RE.search(t):
        return Request(intent="help", topic="theory_modulation", chords=chords[:2],
                       key=keys[-1][0] if keys else None)
    if _SECONDARY_RE.search(t):
        return Request(intent="help", topic="theory_secondary", chords=chords[:1], key=keys[0][0] if keys else None)
    if fun := _FUNCTION_OF_KEY_RE.search(t):
        mode = "minor" if (fun.group(3) or "").lower() in ("m", "minor") else "major"
        key = _key_name(fun.group(2)[0], fun.group(2)[1:], mode)
        if key:
            numeral = FUNCTION_NUMERALS[mode][fun.group(1).lower()]
            before = t[:fun.start()]
            claimed = find_chords(without_keys(before, find_keys(before)))
            named_key = find_keys(before)
            if not claimed and named_key:  # "Is E major the dominant ..." names the chord E
                claimed = [tf.key_chord_names(named_key[0][0], tf.KEY_CHORDS)[0]]
            return Request(intent="help", advice="numeral_of_key", key=key, key_source="text", numeral=numeral,
                           chords=claimed[:1])
    return None


def read_v2_asks(t, chords, last, has_last, last_kind, last_chord):
    """Version 2 questions that need their own route, found in the stress test. Returns a Request, or None."""
    words = set(re.findall(r"[a-z]+", t.lower()))
    if not chords and len(words & _TAGALOG_WORDS) >= 2:
        return Request(intent="help", topic="english_only")
    special = read_scope_and_theory(t, chords, find_keys(t))
    if special:
        return special
    # "What is the V of G?", "Explain why Bm is the V of G", "What is the bVII in D?"
    if re.search(r"\bam i (?:playing|doing|holding|strumming)\b", t, re.I):  # "Am I playing it right?"
        return Request(intent="help", topic="check_playing")
    # "the job of the V chord" keeps its own route (the model explains the job)
    num = None if (_NUMERAL_SEQ_RE.search(t) or _NUMERAL_SPACE_SEQ_RE.search(t) or _JOB_NUMERAL_RE.search(t))         else _NUMERAL_OF_KEY_RE.search(t)
    if num and not (num.group(1) == "I" and not re.search(r"\bthe\s+$", t[:num.start()], re.I)):
        mode = "minor" if (num.group(3) or "").lower() in ("m", "minor") else "major"
        key = _key_name(num.group(2)[0], num.group(2)[1:], mode)
        claimed = [c for c in chords if t.find(c) < num.start()]
        if key and numeral_chord(num.group(1), key):
            return Request(intent="help", advice="numeral_of_key", key=key, key_source="text", numeral=num.group(1),
                           chords=claimed[:1])
    # "What is chord number 5 in G?", "the 4th chord of D"
    deg = _DEGREE_OF_KEY_RE.search(t)
    keys = find_keys(t)
    if deg and keys:
        degree = int(deg.group(1) or deg.group(2))
        chord, numeral = degree_chord(degree, keys[0][0])
        return Request(intent="help", advice="numeral_of_key", key=keys[0][0], key_source="text", numeral=numeral,
                       chords=[])
    prog = list((last or {}).get("progression") or []) if has_last and last_kind == "progression" else []
    if prog and not chords:
        ordinal = _ORDINAL_RE.search(t) or (re.search(r"\bthe last one\b", t, re.I) and _ORDINAL_RE.search("last one"))
        if ordinal:
            index = _ORDINALS[ordinal.group(1).lower()]
            if index >= len(prog):
                return Request(intent="help", advice="no_such_chord", chords=prog, key=last.get("key"))
            chord = prog[index]
            if _CHANGE_RE.search(t):  # "change the third chord": a new chord with the same kind of job
                new = replacement_chord(chord, last.get("key"), prog)
                if new:
                    changed = prog[:index % len(prog)] + [new] + prog[index % len(prog) + 1:]
                    return Request(intent="progression_explanation", key=last.get("key"), key_source="session",
                                   chords=changed, uses_last=False, advice=None, term=f"{chord}>{new}",
                                   topic="changed_chord")
            return Request(intent="chord_lookup", chords=[chord], key=last.get("key"), key_source="session",
                           chord_ask="position", numeral=str(index))
        if _PLAY_IT_RE.search(t):  # "show me how to play it" after a progression: its chords, the first one shown
            return Request(intent="chord_lookup", chords=[prog[0]], key=last.get("key"), key_source="session",
                           chord_ask="progression", must_include=list(dict.fromkeys(prog)))
    if last_chord and not chords and _EASIER_CHORD_RE.search(t):  # "it's too hard" after "Show me Bm"
        return Request(intent="help", advice="easier_chord", chords=[last_chord])
    if last_chord and not chords and (sw := _QUALITY_SWITCH_RE.search(t)) and is_follow_up(t) \
            and not switch_quality(last_chord, sw.group(1)):
        parts = tf.CHORD_PARTS_RE.match(last_chord)  # "the minor one" after Bm: Bm is already minor
        if parts and parts.group(1) + QUALITY_SUFFIX[sw.group(1).lower()] == last_chord:
            return Request(intent="chord_lookup", chords=[last_chord], chord_ask="already_" + sw.group(1).lower())
    if not chords and _HOW_HARD_RE.search(t) and find_concepts(t):  # "how hard is barre"
        return Request(intent="concept", concepts=find_concepts(t))
    return None


# "What chord do you recommend?", "Which chord should I learn first?", "Where do I start?" (version 2)
_RECOMMEND_RE = re.compile(r"\b(?:recommend|suggest|first|start|begin)\w*\b", re.I)
# "bare chord" and "bar chord" are typos of "barre chord" (version 2)
_BARRE_TYPO_RE = re.compile(r"\b(?:bare|bar|bars|bares)(?= chords?\b)", re.I)
# "What if I start with barre chords?", "Can I learn barre chords first?" (version 2): a fixed answer
_START_BARRE_RE = re.compile(r"\b(?:start|begin|learn|start out)\w*\b.{0,25}\bbarre chords?\b.{0,15}"
                             r"(?:first|\?|$)|\bbarre chords?\b.{0,20}\b(?:first|to start|at the start)\b", re.I)


# "Show me C and give me a progression in D": two asks in one message (version 2)
_SHOW_AND_ASK_RE = re.compile(r"^\s*(?:can you |please )?(?:show|teach) me (?:how to play )?(?:an? |the )?"
                              r"([A-G][#b]?[A-Za-z0-9/#]*)(?: chord)?\s*(?:,\s*)?(?:and|then|,)\s+(?:also\s+)?(.+)$", re.I)


def read_request(text, last=None, task_type=None, key=None, genre=None):
    """last: the previous answer of the session ({"key", "progression"}) or None. task_type, key, genre: optional
    fields of the API request; they win over what the text says."""
    t = without_long_quotes(normalize(text))
    junk = []
    if settings.V2:
        if asks_other_language(t):  # "chord progression of Am in Japanese", "ギターのコード": English only, no model
            return Request(intent="help", topic="english_only")
        t = _BARRE_TYPO_RE.sub("barre", fix_chord_typos(fix_all_caps(t)))
        if _START_BARRE_RE.search(t) and not re.search(r"progression|song|show|how (?:do|to) (?:i )?play", t, re.I):
            return Request(intent="help", topic="start_barre")
        junk = junk_chord_tokens(t)
        if junk:  # "Give me a $"#1*#Am chord progression": the junk words are not read as chords or keys
            t = without_junk(t, junk)
            if any(re.search(r"[A-G0-9]", j) for j in junk) and not find_chords(capitalize_chord_names(t))                     and not find_keys(capitalize_chord_names(t)):
                # "Show me #Am", "Am$": a chord name with junk on it and no clean chord: say it can't be read
                return Request(intent="help", topic="unreadable", junk=junk)
        t = capitalize_chord_names(t)
        two = _SHOW_AND_ASK_RE.match(t)
        if two and not task_type and gc.shape(two.group(1)):
            # "... and give me a progression with it": "it" is the chord
            ask = re.sub(r"\b(with|using|uses|has) (it|that chord|that one)\b", rf"\1 {two.group(1)}", two.group(2), flags=re.I)
            rest = read_request(ask, last, task_type, key, genre)
            if rest.intent == "progression_generation" and two.group(1) not in rest.must_include:
                rest.also_show = two.group(1)
                return rest
    keys = find_keys(t)
    found_key = keys[0][0] if keys else None
    chord_text = without_keys(t, keys)
    if settings.V2 and not found_key and (named := _CHORD_PROGRESSION_KEY_RE.search(chord_text)):
        # "Give me a G# chord progression": G# names the key (G# major), when no other chord is named
        a, b = named.start(1), named.end(2) if named.group(2) else named.end(1)
        rest = chord_text[:a] + " " * (b - a) + chord_text[b:]
        new_key = _key_name(named.group(1)[0], named.group(1)[1:], "minor" if named.group(2) else "major")
        if new_key and not find_chords(rest):
            found_key, keys, chord_text = new_key, [(new_key, (a, b))], rest
    chords = find_chords(chord_text)
    req = Request(intent="help", genre=genre or find_genre(t), unsupported=_UNSUPPORTED_RE.findall(t))
    req.concepts = find_concepts(t)
    req.subject, req.subject_key = find_subject(t)
    if key:
        req.key, req.key_source = key, "request"
    elif found_key:
        req.key, req.key_source = found_key, "text"
    next_key, maybe_chord = read_key_follow_up(t)
    # "how about d" has no capital to show it is a chord, so it counts only when there is an answer to follow
    # The key words are taken out first, so "the hard chords in C major" does not read "major" as a chord type.
    chord_list = find_chord_list(chord_text, found_key)  # "lsit of cords" is about guitar too
    if settings.V2 and not task_type:
        has_last_v2 = bool(last and last.get("progression"))
        kind_v2 = (last or {}).get("kind") or ("concept" if (last or {}).get("concept") else
                                                "progression" if has_last_v2 else None)
        chord_v2 = (last or {}).get("chord") if kind_v2 in ("lookup", "subject") else None
        special = read_v2_asks(t, chords, last, has_last_v2, kind_v2, chord_v2)
        if special:
            special.genre = special.genre or req.genre
            return special
    if not (task_type or key or is_pure_greeting(t) or (next_key and last) or chord_list is not None
            or (settings.V2 and last and is_follow_up(t)) or on_topic(t, chord_text, keys, chords, req.unsupported)):
        req.intent = "out_of_scope"
        return req

    seq = _NUMERAL_SEQ_RE.search(chord_text) or (settings.V2 and _NUMERAL_SPACE_SEQ_RE.search(chord_text))
    if seq and not chords and req.key:
        chords = numerals_to_chords(seq.group(0), req.key) or []
    ask = _NUMERAL_ASK_RE.search(chord_text)
    numeral = (ask.group(1) or ask.group(2)) if ask else None
    if numeral == "I" and ask and re.match(r"\s+(?:am|have|want|know|can|need|like)\b", chord_text[ask.end():]):
        numeral = None  # "What is I am ..." - the pronoun, not the numeral
    focus = _FOCUS_RE.search(chord_text)
    req.focus = focus.group(1) if focus and gc.shape(focus.group(1)) else None

    nxt = (_NEXT_V2_RE if settings.V2 else _NEXT_RE).search(t)
    explain, prog_words = _EXPLAIN_RE.search(t), _PROGRESSION_RE.search(t)
    lookup = _LOOKUP_RE.search(t)
    has_last = bool(last and last.get("progression"))
    # what the previous answer was, so a follow-up knows what it follows
    last_kind = (last or {}).get("kind") or ("concept" if (last or {}).get("concept") else "progression" if has_last else None)
    last_concept = (last or {}).get("concept") if last_kind == "concept" else None
    # the chord the last answer showed (version 2 only: the follow-up rules below need it)
    last_chord = (last or {}).get("chord") if last_kind in ("lookup", "subject") and settings.V2 else None
    no_new_names = not chords and not req.key and not chord_list
    switch = _QUALITY_SWITCH_RE.search(t) if last_chord and no_new_names and is_follow_up(t) else None
    switched = switch_quality(last_chord, switch.group(1)) if switch else None
    if task_type:
        req.intent = task_type
    elif is_pure_greeting(t) and not chords and not req.key:
        req.intent = "help"
    elif next_key and last_kind == "concept":
        req.intent, req.concepts, req.key, req.key_source = "concept", list(last_concept), next_key, "text"
        req.follow_up, req.key_follow_up, req.subject, chords = True, True, None, []
    elif next_key and last_kind == "progression":
        req.intent, req.key, req.key_source, req.subject, chords = "progression_generation", next_key, "text", None, []
        req.key_follow_up = True
    elif next_key and (last_kind == "lookup" or maybe_chord):
        chord = found_key and tf.key_chord_names(next_key, tf.KEY_CHORDS)[0] if not chords else chords[0]
        chord = chord or tf.key_chord_names(next_key, tf.KEY_CHORDS)[0]
        req.intent, req.key, req.key_source, req.subject, chords = "chord_lookup", None, "none", None, [chord]
    elif next_key:
        req.intent, req.key, req.key_source = "concept", next_key, "text"
        req.subject, req.subject_key, req.concepts = tf.key_chord_names(next_key, tf.KEY_CHORDS)[0], next_key, []
    elif last_concept and not chords and not req.concepts and not req.subject and not _content_words(chord_text) \
            and (explain or _THIS_RE.search(t) or _MORE_RE.search(t) or _CONFUSED_RE.search(t)):
        req.intent, req.concepts, req.follow_up = "concept", list(last_concept), True
    elif last_chord and no_new_names and nxt:
        # "So what's next?" after "Show me Gm": the next chord after the chord just shown
        req.intent, chords = "next_chord", [last_chord]
    elif switched:
        # "What about the minor one?" after "Show me C": the shape of Cm
        req.intent, chords = "chord_lookup", [switched]
    elif last_chord and no_new_names and lookup and _THIS_RE.search(t):
        # "How do I play it?" after a chord was shown: the same chord again
        req.intent, chords = "chord_lookup", [last_chord]
    elif settings.V2 and has_last and last_kind == "progression" and no_new_names and find_mood(t) \
            and is_follow_up(t):
        # "Make it sadder" after a progression: a new progression from the same key (tutor.py moves to the
        # relative key when the mood asks for it)
        req.intent, req.key, req.key_source = "progression_generation", last.get("key"), "session"
    elif settings.V2 and has_last and last_kind == "progression" and not chords and not req.key \
            and chord_list is not None and chord_list["level"] is not None:
        # "What about hard chord recommendation?" after a progression: the level list, the key's chords first
        req.intent, req.chord_group, req.chord_filter = "chord_lookup", "list", dict(chord_list, near_key=last.get("key"))
    elif settings.V2 and has_last and last_kind == "progression" and no_new_names and _EASIER_FOLLOW_RE.search(t) \
            and is_follow_up(t):
        # "Make it easier" after a progression: a new one with open chords only (tutor.do_generation)
        req.intent, req.key, req.key_source, req.easier = "progression_generation", last.get("key"), "session", True
    elif settings.V2 and (job := _JOB_NUMERAL_RE.search(t)):
        # "What is the job of the V chord here?": the numeral in the key named, or the key of the last progression
        key_now = req.key or (last or {}).get("key")
        if key_now:
            req.intent, req.numeral, req.explanation_type = "progression_explanation", job.group(1), "numeral"
            req.key, req.key_source = key_now, req.key_source if req.key else "session"
        else:
            req.advice = "need_key"
    elif settings.V2 and len(set(chords)) == 1 and _EASIER_CHORD_RE.search(t):
        req.advice, chords = "easier_chord", chords[:1]
    elif settings.V2 and len(set(chords)) == 2 and _SWITCH_RE.search(t):
        req.advice, chords = "switch", list(dict.fromkeys(chords))
    elif settings.V2 and req.key and not chords and _LEARN_FIRST_RE.search(t):
        req.advice = "learn_first"
    elif settings.V2 and len(set(chords)) == 1 and req.key and _WHY_CHORD_RE.search(t):
        req.advice, chords = "why_chord", chords[:1]
    elif not chords and chord_list is not None:
        # a list of chords from the chord library: all 60, or only the ones the filters ask for
        if settings.V2 and _RECOMMEND_RE.search(t) and not any(chord_list.get(k) is not None
                                                               for k in ("level", "levels", "type", "shape", "key")):
            chord_list = dict(chord_list, level=1)  # "What chord do you recommend?": the Level 1 chords
        req.intent, req.chord_group, req.chord_filter = "chord_lookup", "list", chord_list
        if not chord_list["key"]:
            req.key, req.key_source = None, "none"
    elif not chords and not req.key and not nxt and find_chord_group(t):
        req.intent, req.chord_group = "chord_lookup", find_chord_group(t)
    elif (_START_RE.search(t) or is_beginner_ask(t)) and not chords and not req.key and not req.concepts \
            and not (is_beginner_ask(t) and asks_for_progression(t)):  # "I'm new, give me a progression" gets the progression
        req.intent, req.topic = "help", "start"
    elif _WANT_RE.search(t) and chords and _BUILD_CUE_RE.search(t) and not (nxt or explain or "?" in t):
        req.intent, req.must_include, chords = "progression_generation", list(dict.fromkeys(chords)), []
    elif _STATEMENT_RE.search(t) and not (nxt or explain or prog_words or lookup or "?" in t
                                          or _QUESTION_CLAUSE_RE.search(t) or _CONFUSED_RE.search(t)
                                          or (settings.V2 and _WISH_RE.search(t) and (chords or req.key))):
        req.intent = "learner_note"
    elif lookup and not prog_words and not chords and found_key:
        tonic = tf.key_chord_names(found_key, tf.KEY_CHORDS)[0]  # "How do I play G major?" -> the G chord
        req.intent, chords, req.key, req.key_source = "chord_lookup", [tonic], None, "none"
    elif nxt and (chords or has_last):
        req.intent = "next_chord"
    elif numeral and req.key and len(chords) < 2:
        req.intent, req.numeral, req.explanation_type = "progression_explanation", numeral, "numeral"
    elif asks_to_build_with(t, chords, explain):
        req.intent, req.must_include, chords = "progression_generation", list(dict.fromkeys(chords)), []
    elif (req.concepts or req.subject) and _ASK_RE.search(t) and len(chords) < 2 and not _GENERATE_RE.search(t) \
            and not (has_last and req.subject in last["progression"] and not req.subject_key):  # "What does Em do here?"
        req.intent = "concept"  # "What is an A minor?", "What does 'relative to home' mean?"
        if req.subject_key and req.key_source == "text":
            req.key = req.subject_key
    elif len(chords) == 1 and not req.key and (goes := _GOES_WITH_RE.search(chord_text)) and goes.group(1) == chords[0]:
        parts = tf.CHORD_PARTS_RE.match(chords[0])  # Bm -> B minor, G7 -> G major
        req.key = _key_name(parts.group(1)[0], parts.group(1)[1:], "minor" if parts.group(2) in ("m", "m7") else "major")
        req.intent, req.key_source, chords = "progression_generation", "text", []
    elif len(chords) >= 2:
        req.intent = "progression_explanation"
    elif len(chords) == 1:
        if explain and has_last and chords[0] in last["progression"]:
            req.intent, req.focus, req.uses_last = "progression_explanation", chords[0], True
        else:
            req.intent = "chord_lookup"
    elif (explain or _CONFUSED_RE.search(t)) and has_last and not _GENERATE_RE.search(t) \
            and (_THIS_RE.search(t) or not prog_words or (settings.V2 and _THE_PROGRESSION_RE.search(t))):
        req.intent, req.uses_last = "progression_explanation", True  # "give me one and explain it" asks for a new one
    elif asks_for_progression(t, req.key):
        req.intent = "progression_generation"
    elif _CONFUSED_RE.search(t):
        req.topic = "confused"
    elif (m := _WHAT_TERM_RE.match(t)) and not _NOT_A_TERM_RE.search(m.group(1)) and not req.unsupported and not req.key \
            and not misspelled_music_words(t):
        req.topic, req.term = "unknown_term", m.group(1).strip()

    if settings.V2 and req.intent == "progression_explanation" and not req.key and len(chords) == 2 \
            and (home := _RESOLVE_TO_RE.search(chord_text)) and home.group(1) in chords:
        parts = tf.CHORD_PARTS_RE.match(home.group(1))  # the chord it goes back to is home: G -> G major, Am -> A minor
        req.key = _key_name(parts.group(1)[0], parts.group(1)[1:], "minor" if parts.group(2) in ("m", "m7") else "major")
        req.key_source = "text"
    if req.intent == "progression_generation" and req.must_include:
        start = _STARTS_WITH_RE.search(chord_text)
        if start and start.group(1) in req.must_include:
            req.starts_with = start.group(1)
    if req.intent == "next_chord" and not chords and has_last:
        req.uses_last = True
    if req.intent == "progression_explanation" and req.explanation_type != "numeral":
        if req.focus:
            after = find_chords(chord_text[focus.end():]) if focus else []
            if len(after) >= 2:
                chords = after
            req.explanation_type = "role"
        elif _STEPS_RE.search(t):
            req.explanation_type = "steps"
        elif _WHY_RE.search(t):
            req.explanation_type = "why"
    if req.uses_last and len(chords) < 2:
        chords = list(last["progression"])
        if not req.key:
            req.key, req.key_source = last.get("key"), "session"
    req.chords = chords
    if req.intent == "progression_generation":
        req.mood = find_mood(t)
    if settings.V2:
        if req.intent == "progression_generation" and not req.key and not req.must_include and has_last \
                and last_kind == "progression" and _ANOTHER_RE.search(t):
            # "Give me another one" after a progression in G# major: a new one, still in G# major
            req.key, req.key_source, req.another = last.get("key"), "session", True
        req.junk = junk
        if req.intent == "chord_lookup" and len(set(chords)) == 1 and not req.chord_group:
            req.chord_ask = "key" if _WHAT_KEY_RE.search(t) else "level" if _HOW_HARD_RE.search(t) else None
        named = chords or req.key or req.must_include or req.subject or req.unsupported or req.chord_group
        clean = chords or req.key or req.must_include or req.unsupported  # chord names written cleanly
        if any(re.search(r"[A-G0-9]", j) for j in junk) and not clean:
            # "Show me $#$Am chord": a chord name with junk on it is never read as a chord, and not guessed either
            return Request(intent="help", topic="unreadable", junk=junk)
        if junk and not named and (req.intent != "out_of_scope" or any(re.search(r"[A-G]", j) for j in junk)):
            # only junk where a chord name should be: a fixed reply, no model
            return Request(intent="help", topic="unreadable", junk=junk)
        if req.intent == "help" and not (req.topic or req.unsupported or req.advice or named) \
                and _CHORD_WORD_RE.search(t) and not misspelled_music_words(t) and not is_pure_greeting(t):
            # "chords", "asdf chords": the word "chord" alone is not a question, so no model call
            rest = _CHORD_WORD_RE.sub(" ", t)
            if find_mood(t):  # "gimme dat sad vibe chords": a progression with that mood
                req.intent, req.mood = "progression_generation", find_mood(t)
                return req
            if not (_MUSIC_RE.search(rest) or _QUESTION_CLAUSE_RE.search(rest) or (has_last and is_follow_up(t))):
                return Request(intent="help", topic="unreadable", junk=junk)
    return req
