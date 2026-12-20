"""Generate bilingual vocabulary notes and package them for Anki."""
from datetime import datetime
import hashlib
import html
import io
import json
import re
import shutil
import sqlite3
import tempfile
import zipfile
from pathlib import Path

FIELDS = ["English", "EnglishIPA", "EnglishExample", "German", "GermanIPA",
          "GermanExample", "VerbLabels", "Image"]
MODEL_FIELDS = FIELDS[1:7]


def save_completed_deck(name, package):
    directory = Path(__file__).resolve().parent / "enhanced_decks"
    directory.mkdir(exist_ok=True)
    timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    with tempfile.TemporaryDirectory(dir=directory) as staging:
        filename = f"{name} {timestamp}-{Path(staging).name[3:]}.apkg"
        staged = Path(staging) / filename
        staged.write_bytes(package)
        return staged.replace(directory / filename)


def words(lines):
    return list(dict.fromkeys(line.strip() for line in lines if line.strip()))


def read_deck(data, raw=False):
    """Group source notes by type, retaining their identities and field alignment."""
    import zstandard
    groups = {}
    with zipfile.ZipFile(io.BytesIO(data)) as archive, tempfile.TemporaryDirectory() as tmp:
        name = next((n for n in ("collection.anki21b", "collection.anki21", "collection.anki2")
                     if n in archive.namelist()), None)
        if not name:
            raise ValueError("The package contains no Anki collection.")
        path = Path(tmp) / "collection.db"
        with archive.open(name) as src, path.open("wb") as dst:
            if name.endswith("21b"):
                zstandard.ZstdDecompressor().copy_stream(src, dst)
            else:
                shutil.copyfileobj(src, dst)
        db = sqlite3.connect(path)
        db.create_collation("unicase", lambda a, b: (a.casefold() > b.casefold()) - (a.casefold() < b.casefold()))
        try:
            modern = db.execute("SELECT 1 FROM sqlite_master WHERE name='fields'").fetchone()
            if modern:
                fields = db.execute("SELECT ntid, ord, name FROM fields").fetchall()
            else:
                models = json.loads(db.execute("SELECT models FROM col").fetchone()[0])
                fields = [(int(mid), f["ord"], f["name"]) for mid, m in models.items()
                          for f in m["flds"]]
            names = {(mid, index): label for mid, index, label in fields}
            for mid, guid, packed in db.execute("SELECT mid, guid, flds FROM notes ORDER BY id"):
                values = {}
                for index, value in enumerate(packed.split("\x1f")):
                    label = names.get((mid, index))
                    if label and raw:
                        values[label] = value
                    elif label:
                        value = re.sub(r"<br\s*/?>|</(?:p|div)>", " ", value, flags=re.I)
                        values[label] = html.unescape(re.sub(r"<[^>]*>|\[sound:[^\]]*\]", "", value)).strip()
                if values:
                    groups.setdefault(mid, []).append((guid, values))
        finally:
            db.close()
    return groups


def generate(word, model, supplied=None):
    import requests
    prompt = ("Translate the English vocabulary item into German. Return a JSON object with "
              "these string keys: EnglishIPA, EnglishExample, German, GermanIPA, GermanExample, "
              "VerbLabels. Include der/die/das for nouns and the reflexive pronoun for reflexive "
              "verbs. VerbLabels is separable, reflexive, both as applicable, or an empty string. "
              "Provide natural paired example sentences with the same meaning and IPA for both "
              "headwords. The English item is " + json.dumps(word))
    if supplied:
        prompt += " Match the sense and examples in these existing fields: " + json.dumps(supplied)
    response = requests.post("http://127.0.0.1:11434/api/generate", json={
        "model": model, "prompt": prompt, "stream": False, "format": "json"}, timeout=(5, 180))
    response.raise_for_status()
    entry = json.loads(response.json()["response"])
    if not isinstance(entry, dict) or any(not isinstance(entry.get(k), str) or
            (k != "VerbLabels" and not entry[k].strip()) for k in MODEL_FIELDS):
        raise ValueError("The model returned incomplete card fields.")
    return {"English": word, **{k: entry[k].strip() for k in MODEL_FIELDS}}


