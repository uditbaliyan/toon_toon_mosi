"""
Hindi (Devanagari) support for the MFA aligner.

MFA ships no pretrained Hindi acoustic model, only a Hindi dictionary (which
is just Epitran output).  So Hindi lip-sync here is *cross-lingual*:

    Devanagari word --Epitran--> IPA --IPA_TO_ARPA--> ARPABET phones
    --> MFA `english_us_arpa` acoustic model aligns them to the audio.

The aligner then returns ARPABET phone labels, which config.PHONEME_MAP
already maps to mouth shapes, so scheduler / blender / renderer need no
changes.  Mouth shapes are coarse (11 sprites), so approximate phone
identities are enough as long as timing is right.

Needs:  pip install epitran
"""
from __future__ import annotations

import logging
import re
import unicodedata
from pathlib import Path
from typing import Dict, Iterable, List, Optional

logger = logging.getLogger("ToonToon.Hindi")

_DEVANAGARI = re.compile(r"[\u0900-\u097F]")
_PUNCT = re.compile(r"[।॥.,!?;:\"'“”‘’()\[\]{}\-–—…|]")
_INVISIBLE = re.compile(r"[\u200b\u200c\u200d\ufeff]")


# --------------------------------------------------------------------------
# Text handling
# --------------------------------------------------------------------------
def normalize_text(text: str) -> str:
    """NFC, drop zero-width chars, danda -> '.' (so the scheduler's ASCII
    punctuation stripping works unchanged)."""
    text = unicodedata.normalize("NFC", text)
    text = _INVISIBLE.sub("", text)
    return text.replace("।", ".").replace("॥", ".")


def prepare_transcript(text: str) -> str:
    """Text handed to MFA: normalised, punctuation removed, newlines kept."""
    text = normalize_text(text)
    text = _PUNCT.sub(" ", text)
    return re.sub(r"[ \t]+", " ", text).strip()


def tokens(text: str) -> List[str]:
    return [t for t in prepare_transcript(text).split() if t]


# --------------------------------------------------------------------------
# IPA (Epitran hin-Deva inventory) -> ARPABET phones the English model knows.
# Vowels carry a stress digit because english_us_arpa has stress-marked
# vowel models only (AA1, AH0, ...).  Choices favour *visible* mouth shape:
#   - Hindi r / ɽ are taps, not English rounded /r/ -> "L" (neutral lips)
#   - aspirated / breathy stops -> plain stops (visually identical)
# --------------------------------------------------------------------------
IPA_TO_ARPA: Dict[str, List[str]] = {
    # vowels
    "ə": ["AH1"], "a": ["AH1"], "ʌ": ["AH1"], "ə̃": ["AH1"],
    "aː": ["AA1"], "ɑ": ["AA1"], "ã": ["AA1"], "ãː": ["AA1"],
    "æ": ["AE1"], "æː": ["AE1"],
    "i": ["IH1"], "ɪ": ["IH1"], "iː": ["IY1"],
    "u": ["UH1"], "ʊ": ["UH1"], "ũ": ["UH1"], "uː": ["UW1"], "ũː": ["UW1"],
    "e": ["EY1"], "ẽ": ["EY1"], "ɛ": ["EH1"],
    "o": ["OW1"], "ɔ": ["AO1"], "ɔː": ["AO1"],
    "r̩": ["R", "IH1"], "ɹ̩": ["R", "IH1"],
    # stops
    "p": ["P"], "pʰ": ["P"], "b": ["B"], "b̤": ["B"],
    "t": ["T"], "tʰ": ["T"], "d": ["D"], "d̤": ["D"],
    "ʈ": ["T"], "ʈʰ": ["T"], "ɖ": ["D"], "ɖ̤": ["D"],
    "k": ["K"], "kʰ": ["K"], "ɡ": ["G"], "ɡ̤": ["G"], "q": ["K"],
    # affricates
    "t͡ʃ": ["CH"], "t͡ʃʰ": ["CH"], "d͡ʒ": ["JH"], "d͡ʒ̤": ["JH"],
    # nasals
    "m": ["M"], "n": ["N"], "ɳ": ["N"], "ɲ": ["N"], "ŋ": ["NG"],
    # fricatives
    "s": ["S"], "z": ["Z"], "ʃ": ["SH"], "ʂ": ["SH"], "f": ["F"],
    "x": ["K"], "ɣ": ["G"], "θ": ["TH"], "ɦ": ["HH"], "h": ["HH"],
    # approximants / taps
    "ʋ": ["V"], "v": ["V"], "w": ["W"], "j": ["Y"], "l": ["L"],
    "r": ["L"], "ɽ": ["L"], "ɽ̥": ["L"], "ɹ": ["R"],
}

# Characters Epitran sometimes leaks that carry no sound.
_JUNK = set("ॅॉ़ऽ॰")


