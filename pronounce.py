"""IPA from eSpeak NG, cross-checked against Wiktionary transcriptions."""
import ctypes
import difflib
import functools
import gzip
import re
import threading
from pathlib import Path

LEXICON = Path(__file__).with_name("german_ipa.tsv.gz")
CONSONANTS = "bcdfghjklmnpqstvwxzçðŋɡɹʁʃʒθʔ"
ONSETS = {"", *CONSONANTS} - {"ŋ"} | set(
    "ts tʃ dʒ pf kv ks ps ʃt ʃp ʃv ʃm ʃn ʃl ʃʁ ʃtʁ ʃpʁ ʃpl tsv tʁ dʁ kʁ ɡʁ bʁ pʁ fʁ pfl pfʁ "
    "bl pl kl ɡl fl sl kn ɡn st sp sk stʁ spʁ skʁ sm sn sv sw tɹ dɹ kɹ ɡɹ bɹ pɹ fɹ θɹ ʃɹ stɹ "
    "spɹ skɹ spl skw kw tw pj bj kj fj mj hj vj spj stj skj".split())
_lock = threading.Lock()


@functools.lru_cache(maxsize=1)
def _engine():
    import espeakng_loader
    lib = ctypes.CDLL(str(espeakng_loader.get_library_path()))
    lib.espeak_Initialize.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_char_p, ctypes.c_int]
    lib.espeak_SetVoiceByName.argtypes = [ctypes.c_char_p]
    lib.espeak_TextToPhonemes.argtypes = [ctypes.POINTER(ctypes.c_char_p), ctypes.c_int, ctypes.c_int]
    lib.espeak_TextToPhonemes.restype = ctypes.c_char_p
    if lib.espeak_Initialize(2, 0, str(espeakng_loader.get_data_path()).encode(), 0) < 0:
        raise RuntimeError("eSpeak NG could not start.")
    return lib


def _espeak(text, voice):
    with _lock:
        lib = _engine()
        if lib.espeak_SetVoiceByName(voice.encode()) != 0:
            raise RuntimeError(f"eSpeak NG has no voice {voice}.")
        pointer = ctypes.c_char_p(text.encode())
        clauses = []
        while pointer.value:
            clauses.append((lib.espeak_TextToPhonemes(ctypes.byref(pointer), 1, 2) or b"").decode())
    return re.sub(r"\([a-z-]+\)", "", " ".join(clauses)).strip()


def _stress_onsets(text):
    """Move stress marks from the vowel to the start of the syllable."""
    def move(match):
        cluster = match[1]
        for start in range(len(cluster) + 1):
            if cluster[start:] in ONSETS:
                return cluster[:start] + match[2] + cluster[start:]
    return re.sub(rf"([{CONSONANTS}]*)([ˈˌ])(?![{CONSONANTS}])", move, text)


@functools.lru_cache(maxsize=1)
def _lexicon():
    entries = {}
    with gzip.open(LEXICON, "rt", encoding="utf-8") as source:
        for line in source:
            word, *variants = line.rstrip("\n").split("\t")
            entries[word] = variants
    return entries


def _skeleton(text):
    text = text.replace("ɐ̯", "ʁ")
    text = re.sub(r"[ˈˌ.ʔ\s\u0300-\u036f]", "", text)
    for old, new in (("ɐ", "ʁ"), ("əʁ", "ʁ"), ("ɛʁ", "ʁ"), ("aɛ", "aɪ"), ("ɔʏ", "ɔɪ"),
                     ("ən", "n"), ("əl", "l"), ("əm", "m")):
        text = text.replace(old, new)
    return text


def _syllables(text):
    return len(re.findall(r"[aeiouyøœɛɪɔʊʏəɐ]+ː?", _skeleton(text)))


def german_ipa(text):
    text = re.sub(r"\([^)]*\)", " ", text)
    text = re.sub(r"\+?\s*\b(akk|dat|gen|akkusativ|dativ|genitiv)\b\.?", " ", text, flags=re.I)
    for short, full in (("jdn", "jemanden"), ("jdm", "jemandem"), ("jds", "jemandes"), ("etw", "etwas")):
        text = re.sub(rf"\b{short}\b\.?", full, text)
    text = " ".join(re.sub(r"[/+]", " ", text).split()).strip(" -,")
    # The article is omitted: it is unstressed and the same on every noun.
    word = re.sub(r"^(?:der|die|das)\s+", "", text)
    spoken = _espeak(word, "de")
    for old, new in (("ɑ", "a"), ("ɾ", "r"), ("ɜ", "ɐ"), ("g", "ɡ"), ("ɔø", "ɔʏ")):
        spoken = spoken.replace(old, new)
    spoken = re.sub(r"(?<=[aeiouyøœɛɪɔʊʏə])(ː?)r(?=[ˈˌ]?[^aeiouyøœɛɪɔʊʏəɐˈˌː]|$)", r"\1ɐ̯", spoken)
    spoken = _stress_onsets(spoken.replace("r", "ʁ"))
    known = _lexicon().get(word, [])
    if known:
        score = {v: difflib.SequenceMatcher(None, _skeleton(spoken), _skeleton(v)).ratio()
                 - 0.2 * (v.rstrip("ː")[-1] != spoken.rstrip("ː")[-1]) for v in known}
        closest = max(known, key=score.get)
        if score[closest] < 0.8 or _syllables(spoken) > max(map(_syllables, known)):
            spoken = re.sub("[\u0361\u032f](?!$)", "", closest) if "ɐ̯" not in closest else closest
            for old, new in (("r", "ʁ"), ("ʀ", "ʁ"), ("χ", "x"), ("ä", "a"), ("g", "ɡ"), ("\u0361", "")):
                spoken = spoken.replace(old, new)
    return f"/{spoken}/"


def english_ipa(text):
    text = re.sub(r"\([^)]*\)", " ", text)
    for short, full in (("sth", "something"), ("sb", "somebody"), ("so", "someone")):
        text = re.sub(rf"\b{short}\.", full, text)
    text = re.sub(r"\bsth\b", "something", text)
    parts = [" ".join(p.split()) for p in re.split(r"[,;/]", text)]
    return "/" + ", ".join(_stress_onsets(_espeak(p, "en-us")).replace("ᵻ", "ɪ") for p in parts if p) + "/"