def add_grammar(deck, through="B1", start="A1"):
    import genanki
    model = genanki.Model(1947851340, "German grammar practice",
        fields=[{"name": name} for name in ("Prompt", "Answer", "Explanation")],
        templates=[{"name": "Practice", "qfmt": "{{Prompt}}",
                    "afmt": "{{FrontSide}}<hr id=answer><b>{{Answer}}</b><p>{{Explanation}}</p>"}])
    for line in Path(__file__).with_name("grammar_cards.txt").read_text(encoding="utf-8").splitlines():
        if line.startswith("#") or not line.strip():
            continue
        level, topic, prompt, answer, explanation = line.split("|")
        if not start <= level <= through:
            continue
        deck.add_note(genanki.Note(model=model, guid=genanki.guid_for("grammar", prompt),
            fields=[html.escape(value) for value in (prompt, answer, explanation)],
            tags=[level, "Grammar::" + topic.replace(" ", "_")]))


    if through >= "B1":
        add_grammar_examples(deck, through, start)
        add_grammar_tables(deck, through, start)


def add_grammar_examples(deck, through="B1", start="A1"):
    import genanki
    model = genanki.Model(1947851471, "German grammar examples",
        fields=[{"name": name} for name in ("Pattern", "German", "English", "Explanation")],
        templates=[{"name": "Example", "qfmt": "<b>{{Pattern}}</b><p>{{German}}</p>",
                    "afmt": "{{FrontSide}}<hr id=answer>{{English}}<p>{{Explanation}}</p>"},
                   {"name": "Produce German", "qfmt": "<b>{{Pattern}}</b><p>{{English}}</p>",
                    "afmt": "{{FrontSide}}<hr id=answer>{{German}}<p>{{Explanation}}</p>"}])
    source = Path(__file__).with_name("grammar_examples.txt")
    level = "B1"
    for line in source.read_text(encoding="utf-8").splitlines():
        if line.startswith("# "):
            level = line[2:].strip()
            continue
        if not start <= level <= through:
            continue
        pattern, german, english, explanation = line.split("|")
        deck.add_note(genanki.Note(model=model, guid=genanki.guid_for("grammar-example", pattern),
            fields=[html.escape(v) for v in (pattern, german, english, explanation)],
            tags=[level, "Grammar::Examples"]))


def add_b1_examples(deck):
    add_grammar_examples(deck)
    add_grammar_tables(deck)
    add_topic_examples(deck)


def read_grammar_tables():
    """Yield level, title, note and rows for each table; the first row holds the column headings."""
    level, title, note, rows = None, None, None, []
    source = Path(__file__).with_name("grammar_tables.txt")
    for line in [*source.read_text(encoding="utf-8").splitlines(), "# end"]:
        if line.startswith("#"):
            if rows:
                yield level, title, note, rows
                rows = []
            if line.startswith("## "):
                title, note = line[3:].split("|")
            else:
                level = line[2:].strip()
        elif line.strip():
            rows.append(line.split("|"))


def add_grammar_tables(deck, through="B1", start="A1"):
    """Add tables whose front shows only the headings, so they can be filled in from memory."""
    import genanki
    model = genanki.Model(1947851473, "German grammar tables",
        fields=[{"name": name} for name in ("Title", "Blank", "Table", "Note")],
        templates=[{"name": "Fill in the table", "qfmt": "<h3>{{Title}}</h3>{{Blank}}",
                    "afmt": "<h3>{{Title}}</h3>{{Table}}<p>{{Note}}</p>"}],
        css=".card {font:18px sans-serif;text-align:center} table {border-collapse:collapse;margin:auto} "
            "th,td {border:1px solid #8888;padding:5px 9px;text-align:left} p {font-style:italic}")

    def render(rows, blank):
        lines = ["<tr>" + "".join(f"<th>{html.escape(cell)}</th>" for cell in rows[0]) + "</tr>"]
        for row in rows[1:]:
            cells = ["…" if blank else html.escape(cell) for cell in row[1:]]
            lines.append(f"<tr><th>{html.escape(row[0])}</th>" + "".join(f"<td>{cell}</td>" for cell in cells) + "</tr>")
        return "<table>" + "".join(lines) + "</table>"

    for level, title, note, rows in read_grammar_tables():
        if start <= level <= through:
            deck.add_note(genanki.Note(model=model, guid=genanki.guid_for("grammar-table", title),
                fields=[html.escape(title), render(rows, True), render(rows, False), html.escape(note)],
                tags=[level, "Grammar::Tables"]))


