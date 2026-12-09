import unittest
from unittest.mock import patch

from app import MODEL_FIELDS, export, generate, read_deck, words


class VocabularyTests(unittest.TestCase):
    def test_list_order(self):
        self.assertEqual(words([" apple ", "", "pear", "apple"]), ["apple", "pear"])

    def test_package_roundtrip(self):
        import io
        import zipfile
        row = dict.fromkeys(MODEL_FIELDS, "sample")
        row["English"] = "bread & butter"
        package = export([row], {"bread & butter": (".png", b"sample media")})
        with zipfile.ZipFile(io.BytesIO(package)) as archive:
            self.assertEqual(archive.read("0"), b"sample media")
        notes = next(iter(read_deck(package).values()))
        self.assertEqual(notes[0][1]["English"], "bread & butter")

    def test_extra_fields_follow_each_note(self):
        rows = [dict(dict.fromkeys(MODEL_FIELDS, "sample"), English="bank", _guid=sense,
                     BackNotes=[("Sense", sense)]) for sense in ("river", "finance")]
        notes = next(iter(read_deck(export(rows, {})).values()))
        self.assertEqual(len({guid for guid, _ in notes}), 2)
        self.assertEqual([fields["BackNotes"] for _, fields in notes],
                         ["Sense river", "Sense finance"])

    @patch("requests.post")
    def test_incomplete_response(self, post):
        post.return_value.json.return_value = {"response": "{}"}
        with self.assertRaises(ValueError):
            generate("apple", "local")
