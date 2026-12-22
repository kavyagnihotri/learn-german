import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app import MODEL_FIELDS, export, read_deck
from enhance import KEYS, enhance, enrich, german_side, source_facts, uses_headword
from pronounce import german_ipa


class EnhanceTests(unittest.TestCase):
    def setUp(self):
        import enhance
        self.real_proofread = enhance.proofread
        patcher = patch("enhance.proofread", return_value=set())
        self.proofread = patcher.start()
        self.addCleanup(patcher.stop)

    def test_rejected_german_is_dropped(self):
        facts = {"German": "das Stück", "English": "piece", "Forms": "-e", "Examples": [
            {"German": "Ich nehme zwei Stück Zucker.", "English": "I take two lumps of sugar."}]}
        reply = {"Usage": "A part of something.", "UsageGerman": "Das ist ein Teil von etwas.", "Pattern": "", "Examples": [
            {"German": "Er isst ein Stück Kuchen.", "English": "He is eating a piece of cake."},
            {"German": "Das Hotel hat zwei Zimmerstücke frei.", "English": "The hotel has two rooms free."}]}
        self.proofread.return_value = {1}
        with patch("enhance.ask", return_value=(reply, "k")) as ask, patch("enhance.save") as save:
            result, problem = enrich(facts, {}, "B1", "test", None)
        self.assertEqual((ask.call_count, save.call_count), (4, 0))
        self.assertTrue(problem)
        self.assertEqual([p["German"] for p in result["Examples"]],
                         ["Ich nehme zwei Stück Zucker.", "Er isst ein Stück Kuchen."])

    @patch("enhance.requests.post")
    def test_build_and_resume(self, post):
        row = dict.fromkeys(MODEL_FIELDS, "sample")
        row.update(English="bank", German="die Bank")
        source = export([row], {"bank": (".png", b"picture")})
        groups = read_deck(source, raw=True)
        guid = next(iter(groups.values()))[0][0]
        result = dict.fromkeys(KEYS, "sample")
        result["UsageGerman"] = "Das ist ein Wort für etwas."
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
        self.assertEqual(vocab[0][1]["UsageGerman"], "Das ist ein Wort für etwas.")
        self.assertEqual(sum(map(len, notes.values())), 35)
        self.assertEqual(post.call_count, 1)

    @patch("enhance.CardIllustrator.render", return_value=b"illustration")
    @patch("enhance.requests.post")
    def test_automatic_picture_roundtrip_and_cache(self, post, render):
        import io
        import zipfile
        row = dict.fromkeys(MODEL_FIELDS, "sample")
        row.update(English="apple", German="der Apfel")
        source = export([row], {})
        groups = read_deck(source, raw=True)
        result = dict.fromkeys(KEYS, "apple")
        result["UsageGerman"] = "Das ist ein Wort für etwas."
        result["Examples"] = [{"English": "The apple is red.", "German": "Der Apfel ist rot."},
                              {"English": "I am buying two apples.", "German": "Ich kaufe zwei Äpfel."}]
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

    def test_source_deck_is_authoritative(self):
        fields = {"full_d": "jobben, jobbt, jobbte, hat gejobbt", "base_d": "jobben", "base_e": "to do odd jobs",
                  "artikel_d": "", "plural_d": "", "s1": "Viele Studenten jobben in den Ferien.",
                  "s1e": "Many students work during the holidays."}
        facts = source_facts(fields)
        reply = {"German": "sich jobben", "Forms": "sich jobbt", "Usage": "Casual work.", "UsageGerman": "Man arbeitet für kurze Zeit und verdient etwas Geld.", "Pattern": "jobben an + Dativ",
                 "Examples": [{"German": "Ich jobbe in einem Café.", "English": "I work in a café."},
                              {"German": "Sie hat früher gejobbt.", "English": "She used to do odd jobs."}]}
        with patch("enhance.ask", return_value=(reply, "key")), patch("enhance.save"):
            result, problem = enrich(facts, fields, "B1", "test", None)
        self.assertIsNone(problem)
        self.assertEqual((result["German"], result["Forms"]), ("jobben", "jobbt, jobbte, hat gejobbt"))
        self.assertEqual(result["Examples"][0]["German"], fields["s1"])

    def test_unusable_examples_are_retried(self):
        facts = {"German": "der Sinn", "English": "sense", "Forms": "-e", "Examples": [
            {"German": "Bitte rufen Sie nicht jeden Tag an.", "English": "Please do not call every day."},
            {"German": "Das hat keinen Sinn.", "English": "There is no point."}]}
        good = {"Usage": "Purpose.", "UsageGerman": "Man arbeitet für kurze Zeit und verdient etwas Geld.", "Pattern": "", "Examples": [
            {"German": "Der Sinn dieser Regel ist klar.", "English": "The point of this rule is clear."},
            {"German": "Ich verstehe den Sinn nicht.", "English": "I do not see the point."}]}
        bad = dict(good, Examples=[good["Examples"][0], {"German": "Er geht.", "English": "He goes."}])
        with patch("enhance.ask", side_effect=[(bad, "k"), (good, "k")]) as ask, patch("enhance.save") as save:
            result, problem = enrich(facts, {}, "B1", "test", None)
        self.assertEqual((ask.call_count, save.call_count, problem), (2, 1, None))
        self.assertEqual(result["Examples"][0]["German"], "Das hat keinen Sinn.")
        self.assertEqual(len(result["Examples"]), 4)

    def test_example_bank_levels(self):
        import genanki
        from app import add_b1_examples
        deck = genanki.Deck(1003, "Examples")
        add_b1_examples(deck)
        self.assertEqual(len({n.guid for n in deck.notes}), len(deck.notes))
        self.assertTrue(all(all(f.strip() for f in n.fields) for n in deck.notes))
        self.assertEqual({n.tags[0] for n in deck.notes}, {"A1", "A2", "B1"})

    def test_pattern_must_belong_to_the_headword(self):
        facts = {"German": "vertrauen", "English": "to trust", "Forms": "", "Examples": []}
        reply = {"Forms": "", "Usage": "To trust someone.", "UsageGerman": "Man glaubt, dass jemand ehrlich ist.",
                 "Pattern": "warten auf + Akkusativ", "Examples": [
                     {"German": "Ich vertraue auf meinen Bruder.", "English": "I trust my brother."},
                     {"German": "Sie vertraut auf ihr Glück.", "English": "She trusts in her luck."}]}
        for pattern, forms in (("warten auf + Akkusativ", ""), ("vertrauen auf + Akkusativ", "vertrauen auf + Akkusativ")):
            with patch("enhance.ask", return_value=(dict(reply, Pattern=pattern), "k")), patch("enhance.save"):
                self.assertEqual(enrich(facts, {}, "B2", "test", None)[0]["Forms"], forms)

    def test_grammar_tables(self):
        from app import read_grammar_tables
        tables = list(read_grammar_tables())
        self.assertEqual(len({title for _, title, _, _ in tables}), len(tables))
        for level, title, note, rows in tables:
            self.assertIn(level, ("A1", "A2", "B1", "B2"))
            self.assertTrue(note and len(rows) > 2, title)
            self.assertEqual({len(row) for row in rows}, {len(rows[0])}, title)
            self.assertTrue(all(cell.strip() for row in rows for cell in row), title)

    def test_b2_only_grammar(self):
        import genanki
        from app import add_grammar, add_topic_examples
        deck = genanki.Deck(1004, "B2")
        add_grammar(deck, through="B2", start="B2")
        add_topic_examples(deck, through="B2", start="B2")
        self.assertEqual({n.tags[0] for n in deck.notes}, {"B2"})
        self.assertEqual(len({n.guid for n in deck.notes}), len(deck.notes))

    def test_prepare_words(self):
        from build_deck import prepare_words
        rows = [("1", {"Front": "das Pfeil(e)", "Back": "the arrow(s)"}), ("2", {"Front": "der Duft", "Back": "the scent"}),
                ("3", {"Front": "der Duft", "Back": "the smell"})]
        groups = prepare_words({7: rows}, {"das Pfeil(e)": ["der Pfeil", "the arrow"]}, [])
        facts = [source_facts(f, "Front")["German"] for group in groups.values() for _, f in group]
        self.assertEqual(sorted(facts), ["der Duft", "der Pfeil"])
        with self.assertRaises(ValueError):
            prepare_words({7: rows}, {"fehlt": None}, [])

    def test_both_directions(self):
        import sqlite3
        import genanki
        from app import add_b1_examples
        from enhance import model_for_vocab
        deck = genanki.Deck(1002, "Directions")
        add_b1_examples(deck)
        vocab = model_for_vocab()
        deck.add_note(genanki.Note(model=vocab, fields=[f["name"] for f in vocab.fields]))
        with tempfile.TemporaryDirectory() as tmp:
            genanki.Package(deck).write_to_file(f"{tmp}/deck.apkg")
            import zipfile
            with zipfile.ZipFile(f"{tmp}/deck.apkg") as archive:
                db = sqlite3.connect(archive.extract("collection.anki2", tmp))
            counts = db.execute("select count(*) from cards group by nid").fetchall()
            db.close()
        self.assertEqual(set(counts), {(1,), (2,)})
        self.assertEqual(counts.count((1,)), sum(n.model.name == "German grammar tables" for n in deck.notes))
        front = vocab.templates[1]["qfmt"]
        for template in vocab.templates:
            self.assertIn("{{Image}}", template["qfmt"])
            self.assertIn("{{Image}}", template["afmt"])
        self.assertNotIn("{{English", front)

    def test_headword_detection(self):
        for sentence, word, forms in (("Er ruft mich an.", "anrufen", ""), ("Sie hat angerufen.", "anrufen", ""),
                                      ("Die Häuser sind alt.", "das Haus", "-er"), ("Er fährt ab.", "abfahren", "fährt ab")):
            self.assertTrue(uses_headword(sentence, word, forms), sentence)
        self.assertFalse(uses_headword("Bitte rufen Sie nicht jeden Tag an.", "der Sinn", "-e"))

    def test_front_back_decks(self):
        rows = [("1", {"Front": "der Geist(-er)", "Back": "the ghost"}), ("2", {"Front": "aus-stellen", "Back": "to exhibit"})]
        self.assertEqual(german_side(rows), "Front")
        self.assertEqual([source_facts(f, "Front")["German"] for _, f in rows], ["der Geist", "ausstellen"])

    def test_proofreading_survives_broken_replies(self):
        proofread = self.real_proofread
        good = ({"Verdicts": [{"Problem": "", "Correct": True}, {"Problem": "case", "Correct": False}]}, "k")
        broken = json.JSONDecodeError("Unterminated string", "{", 1)
        with patch("enhance.ask", side_effect=[broken, good]) as ask:
            self.assertEqual(proofread(["a", "b"], "test", None), {1})
        self.assertEqual(ask.call_count, 2)
        with patch("enhance.ask", side_effect=broken):
            self.assertEqual(proofread(["a", "b"], "test", None), {0, 1})

    def test_mixed_script_gloss(self):
        for gloss, english in (("asylum، پناهندگی", "asylum"), ("واضح (clear)", "clear"),
                               ("to purchase(پرداخت)", "to purchase"), ("سنتی - traditional", "traditional")):
            self.assertEqual(source_facts({"base_d": "x", "base_e": gloss})["English"], english)

    def test_german_ipa(self):
        self.assertEqual(german_ipa("der Sinn"), "/ˈzɪn/")
        self.assertEqual(german_ipa("die Vorwahl"), "/ˈfoːɐ̯ˌvaːl/")

    def test_b2_grammar_bank(self):
        import genanki
        from app import add_grammar
        deck = genanki.Deck(1001, "Grammar test")
        add_grammar(deck, through="B2")
        cards = [n for n in deck.notes if "B2" in n.tags and n.model.name == "German grammar practice"]
        self.assertEqual(len(cards), 24)
        self.assertEqual(len({n.guid for n in cards}), 24)
        self.assertTrue(all(all(n.fields) for n in cards))
