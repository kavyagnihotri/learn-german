# German vocabulary deck builder

Run the app on the PC with the RTX 3090. Install Python 3.9 or newer and Ollama, then open PowerShell in this folder and run:

```powershell
py -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
ollama pull qwen2.5:14b
.\.venv\Scripts\python -m streamlit run app.py
```

Keep Ollama running locally. If its desktop app is closed, start it or run `ollama serve`. The app uses localhost port 11434. You can enter another installed Ollama model in the web interface.

## Project folders

Keep starting Anki packages in `data/`. Every successful app build writes a uniquely named package in `enhanced_decks/` beside the app on the generation computer. The download button provides an additional copy.

### Build from a base deck

Choose **Enhance a word deck**, upload an Anki package and click **Build enhanced deck**. The app suggests the level from the filename and defaults to B1. The source fields, including German-only or bilingual notes, are passed to your local Ollama model. In the expander you can exclude unrelated note types or change the model. Include only vocabulary notes for enrichment.

**Automatically illustrate vocabulary** is enabled by default. On the RTX PC, install CUDA-enabled PyTorch into the same virtual environment using the [PyTorch installer](https://pytorch.org/get-started/locally/), then run `python -m pip install -r requirements-images.txt` with that environment active. Verify with `python -c "import torch; print(torch.cuda.is_available())"` (expected: True). The first illustrated build downloads [SDXL Turbo](https://huggingface.co/stabilityai/sdxl-turbo). Ollama selects concrete senses and describes a scene. The image model renders locally and the app embeds the JPEG on both faces. Existing pictures take precedence, abstract items can be skipped, and completed pictures are cached for retries. Disable the checkbox for text-only generation with source media.

Under **Add pictures (optional)**, select PNG, JPEG or WebP files. Name a file after a headword for automatic matching, or choose its note in the dropdown. Check the sense when several notes share a word. The picture is embedded on both faces.

Each source note produces two cards, English to German and German to English, with the picture on both sides. When the source deck states the headword, article, forms, translation or example sentences, those are copied and the model cannot change them. The model writes a German and an English description, two further examples and any fixed preposition. Each text is checked for the headword, the right language and repeated sentences, then proofread by a second model call and retried when it fails. Words that still fail are listed in the build log as "Check this card". Review the output for accuracy.

IPA comes from eSpeak NG. `german_ipa.tsv.gz` holds Wiktionary transcriptions (CC BY-SA, collected by WikiPron) and replaces eSpeak's result when the two clearly disagree; those entries have no stress marks.

A B1 deck also contains the sentences in `grammar_examples.txt` (A1 to B1) and `b1_topic_examples.txt`, in both directions, and the tables in `grammar_tables.txt`, whose front shows only the headings. Other levels use the exercises in `grammar_cards.txt`, and from B2 also the sentences in `grammar_examples.txt`. C1 and C2 also receive a generated set of 24 exercises. Completed responses are cached under `~/.german-vocabulary` on the generation PC so the same build can resume.

To build from the command line and verify that every source word is present:

```
python build_deck.py data/B1_Wortliste_DTZ_Goethe.apkg B1
```

Add `--sample 20` for a quick trial, or `--extra data/B1_extra_words.json` to include words missing from the source deck.

The B2 deck leaves out words from the B1 deck, fixes known mistakes in its source list, and contains only B2 grammar and topics:

```
python build_deck.py data/B2_German_Vokab.apkg B2 --corrections data/B2_corrections.json --exclude data/B1_Wortliste_DTZ_Goethe.apkg --exclude data/B1_extra_words.json --grammar-from B2
```

### Word lists and manual field mapping

Paste one English word or phrase per line, upload a UTF-8 text file, or upload an Anki package and choose the field with the English vocabulary. For pictures, upload matching image files such as `apple.jpg` for “apple”. For an Anki package, select one note type and preview its text fields. Choose the English headword, then map other fields to German, IPA, examples, or verb labels. Choose FrontNotes or BackNotes to display extra text under its original label, or Skip to omit it. Mapped values take priority over generated text. Each source note with a headword produces a separate card. Embedded media and HTML formatting are omitted during text import. Upload pictures separately.

Click **Generate deck**, then download the package. Each card prompts in English and displays the German translation on the back. Both faces include IPA, a matching example sentence, and any supplied picture. Pronunciation is written IPA. Review the generated articles, verb labels, IPA and examples in Anki's browser.

Copy the downloaded .apkg to your Mac and open it with Anki, or choose **File → Import** in Anki. Only the generation PC needs Python and Ollama.

Run the tests with the virtual environment's Python using `python -m unittest test_app test_enhance`.

## Grammar coverage

The **Include A1, A2 and B1 grammar practice** checkbox adds the grammar bank to your vocabulary export. You can import the grammar preview package on its own. Both exports use the German B1 deck and stable grammar note IDs. Filter by A1, A2 or B1 and the Grammar topic tags.

The learning target is Goethe-Zertifikat B1 within the CEFR, with A1 and A2 grammar review. The CEFR describes communicative abilities. For German structures, consult the [Goethe A1 grammar inventory](https://www.goethe.de/pro/relaunch/prf/tr/Pruefungsziele_Testbeschreibung_A1_SD1.pdf), [Goethe A2 course outline](https://lernplattform.goethe.de/pluginfile.php/5484918/mod_resource/content/4/V3_DT_online_A2-Inhalt_1-18_gesamt_de_FINAL.pdf) and [Goethe B1 course outline](https://lernen.goethe.de/deutschonline/B1/PDF/DT_online_B1-Inhalt_1-18.pdf). The Council of Europe also lists *Profile deutsch* among its [German-specific reference descriptions](https://www.coe.int/en/web/common-european-framework-reference-languages/reference-level-descriptions-rlds-developed-so-far).

The original 106 cards follow a [vhs course sequence](https://www.vhs-lernportal.de/wws/anleitungen-und-handreichungen.php). The Goethe cross-check adds A1 formulaic requests, A2 agreement and clause practice, and B1 noun formation, declension and clause linking. Tags indicate suggested study stages. A complete item-by-item audit against all three Goethe inventories is pending. Goethe course outlines describe taught material. The [exam objectives](https://www.goethe.de/de/spr/prf.html) describe the skills assessed.
