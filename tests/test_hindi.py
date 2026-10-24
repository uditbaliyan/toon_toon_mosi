import tempfile
import unittest
from pathlib import Path

from src import hindi
from src.config import PHONEME_MAP
from src.parser import ScriptParser

# The 70 phones in MFA's hindi_cv dictionary (Epitran inventory).
HINDI_CV_PHONES = (
    "ə aː r n e iː i k s l m t o p ɡ b j d u v d͡ʒ ɦ ʈ ʃ t͡ʃ uː ɖ kʰ ŋ pʰ æː a b̤ d̤ ɽ "
    "ɔ ʂ tʰ ɔː ɳ t͡ʃʰ ʈʰ z ɲ h ɡ̤ d͡ʒ̤ f ɽ̥ ãː ũː r̩ ɪ ɹ ɑ w ɖ̤ æ ɛ x ɣ q ũ ẽ ɹ̩ ʌ ə̃ ʊ ã θ"
).split()

# Phones the english_us_arpa acoustic model knows (stress digits stripped).
ENGLISH_MODEL_PHONES = set(
    "AA AE AH AO AW AY B CH D DH EH ER EY F G HH IH IY JH K L M N NG OW OY P R S SH T TH UH UW V W Y Z ZH".split()
)


class HindiTextTests(unittest.TestCase):
    def test_parser_keeps_devanagari_and_converts_danda(self):
        meta = ScriptParser(lang="hi").parse("<happy> नमस्ते दोस्तो।\n\n<sad> कैसे हैं आप?")
        self.assertEqual(meta.clean_text, "नमस्ते दोस्तो.\n\nकैसे हैं आप?".replace("\n\n", "\n\n"))
        self.assertEqual([e.emotion_code for e in meta.emotion_events], ["happy", "sad"])

    def test_english_parser_unchanged(self):
        meta = ScriptParser().parse("Hello <happy> world")
        self.assertEqual(meta.clean_text, "Hello world")

    def test_prepare_transcript_strips_punctuation(self):
        self.assertEqual(hindi.prepare_transcript("आज, मैं आया। क्या?"), "आज मैं आया क्या")


class HindiPhoneTests(unittest.TestCase):
    def test_every_hindi_cv_phone_maps(self):
        missing = [p for p in HINDI_CV_PHONES if hindi._lookup(p) is None]
        self.assertEqual(missing, [])

    def test_mapped_phones_exist_in_english_model_and_phoneme_map(self):
        for ipa in HINDI_CV_PHONES:
            for arpa in hindi._lookup(ipa):
                base = arpa.rstrip("012")
                self.assertIn(base, ENGLISH_MODEL_PHONES, ipa)
                self.assertIn(base.lower(), PHONEME_MAP, ipa)  # scheduler can draw it


@unittest.skipUnless(__import__("importlib").util.find_spec("epitran"), "epitran not installed")
class HindiDictionaryTests(unittest.TestCase):
    def test_overrides_and_known_words(self):
        self.assertEqual(hindi.word_to_arpa("नमस्ते"), ["N", "AH1", "M", "AH1", "S", "T", "EY1"])
        self.assertEqual(hindi.word_to_arpa("कहानी"), ["K", "AH1", "HH", "AA1", "N", "IY1"])

    def test_build_dictionary_covers_every_token(self):
        text = "एक समय की बात है, एक बहादुर लड़का रहता था।"
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "x.dict"
            entries = hindi.build_dictionary(text, out)
            self.assertEqual(set(entries), set(hindi.tokens(text)))
            lines = out.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), len(entries))
            for line in lines:
                word, phones = line.split("\t")
                for p in phones.split():
                    self.assertIn(p.rstrip("012"), ENGLISH_MODEL_PHONES)


if __name__ == "__main__":
    unittest.main()
