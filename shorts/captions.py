"""Splits text into short captions and decides when each word is highlighted."""

import unicodedata
from dataclasses import dataclass

MAX_WORDS = 5
MAX_CHARS = 26
SENTENCE_END = (".", "!", "?", "…")


@dataclass
class Word:
    text: str
    start: float
    end: float


@dataclass
class Caption:
    words: list[Word]

    @property
    def start(self) -> float:
        return self.words[0].start

    @property
    def end(self) -> float:
        return self.words[-1].end


def split_words(text: str) -> list[str]:
    # Ordinary fonts have no emoji, they would turn into empty boxes.
    text = unicodedata.normalize("NFC", text).replace("\ufe0f", "")
    text = "".join(c for c in text if unicodedata.category(c) not in ("So", "Sk", "Cf"))
    words: list[str] = []
    for part in text.split():
        if any(c.isalnum() for c in part):
            words.append(part)
        elif words:
            words[-1] += " " + part  # a separate dash stays with the previous word
    return words


def reading_time(word: str) -> float:
    pause = 0.3 if word.endswith(SENTENCE_END) else 0
    return 0.2 + 0.035 * len(word) + pause


def build_captions(text: str) -> list[Caption]:
    captions: list[Caption] = []
    current: list[Word] = []
    time = 0.0
    for text_word in split_words(text):
        length = sum(len(w.text) + 1 for w in current) + len(text_word)
        if current and (len(current) == MAX_WORDS or length > MAX_CHARS):
            captions.append(Caption(current))
            current = []
        end = time + reading_time(text_word)
        current.append(Word(text_word, time, end))
        time = end
        if text_word.endswith(SENTENCE_END):
            captions.append(Caption(current))
            current = []
    if current:
        captions.append(Caption(current))
    return captions
