"""
Learning component of the Triage Agent: a Multinomial Naive Bayes text
classifier written from scratch (no ML library).

It reads a free-text description in English or Roman Urdu, e.g.
    "abbu ko seene mein dard hai aur pasina aa raha hai"
and predicts the emergency type with a probability.

Training data is generated from the symptom phrases in knowledge.py combined
with sentence templates (people say the same thing in many ways), then 20% is
held out to measure accuracy.

    P(type | words)  is proportional to  P(type) * product of P(word | type)
    with Laplace (add-one) smoothing; computed in log space.
"""
from __future__ import annotations

import math
import random
import re
from collections import Counter, defaultdict

from ..knowledge import EMERGENCY_TYPES, FLAG_KEYWORDS

NORMALIZE = {
    "mein": "me", "main": "me", "mai": "me", "meh": "me", "mn": "me",
    "hy": "hai", "he": "hai", "hain": "hai", "hay": "hai",
    "nhi": "nahi", "nahin": "nahi", "nai": "nahi", "nae": "nahi",
    "sans": "saans", "saas": "saans", "drd": "dard", "dart": "dard",
    "bachay": "bacha", "bachey": "bacha", "bacche": "bacha", "bachy": "bacha", "bache": "bacha", "bachi": "bacha",
    "zakhami": "zakhmi", "zakhm": "zakhmi", "behoshi": "behosh", "behos": "behosh",
    "jala": "jal", "jali": "jal", "khon": "khoon", "kutte": "kutta", "kuttay": "kutta", "kuty": "kutta",
    "zeher": "zehar", "zahar": "zehar", "seena": "seene", "seeny": "seene", "sene": "seene",
    "dil": "dil", "dora": "daura", "dorah": "daura", "accidant": "accident", "acident": "accident",
    "breating": "breathing", "breath": "breathing", "breathe": "breathing", "pregnent": "pregnant",
}
STOP = {"the", "a", "an", "is", "are", "was", "has", "have", "of", "to", "and", "in", "on", "at", "my", "his", "her",
        "he", "she", "it", "with", "please", "help", "ko", "ka", "ki", "ke", "hai", "aur", "se", "ho", "raha",
        "rahi", "rahe", "gaya", "gayi", "tha", "thi", "ne", "ye", "wo", "bhi", "jaldi", "plz", "pls", "sir", "urgent"}

SUBJECTS = ["my father", "my mother", "my brother", "a man", "an old man", "a woman", "my son", "my wife",
            "the patient", "someone", "abbu", "ammi", "bhai", "dada", "nani", "meri wife", "ek admi", "aunty",
            "hamare neighbour", "mareez", ""]
TEMPLATES = [
    "{s} {p}", "{s} has {p}", "{p}", "{p} please send ambulance", "{s} ko {p} hai", "{s} {p} jaldi ambulance bhejo",
    "emergency {p}", "{p} near my house", "{s} suddenly {p}", "help {s} {p}", "{p} {p2}", "{s} ko achanak {p}",
    "please hurry {p}", "{p} since 10 minutes",
]


def tokenize(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    words = [NORMALIZE.get(w, w) for w in words]
    words = [w for w in words if w not in STOP]
    return words + [f"{a}_{b}" for a, b in zip(words, words[1:])]


class NaiveBayes:
    def __init__(self):
        self.class_count: Counter = Counter()
        self.word_count: dict[str, Counter] = defaultdict(Counter)
        self.total_words: Counter = Counter()
        self.vocab: set[str] = set()
        self.accuracy = 0.0
        self.n_train = 0
        self.n_test = 0

    def fit(self, samples: list[tuple[str, str]]):
        for text, label in samples:
            self.class_count[label] += 1
            for w in tokenize(text):
                self.word_count[label][w] += 1
                self.total_words[label] += 1
                self.vocab.add(w)
        self.n_train = len(samples)

    def predict_proba(self, text: str) -> list[tuple[str, float]]:
        words = [w for w in tokenize(text) if w in self.vocab]
        if not words:
            return []
        total = sum(self.class_count.values())
        v = len(self.vocab)
        scores = {}
        for c in self.class_count:
            s = math.log(self.class_count[c] / total)
            denom = self.total_words[c] + v
            wc = self.word_count[c]
            for w in words:
                s += math.log((wc[w] + 1) / denom)
            scores[c] = s
        mx = max(scores.values())
        exp = {c: math.exp(s - mx) for c, s in scores.items()}
        z = sum(exp.values())
        return sorted(((c, e / z) for c, e in exp.items()), key=lambda x: -x[1])


def generate_samples(seed: int = 7, per_class: int = 140) -> list[tuple[str, str]]:
    rnd = random.Random(seed)
    data = []
    for key, t in EMERGENCY_TYPES.items():
        phrases = t["symptoms"]
        for _ in range(per_class):
            tpl = rnd.choice(TEMPLATES)
            text = tpl.format(s=rnd.choice(SUBJECTS), p=rnd.choice(phrases), p2=rnd.choice(phrases))
            data.append((text, key))
    rnd.shuffle(data)
    return data


def train_model() -> NaiveBayes:
    data = generate_samples()
    cut = int(len(data) * 0.8)
    model = NaiveBayes()
    model.fit(data[:cut])
    test = data[cut:]
    correct = 0
    for text, label in test:
        pred = model.predict_proba(text)
        if pred and pred[0][0] == label:
            correct += 1
    model.accuracy = correct / max(len(test), 1)
    model.n_test = len(test)
    return model


def detect_flags(text: str) -> list[str]:
    t = " " + re.sub(r"\s+", " ", text.lower()) + " "
    return [flag for flag, kws in FLAG_KEYWORDS.items() if any(k in t for k in kws)]
