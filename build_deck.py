"""Build and verify an enhanced deck from the command line."""
import argparse
import collections
import html
import io
import json
import random
import re
import sqlite3
import tempfile
import time
import zipfile
from pathlib import Path

import genanki
from PIL import Image

from app import read_deck, save_completed_deck
from enhance import DEFAULT_MODEL, LEVELS, enhance, german_side, manifest, model_for_vocab, source_facts


def verify(package, groups, level):
    """Compare the finished package with its source and return a short summary."""
    vocab = model_for_vocab()
    expected = {}
    for rows in groups.values():
        side = german_side(rows)
        for guid, fields in rows:
            expected[genanki.guid_for("enhanced", level, guid)] = (
                source_facts(fields, side), set(re.findall(r"\[sound:([^\]]+)\]", "\n".join(fields.values()))))
    with zipfile.ZipFile(io.BytesIO(package)) as archive, tempfile.TemporaryDirectory() as tmp:
        if archive.testzip() is not None:
            raise ValueError("The package is damaged.")
        media = {name: index for index, name in manifest(archive).items()}
        db = sqlite3.connect(archive.extract("collection.anki2", tmp))
        try:
            models = json.loads(db.execute("select models from col").fetchone()[0])
            names = {int(mid): m["name"] for mid, m in models.items()}
            cards = collections.Counter(names[mid] for mid, in db.execute(
                "select n.mid from cards c join notes n on n.id = c.nid"))
            per_note = {n for n, in db.execute(
                "select count(*) from cards c join notes n on n.id = c.nid where n.mid = ? group by n.id",
                (vocab.model_id,))}
            notes = db.execute("select guid, flds from notes where mid = ?", (vocab.model_id,)).fetchall()
        finally:
            db.close()
        if per_note != {2} or {guid for guid, _ in notes} != expected.keys():
            raise ValueError("Vocabulary cards are missing.")
        images, without = set(), 0
        for guid, packed in notes:
            fields = dict(zip([f["name"] for f in vocab.fields], packed.split("\x1f"), strict=True))
            facts, sounds = expected[guid]
            for name in ("English", "German", "Usage", "UsageGerman", "EnglishIPA", "GermanIPA", "Examples"):
                if not fields[name].strip("/ "):
                    raise ValueError(f"{fields['German']}: {name} is empty.")
            for name in ("German", "English"):
                if facts[name] and html.unescape(fields[name]) != facts[name]:
                    raise ValueError(f"{fields['German']}: {name} differs from the source.")
            if any(html.escape(p["German"]) not in fields["Examples"] for p in facts["Examples"]):
                raise ValueError(f"{fields['German']}: a source example is missing.")
            if set(re.findall(r"\[sound:([^\]]+)\]", fields["Recordings"])) != sounds or not sounds <= media.keys():
                raise ValueError(f"{fields['German']}: a recording is missing.")
            pictures = [html.unescape(n) for n in re.findall(r'<img src="([^"]+)">', fields["Image"])]
            without += not pictures
            images.update(pictures)
        for name in images:
            with Image.open(io.BytesIO(archive.read(media[name]))) as picture:
                picture.load()
    return (f"Verified {len(notes)} words, {sum(cards.values())} cards {dict(cards)}, "
            f"{len(images)} pictures, {without} words without a picture")


def add_extra_words(groups, path):
    """Add words the source deck lacks, skipping any it already contains."""
    known = {source_facts(fields)["German"].casefold() for rows in groups.values() for _, fields in rows}
    extra = [("extra-" + fields["base_d"], fields) for fields in json.loads(path.read_text(encoding="utf-8"))
             if source_facts(fields)["German"].casefold() not in known]
    if extra:
        groups["extra"] = extra
    return len(extra)


def prepare_words(groups, corrections, excluded):
    """Apply corrections, then drop repeats and words that another deck already teaches."""
    known, unused, counts = set(), set(corrections), collections.Counter()
    for path in excluded:
        if path.suffix == ".json":
            known |= {source_facts(f)["German"].casefold() for f in json.loads(path.read_text(encoding="utf-8"))}
            continue
        for rows in read_deck(path.read_bytes(), raw=True).values():
            side = german_side(rows)
            known |= {source_facts(fields, side)["German"].casefold() for _, fields in rows}
    # These share their spelling with a B1 word but teach another meaning.
    known -= {"abnehmen", "anziehen", "leisten"} if excluded else set()
    prepared, seen = {}, set()
    for mid, rows in groups.items():
        side = german_side(rows)
        for guid, fields in rows:
            facts = source_facts(fields, side)
            original = facts["German"]
            if original in corrections:
                unused.discard(original)
                if corrections[original] is None:
                    counts["repeated"] += 1
                    continue
                facts["German"], facts["English"] = corrections[original]
                counts["corrected"] += 1
            word = facts["German"].casefold()
            if word in known or word in seen:
                counts["already known" if word in known else "repeated"] += 1
                continue
            seen.add(word)
            row = {"German": facts["German"], "English": facts["English"]} if original in corrections else fields
            prepared.setdefault(f"{mid}-corrected" if original in corrections else mid, []).append((guid, row))
    if unused:
        raise ValueError(f"Corrections match no source word: {sorted(unused)}")
    print(f"Prepared {sum(map(len, prepared.values()))} words: {dict(counts)}", flush=True)
    return prepared


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("level", choices=LEVELS)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--extra", type=Path, help="JSON file with additional words in the B1 source format")
    parser.add_argument("--corrections", type=Path, help="JSON object: source headword to [German, English] or null")
    parser.add_argument("--exclude", type=Path, action="append", default=[],
                        help="leave out words already in this deck or JSON word list")
    parser.add_argument("--grammar-from", choices=LEVELS, default="A1", help="lowest grammar level to include")
    parser.add_argument("--sample", type=int, help="build only this many randomly chosen words")
    parser.add_argument("--cache", type=Path, default=Path.home() / ".german-vocabulary" / "enrichment.sqlite3")
    args = parser.parse_args()
    data = args.source.read_bytes()
    groups = read_deck(data, raw=True)
    if args.corrections or args.exclude:
        corrections = json.loads(args.corrections.read_text(encoding="utf-8")) if args.corrections else {}
        groups = prepare_words(groups, corrections, args.exclude)
    if args.extra:
        print(f"Added {add_extra_words(groups, args.extra)} extra words", flush=True)
    if args.sample:
        chosen = random.Random(11).sample([(mid, row) for mid, rows in groups.items() for row in rows], args.sample)
        groups = {}
        for mid, row in chosen:
            groups.setdefault(mid, []).append(row)
    total = sum(map(len, groups.values()))
    words = len({guid for rows in groups.values() for guid, _ in rows})
    if words != total:
        raise ValueError(f"{total - words} source notes share an identity and would be lost.")
    print(f"Building {total} {args.level} words with {args.model}", flush=True)
    shown = -1

    def progress(fraction):
        nonlocal shown
        if int(fraction * 100) > shown:
            shown = int(fraction * 100)
            print(f"{time.strftime('%H:%M:%S')} Progress {shown}%", flush=True)

    args.cache.parent.mkdir(exist_ok=True)
    package = enhance(data, groups, args.level, args.model, progress, args.cache, auto_pictures=True,
                      grammar_from=args.grammar_from)
    print(verify(package, groups, args.level), flush=True)
    name = f"German {args.level} Enhanced" + (f" - test of {total} words" if args.sample else "")
    print("Completed:", save_completed_deck(name, package), flush=True)


if __name__ == "__main__":
    main()