def _lookup(ph: str) -> Optional[List[str]]:
    ph = unicodedata.normalize("NFC", ph)
    if ph in IPA_TO_ARPA:
        return IPA_TO_ARPA[ph]
    # strip length / aspiration / nasal / tie-bar marks and retry
    base = "".join(
        c for c in unicodedata.normalize("NFD", ph)
        if c not in "\u0361\u035c\u0324\u0325\u0329\u0303\u02b0\u02d0"
    )
    base = unicodedata.normalize("NFC", base)
    return IPA_TO_ARPA.get(base)


# --------------------------------------------------------------------------
# G2P (Epitran) + hand-checked overrides for words Epitran's schwa deletion
# gets wrong.  Extend with a file of "word<TAB>ipa phones" lines.
# --------------------------------------------------------------------------
IPA_OVERRIDES: Dict[str, str] = {
    "नमस्ते": "n ə m ə s t e",
    "सुरक्षित": "s u r ə k ʂ i t",
    "अचानक": "ə t͡ʃ aː n ə k",
    "गाँव": "ɡ aː ũ v",
    "है": "ɦ ɛ", "हैं": "ɦ ɛ", "में": "m ẽ",
    "मैं": "m ɛ", "और": "ɔ r", "नहीं": "n ə ɦ iː",
    "कि": "k i", "की": "k iː", "के": "k e", "का": "k aː", "को": "k o",
    "से": "s e", "ने": "n e", "एक": "e k", "वह": "ʋ o", "यह": "j ɛ",
}

_epi = None


def _get_epitran():
    global _epi
    if _epi is None:
        try:
            import epitran
        except ImportError as e:  # pragma: no cover
            raise ImportError("Hindi support needs Epitran: pip install epitran") from e
        _epi = epitran.Epitran("hin-Deva")
    return _epi


def load_overrides(path: Optional[Path]) -> Dict[str, str]:
    out = dict(IPA_OVERRIDES)
    if path and Path(path).exists():
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            if "\t" in line and not line.startswith("#"):
                w, ph = line.split("\t", 1)
                out[unicodedata.normalize("NFC", w.strip())] = ph.strip()
    return out


def word_to_ipa(word: str, overrides: Optional[Dict[str, str]] = None) -> List[str]:
    word = unicodedata.normalize("NFC", word)
    ov = IPA_OVERRIDES if overrides is None else overrides
    if word in ov:
        return ov[word].split()
    phones = _get_epitran().trans_list(word)
    return [unicodedata.normalize("NFC", p) for p in phones if p and p not in _JUNK]


def ipa_to_arpa(ipa: Iterable[str]) -> List[str]:
    out: List[str] = []
    for p in ipa:
        m = _lookup(p)
        if m is None:
            logger.debug("Hindi G2P: dropping unmapped phone %r", p)
            continue
        out.extend(m)
    return out


def word_to_arpa(word: str, overrides: Optional[Dict[str, str]] = None) -> List[str]:
    return ipa_to_arpa(word_to_ipa(word, overrides))


# --------------------------------------------------------------------------
# Dictionary for MFA
# --------------------------------------------------------------------------
def _english_dict_lookup(path: Optional[Path]) -> Dict[str, str]:
    """word -> ARPA pronunciation, for Latin-script words inside Hindi text."""
    d: Dict[str, str] = {}
    if path and Path(path).exists():
        with open(path, encoding="utf-8") as f:
            for line in f:
                parts = line.rstrip("\n").split("\t")
                if len(parts) >= 2 and parts[0].lower() not in d:
                    d[parts[0].lower()] = parts[-1]
    return d


def build_dictionary(
    transcript: str,
    out_path: Path,
    overrides_file: Optional[Path] = None,
    english_dict: Optional[Path] = None,
) -> Dict[str, str]:
    """Write an MFA dictionary (word<TAB>ARPA phones) covering every token of
    `transcript`.  Returns {word: phones} for inspection/tests.  Tokens that
    cannot be pronounced are omitted (MFA labels them <unk>)."""
    ov = load_overrides(overrides_file)
    eng = None
    entries: Dict[str, str] = {}
    for tok in dict.fromkeys(tokens(transcript)):
        if _DEVANAGARI.search(tok):
            arpa = word_to_arpa(tok, ov)
        else:  # Latin / digits: borrow the English dictionary if we have it
            if eng is None:
                eng = _english_dict_lookup(english_dict)
            arpa = eng.get(tok.lower(), "").split()
        if arpa:
            entries[tok] = " ".join(arpa)
        else:
            logger.warning("Hindi dictionary: no pronunciation for %r", tok)
    out_path.write_text(
        "".join(f"{w}\t{p}\n" for w, p in entries.items()), encoding="utf-8"
    )
    return entries
