"""Names the English voice would say wrong are respelled before it reads them (15 Dec).

A viewer on Deep Blue Files: "I love how AI mispronounces everything like La Jolla". Kokoro's G2P (misaki) knows
common English words and some names; a name outside its lexicon is read by spelling rules, so "La Jolla" became
"la JOLL-a", "Suryavanshi" "SUR-ee-a-van-shee", "Kuril" "KYOOR-ull". Common English-pattern names (Norwood, Brady)
come out right that way.

Before a video is voiced, every capitalised word the lexicon does not know (and that no dictionary covers yet) goes to
the writer model in one question per video: "same" when an English reader gets it right from its spelling, else a
respelling in plain English syllables ("Hoya", "soor-yah-vahn-shee"). Answers are kept for good (LEARNED), so a name
is asked once ever; say.normalise reads them like config/pronunciations.yaml (a hand-made entry always wins)."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from ..config import ROOT

WORD = re.compile(r"(?<![\w'])([A-Z][a-z]{2,}(?:[-'][A-Za-z]+)*)(?![\w'])")
RESPELL = re.compile(r"^[A-Za-z]+(?:[ -][A-Za-z]+){0,5}$")
MAX_ASK = 20

PROMPT = """You help an American English text-to-speech voice say names right.
Text it will read:
{text}

For each word below, say how a well-informed American narrator pronounces it in this text.
Answer "same" when an English reader would say it right from its spelling. Otherwise give a respelling made of plain
English syllables in lowercase, separated by hyphens (one word, or two words for two-word names), that an English
reader would pronounce correctly, e.g. "Jolla" -> "hoya", "Suryavanshi" -> "soor-yah-vahn-shee". No capitals, no
accents, no symbols.
Words: {words}
Return JSON only: {{"say": {{"<word>": "same or respelling"}}}}"""


def learned_path() -> Path:
    """The cloud keeps its answers in its memory (data/state); the PC in data/pc (its data/state is replaced by the
    cloud's copy on every pull)."""
    rel = "data/state/pronounce_learned.json" if os.environ.get("GITHUB_ACTIONS") else "data/pc/pronounce_learned.json"
    return ROOT / rel


def learned() -> dict[str, str]:
    try:
        return json.loads(learned_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save(d: dict) -> None:
    p = learned_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    tmp.replace(p)


def respellings() -> dict[str, str]:
    """word -> words to read instead (only the names that need it)."""
    return {w: s for w, s in learned().items() if s and s != "same"}


def _lexicon():
    from .voice import _pipeline
    return _pipeline("a").g2p.lexicon


def _known(word: str, lex) -> bool:
    for w in {word, word.lower(), word.capitalize()}:
        if w in lex.golds or w in lex.silvers:
            return True
    return False


def unknown_names(text: str, lex=None) -> list[str]:
    """Capitalised words the voice's lexicon does not know and nothing has answered yet, in reading order."""
    lex = lex if lex is not None else _lexicon()
    from .say import _dictionary
    done = set(learned()) | set(_dictionary().get("en", {}))
    out = []
    for m in WORD.finditer(text or ""):
        w = m.group(1)
        parts = [p for p in re.split(r"[-']", w) if p]
        if w in done or w in out or all(_known(p, lex) for p in parts):
            continue
        out.append(w)
    return out


def learn(brain, text: str, log=print, lex=None) -> dict[str, str]:
    """Ask once for the names in `text` nobody has answered; keep the answers. Returns this call's new respellings."""
    words = unknown_names(text, lex)[:MAX_ASK]
    if not words or brain is None:
        return {}
    data, _ = brain.ask_json("writer", PROMPT.format(text=text[:3000], words=", ".join(words)), temperature=0.1)
    said = (data or {}).get("say") or {}
    book, new = learned(), {}
    for w in words:
        s = str(said.get(w) or "").strip().lower()
        if not s:
            continue                                  # not answered: asked again next video
        if s == "same" or s == w.lower():
            book[w] = "same"
        elif RESPELL.match(s) and len(s) <= 3 * len(w) + 6:
            book[w] = s
            new[w] = s
        else:
            book[w] = "same"                          # an answer we can't read aloud safely: the voice's own guess
    _save(book)
    if new:
        log("  names: " + ", ".join(f"{w} -> '{s}'" for w, s in new.items()) + " (said that way from now on)")
    return new
