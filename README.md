# German vocabulary deck builder

Builds enhanced Anki decks for the Goethe/telc B1 and B2 exams from two shared Anki decks made by other people (see [Source decks](#source-decks)). Each word gets two cards (English → German and German → English) with a picture, IPA, German and English descriptions, and example sentences. Each deck also has a grammar section. Everything runs locally: Ollama writes the text, SDXL Turbo draws the pictures, and eSpeak NG transcribes the pronunciation.

The code, grammar content and checks were developed with Claude Opus 5.5 (Anthropic) in Claude Code. 

## Method

The first version let the language model rewrite every field. An audit of the resulting B1 deck (2,630 words) found that it had changed 24% of headwords and 28% of translations, and dropped or altered source sentences on 15% of cards. The German IPA was clearly wrong for 39% of words. The source deck was correct, and the model was making it worse.

So the builder now copies everything the source states. It asks the model only for what's missing, checks and proofreads that output, and takes pronunciation from eSpeak NG and Wiktionary instead of the model.

## How it works

- **Source data** is read from the source decks (Goethe/DTZ word list format, German/English fields, or Front/Back) and copied verbatim.
- **Generated text:** the model (`qwen3.6-35b-a3b`) writes the two descriptions, any fixed preposition (*warten auf + Akkusativ*) and two new example sentences. Code checks that each sentence contains the headword, doesn't repeat another, and that each description is in the right language. A second model call then proofreads the German. It caught 8 of 10 faulty test sentences. After four failed attempts, the card keeps its source sentences and is logged as `Check this card`.
- **Pronunciation:** eSpeak NG, replaced by a Wiktionary transcription where the two clearly disagree. This raised exact agreement with Wiktionary from 33% (old deck) to 83%.
- **Pictures:** the model describes a scene and SDXL Turbo renders it. Both models don't fit into 24 GB together, so all text is generated first, then all pictures.
- **Caching:** all results are cached, so an interrupted build resumes in minutes.

Files: `app.py` (Anki packages, web interface, grammar cards), `enhance.py` (generation and checks), `pronounce.py` (IPA), `build_deck.py` (command-line builds and verification), `test_*.py` (21 tests).

## The decks

| Deck | Words | Cards |
|---|---|---|
| B1 | 2,632 (the 2,630 from the shared B1 deck, plus *abbiegen* and *abnehmen*, which the list skips) | 5,801 |
| B2 | 596 (after removing words already in B1 and repeats) | 1,360 |

Both decks include grammar examples and everyday situations, asked in both directions. They also have grammar tables that show only their headings on the front, covering cases, adjective endings, reflexive verbs, tenses, prepositions and 89 irregular verbs. The B2 source list had many errors; `data/B2_corrections.json` fixes 226 of them (*das Pfeil* → *der Pfeil*). The grammar tables, the newer examples and topics, and the corrections were written with Claude Opus 5.5.

## Verifications

Before saving, every deck is compared with its source: each word must have two cards, and its headword, translation, source sentences and recordings must match. The tests and a full dry run with stubbed models were run after each change. Claude Opus 5.5 also read a 20-word trial deck, every B2 headword, and every word where Wiktionary overrides eSpeak.

## Limitations

- **Generated text:** sentences and descriptions can still contain errors; about 5% of words are flagged.
- **Expert review:** no native speaker or teacher has reviewed the decks or the grammar content.
- **Pictures** can miss the intended meaning.
- **Recordings:** B2 words have none.

## Running it

```
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt -r requirements-images.txt
ollama pull qwen3.6-35b-a3b

python build_deck.py data/B1_Wortliste_DTZ_Goethe.apkg B1 --extra data/B1_extra_words.json
python build_deck.py data/B2_German_Vokab.apkg B2 --corrections data/B2_corrections.json \
  --exclude data/B1_Wortliste_DTZ_Goethe.apkg --exclude data/B1_extra_words.json --grammar-from B2
```

Pictures need CUDA-enabled [PyTorch](https://pytorch.org/get-started/locally/). Add `--sample 20` for a quick trial. Decks are saved in `enhanced_decks/` and imported into Anki with **File → Import**. The source word lists aren't included in this repository. To run the tests: `.venv/bin/python -m unittest test_app test_enhance`.

## Source decks

The vocabulary comes from two decks shared on AnkiWeb. They aren't my work and aren't included in this repository:

- **B1:** [B1_Wortliste_DTZ_Goethe](https://ankiweb.net/shared/info/1586166030). Its title refers to the Goethe/DTZ B1 word list. Its headwords, articles, plurals, verb forms, translations, example sentences and recordings are used unchanged.
- **B2:** [B2 German](https://ankiweb.net/shared/info/10281538). Its headwords and translations are used, corrected where noted in `data/B2_corrections.json`, which therefore quotes entries from this deck.

All credit for this material goes to the decks' authors. Decks built with this project contain their content, so share the built decks only as the original decks' terms allow.

## Licence

- **Code:** GPL-3.0 (`LICENSE`).
- **Source decks:** not covered by these licences. Their content belongs to their authors.
- **Grammar and topic content:** CC BY-SA 4.0 (`LICENSE-CONTENT`).
- **`german_ipa.tsv.gz`:** CC BY-SA 4.0, derived from [WikiPron](https://github.com/CUNY-CL/wikipron) and Wiktionary contributors (single words only, broad and narrow lists merged).
- **Grammar scope:** based on the Goethe [A1](https://www.goethe.de/pro/relaunch/prf/tr/Pruefungsziele_Testbeschreibung_A1_SD1.pdf), [A2](https://lernplattform.goethe.de/pluginfile.php/5484918/mod_resource/content/4/V3_DT_online_A2-Inhalt_1-18_gesamt_de_FINAL.pdf) and [B1](https://lernen.goethe.de/deutschonline/B1/PDF/DT_online_B1-Inhalt_1-18.pdf) outlines.
- **SDXL Turbo:** under Stability AI's non-commercial licence.
