import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app import MODEL_FIELDS, export, read_deck
from enhance import KEYS, enhance


class EnhanceTests(unittest.TestCase):
    @patch("enhance.requests.post")
    def test_build_and_resume(self, post):
        row = dict.fromkeys(MODEL_FIELDS, "sample")
        row["English"] = "bank"
        source = export([row], {"bank": (".png", b"picture")})
        groups = read_deck(source, raw=True)
        guid = next(iter(groups.values()))[0][0]
        result = dict.fromkeys(KEYS, "sample")
        result["Examples"] = [{"German": "Die Bank ist offen.", "English": "The bank is open."},
                              {"German": "Die Bank ist zu.", "English": "The bank is closed."}]
        post.return_value.json.return_value = {"response": json.dumps(result)}
        with tempfile.TemporaryDirectory() as tmp:
            for _ in range(2):
                out = enhance(source, groups, "A1", "test", lambda value: None, Path(tmp)/"cache.db",
                              {guid: [(".png", b"additional picture")]})
        notes = read_deck(out, raw=True)
        vocab = next(rows for rows in notes.values() if "Usage" in rows[0][1])
        self.assertEqual(vocab[0][1]["Image"].count("<img"), 2)
        import io, zipfile
        with zipfile.ZipFile(io.BytesIO(out)) as archive:
            media = json.loads(archive.read("media"))
            self.assertIn(b"additional picture", [archive.read(i) for i in media])
        self.assertIn("Die Bank ist zu.", vocab[0][1]["Examples"])
        self.assertEqual(sum(map(len, notes.values())), 35)
        self.assertEqual(post.call_count, 1)

    @patch("enhance.CardIllustrator.render", return_value=b"illustration")
    @patch("enhance.requests.post")
    def test_automatic_picture_roundtrip_and_cache(self, post, render):
        import io
        import zipfile
        row = dict.fromkeys(MODEL_FIELDS, "sample")
        row["English"] = "apple"
        source = export([row], {})
        groups = read_deck(source, raw=True)
        result = dict.fromkeys(KEYS, "apple")
        result["Examples"] = [{"English": "An apple.", "German": "Ein Apfel."},
                              {"English": "Two apples.", "German": "Zwei Äpfel."}]
        post.return_value.json.side_effect = [
            {"response": json.dumps(result)}, {"response": '{"Scene":"A red apple on a table"}'}]
        with tempfile.TemporaryDirectory() as tmp:
            for _ in range(2):
                out = enhance(source, groups, "A1", "test", lambda v: None,
                              Path(tmp)/"cache.db", auto_pictures=True)
        self.assertEqual(render.call_count, 1)
        with zipfile.ZipFile(io.BytesIO(out)) as archive:
            media = json.loads(archive.read("media"))
            name = media["0"]
            self.assertEqual(archive.read("0"), b"illustration")
        rows = read_deck(out, raw=True)
        note = next(group[0][1] for group in rows.values() if "Image" in group[0][1])
        self.assertIn(name, note["Image"])

    def test_b2_grammar_bank(self):
        import genanki
        from app import add_grammar
        deck = genanki.Deck(1001, "Grammar test")
        add_grammar(deck, through="B2")
        cards = [n for n in deck.notes if "B2" in n.tags]
        self.assertEqual(len(cards), 24)
        self.assertEqual(len({n.guid for n in cards}), 24)
        self.assertTrue(all(all(n.fields) for n in cards))