def add_topic_examples(deck, through="B1", start="A1"):
    import genanki
    model = genanki.Model(1947851472, "German everyday examples",
        fields=[{"name": name} for name in ("Topic", "Situation", "German", "English")],
        templates=[{"name": "Example", "qfmt": "<b>{{Situation}}</b><p>{{German}}</p>",
                    "afmt": "{{FrontSide}}<hr id=answer>{{English}}"},
                   {"name": "Produce German", "qfmt": "<b>{{Situation}}</b><p>{{English}}</p>",
                    "afmt": "{{FrontSide}}<hr id=answer>{{German}}"}])
    source = Path(__file__).with_name("b1_topic_examples.txt")
    level = "B1"
    for line in source.read_text(encoding="utf-8").splitlines():
        if line.startswith("# "):
            level = line[2:].strip()
            continue
        if not start <= level <= through:
            continue
        topic, situation, german, english = line.split("|")
        deck.add_note(genanki.Note(model=model, guid=genanki.guid_for("b1-topic", topic, situation),
            fields=[html.escape(v) for v in (topic, situation, german, english)],
            tags=[level, "Examples::" + topic.replace(" ", "_")]))


def export(entries, images, include_grammar=False):
    import genanki
    front = "<h2>{{English}}</h2>{{Image}}<p>{{EnglishIPA}}</p>{{EnglishExample}}"
    back = "<h2>{{German}}</h2>{{VerbLabels}}{{Image}}<p>{{GermanIPA}}</p>{{GermanExample}}"
    sides = [side for side in ("FrontNotes", "BackNotes") if any(row.get(side) for row in entries)]
    if "FrontNotes" in sides:
        front += "{{FrontNotes}}"
    if "BackNotes" in sides:
        back += "{{BackNotes}}"
    model_id = 1947851302 if not sides else 1947851310 + int("FrontNotes" in sides) + 2 * int("BackNotes" in sides)
    model = genanki.Model(model_id, "English to German Vocabulary",
                          fields=[{"name": k} for k in FIELDS + sides],
                          templates=[{"name": "Translate", "qfmt": front, "afmt": back}],
                          css=".card {font: 20px sans-serif; text-align:center} img {max-height:240px}")
    deck = genanki.Deck(1947851303, "German Vocabulary")
    if include_grammar:
        deck = genanki.Deck(1947851339, "German B1")
        add_grammar(deck)
    with tempfile.TemporaryDirectory() as tmp:
        media = set()
        for row in entries:
            word = row["English"]
            picture = ""
            if word.casefold() in images:
                suffix, data = images[word.casefold()]
                filename = hashlib.sha256(data).hexdigest() + suffix
                path = Path(tmp) / filename
                path.write_bytes(data)
                media.add(str(path))
                picture = f'<div><img src="{filename}"></div>'
            values = [html.escape(row[k]) for k in FIELDS[:-1]] + [picture]
            for side in sides:
                values.append("".join(f"<p><b>{html.escape(label)}</b> {html.escape(value)}</p>"
                                      for label, value in row.get(side, [])))
            guid = genanki.guid_for("de-vocab-import", row["_guid"]) if "_guid" in row else genanki.guid_for("de-vocab", word)
            deck.add_note(genanki.Note(model=model, guid=guid, fields=values))
        package = genanki.Package(deck)
        package.media_files = sorted(media)
        target = Path(tmp) / "deck.apkg"
        package.write_to_file(str(target))
        return target.read_bytes()


