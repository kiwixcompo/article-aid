"""Static word lists derived from the before/after samples."""

CONTRACTIONS = {
    "can't": "cannot", "won't": "will not", "shan't": "shall not",
    "don't": "do not", "doesn't": "does not", "didn't": "did not",
    "isn't": "is not", "aren't": "are not", "wasn't": "was not", "weren't": "were not",
    "hasn't": "has not", "haven't": "have not", "hadn't": "had not",
    "wouldn't": "would not", "couldn't": "could not", "shouldn't": "should not",
    "mustn't": "must not", "it's": "it is", "that's": "that is", "there's": "there is",
    "here's": "here is", "what's": "what is", "he's": "he is", "she's": "she is",
    "let's": "let us", "i'm": "I am", "you're": "you are", "we're": "we are",
    "they're": "they are", "i've": "I have", "you've": "you have", "we've": "we have",
    "they've": "they have", "i'll": "I will", "you'll": "you will", "we'll": "we will",
    "they'll": "they will", "it'll": "it will", "i'd": "I would", "we'd": "we would",
}

# -our words (stem without the "our") + optional suffix handled in rules.py
OUR_STEMS = ["colo", "favo", "hono", "behavio", "neighbo", "labo", "flavo",
             "humo", "rumo", "harbo", "endeavo", "savio", "vapo"]

# -ize/-ization exceptions that must NOT become -ise
IZE_EXCEPTIONS = {"size", "sizes", "sized", "sizing", "prize", "prizes", "prized",
                  "seize", "seizes", "seized", "seizing", "capsize", "resize",
                  "resized", "oversize", "oversized", "assize"}

WORD_SWAPS = {
    "center": "centre", "centers": "centres", "centered": "centred", "centering": "centring",
    "theater": "theatre", "theaters": "theatres", "fiber": "fibre", "fibers": "fibres",
    "defense": "defence", "gray": "grey", "catalog": "catalogue", "traveler": "traveller",
    "travelers": "travellers", "traveling": "travelling", "modeling": "modelling",
    "labeled": "labelled", "canceled": "cancelled", "fulfill": "fulfil",
    "toward": "towards", "learned": "learnt", "gotten": "got", "analyze": "analyse",
    "analyzed": "analysed", "analyzes": "analyses", "program": "programme",
}

# vivid / punchy word -> flatter, more formal phrasing (seen in the samples)
FLATTEN = {
    "juggle": "manage", "unglamorous": "far from exciting", "itchy": "unsettled",
    "crucially": "significantly", "meaningful": "substantial", "striking": "intriguing",
    "haunting": "deeply moving", "hammer": "expose", "refuses": "does not",
    "scrutiny": "questioning", "fragment": "divide", "scattered": "dispersed",
}

CONNECTORS = [
    "However,", "Furthermore,", "Therefore,", "Alongside this,", "On top of this,",
    "As such,", "Nevertheless,", "Conversely,", "Indeed,", "Likewise,", "In addition,",
    "Whilst this is the case,", "Equally,",
]

# words after which a paragraph's first letter may safely be lower-cased
SAFE_LOWER_START = {"The", "This", "These", "Those", "It", "In", "A", "An", "Many", "Some",
                    "Most", "We", "Our", "People", "There", "That", "When", "If", "For",
                    "Each", "Every", "Such", "Songs", "Music"}

NUM_WORDS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
    "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17,
    "eighteen": 18, "nineteen": 19,
}
TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60,
        "seventy": 70, "eighty": 80, "ninety": 90}