def main():
    import streamlit as st
    st.title("German vocabulary deck builder")
    source = st.radio("Source", ["Enhance a word deck", "Word list", "Manual field mapping"], horizontal=True)
    if source == "Enhance a word deck":
        from enhance import deck_ui
        deck_ui(st)
        return
    mapping = {}
    if source == "Word list":
        upload = st.file_uploader("Upload a UTF-8 word list", type=["txt"])
        try:
            initial = upload.getvalue().decode("utf-8-sig") if upload else ""
        except UnicodeDecodeError:
            st.error("Save your list as UTF-8 and upload it again.")
            return
        selected = [{"English": word} for word in words(st.text_area("One English word or phrase per line", initial).splitlines())]
    else:
        upload = st.file_uploader("Upload an Anki deck", type=["apkg"])
        if not upload:
            return
        try:
            groups = read_deck(upload.getvalue())
        except Exception as exc:
            st.error(f"Could not read the deck. {exc}")
            return
        if not groups:
            st.warning("The deck contains no note fields.")
            return
        mid = st.selectbox("Note type to import", list(groups),
                           format_func=lambda key: f"{key} · {len(groups[key])} notes")
        notes = groups[mid]
        labels = list(dict.fromkeys(label for _, fields in notes for label in fields))
        st.write("Preview of source text fields")
        st.dataframe([fields for _, fields in notes[:5]])
        english = st.selectbox("Field containing the English vocabulary", labels,
                               index=labels.index("English") if "English" in labels else 0)
        mapping[english] = "English"
        options = ["Skip", "FrontNotes", "BackNotes", *MODEL_FIELDS]
        for label in labels:
            if label != english:
                mapping[label] = st.selectbox(f"Use {label} as", options,
                    index=options.index(label) if label in MODEL_FIELDS else 0,
                    key=f"map-{mid}-{label}")
        targets = [target for target in mapping.values() if target in MODEL_FIELDS]
        if len(set(targets)) != len(targets):
            st.warning("Choose only one source field for each standard card field.")
            return
        selected = []
        for guid, fields in notes:
            if not fields.get(english):
                continue
            row = {"_guid": guid}
            for label, target in mapping.items():
                value = fields.get(label, "")
                if value and target in ("FrontNotes", "BackNotes"):
                    row.setdefault(target, []).append((label, value))
                elif value and target != "Skip":
                    row[target] = value
            selected.append(row)
    pictures = st.file_uploader("Optional images · match each filename to an English word",
                                type=["png", "jpg", "jpeg", "webp"], accept_multiple_files=True)
    images = {Path(p.name).stem.casefold(): (Path(p.name).suffix.lower(), p.getvalue())
              for p in pictures}
    include_grammar = st.checkbox("Include A1, A2 and B1 grammar practice", value=True)
    model = st.text_input("Installed Ollama model", "qwen2.5:14b").strip()
    if st.button("Generate deck", disabled=not selected or not model):
        st.session_state.pop("package", None)
        rows = []
        progress = st.progress(0)
        cache = st.session_state.setdefault("translations", {})
        try:
            for i, row in enumerate(selected):
                word = row["English"]
                supplied = {k: row[k] for k in MODEL_FIELDS if k in row}
                key = (model, word, tuple(supplied.items()))
                if len(supplied) < len(MODEL_FIELDS):
                    if key not in cache:
                        cache[key] = generate(word, model, supplied)
                    row = {**cache[key], **row}
                rows.append(row)
                progress.progress((i + 1) / len(selected))
            package = export(rows, images, include_grammar)
            saved = save_completed_deck("German Vocabulary", package)
            st.session_state.package = (saved, package)
        except Exception as exc:
            st.error(f"Generation stopped at {word!r}. {exc}")
    if "package" in st.session_state:
        saved, package = st.session_state.package
        st.caption(f"Saved in enhanced_decks/{saved.name}")
        st.download_button("Download last generated deck", package, saved.name, "application/octet-stream")


if __name__ == "__main__":
    main()
