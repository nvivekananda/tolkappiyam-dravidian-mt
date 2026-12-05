import glob
import hashlib
import json
import os
import re
import sqlite3
import time
import unicodedata

DB_PATH = "dravidian_mt_v400.db"
PATCH_DIR = "patches"
TARGET_LANGS = ["ML", "KN", "TE", "EN"]

SCRIPT_RANGES = {
    "ML": (0x0D00, 0x0D7F),
    "KN": (0x0C80, 0x0CFF),
    "TE": (0x0C00, 0x0C7F),
    "EN": (0x0020, 0x007E),
}

EN_IRREGULAR_PAST = {
    "throw": "threw",
    "fall": "fell",
    "come": "came",
    "go": "went",
    "give": "gave",
    "take": "took",
    "see": "saw",
    "eat": "ate",
    "drink": "drank",
    "run": "ran",
    "write": "wrote",
    "speak": "spoke",
    "sing": "sang",
    "do": "did",
    "make": "made",
    "say": "said",
    "tell": "told",
    "buy": "bought",
    "hit": "hit",
    "fly": "flew",
}

EN_POSTPOSITION_VERBS = {
    "நோக்கு": "at",
    "பற்றி": "about",
    "சுற்றி": "around",
}


def normalize_nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text.strip())


def file_sha256(filepath: str) -> str:
    h = hashlib.sha256()
    with open(filepath, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_script_isolation(text: str, lang: str) -> str:
    low, high = SCRIPT_RANGES[lang]
    for ch in text:
        code = ord(ch)
        if ch.isalpha() and not (low <= code <= high):
            raise ValueError(f"Script leak in {lang}: '{ch}' (U+{code:04X})")
    return text


def to_english_past(base_verb: str) -> str:
    clean = base_verb.strip().lower()
    if clean in EN_IRREGULAR_PAST:
        return EN_IRREGULAR_PAST[clean]
    if clean.endswith("e"):
        return clean + "d"
    if len(clean) > 2 and clean.endswith("y") and clean[-2] not in "aeiou":
        return clean[:-1] + "ied"
    return clean + "ed"


def render_english_clause(tokens: list[dict]) -> str:
    """Deterministically reorders Tamil SOV clause tokens into natural English SVO."""
    if not tokens:
        return ""

    if any(t["pass"] or t["missing"] for t in tokens):
        return " ".join(t["surface"] for t in tokens)

    # Pass 1: Collapse [Noun + Postpositional Verb (e.g., மரத்தை நோக்கிக் -> at the tree)]
    collapsed = []
    i = 0
    while i < len(tokens):
        cur = tokens[i]
        nxt = tokens[i + 1] if i + 1 < len(tokens) else None
        if nxt and nxt["tag"] == "ADV_PART" and nxt["lemma"] in EN_POSTPOSITION_VERBS:
            prep = EN_POSTPOSITION_VERBS[nxt["lemma"]]
            noun_phrase = f"the {cur['surface']}" if cur["tag"].endswith("_SG") else cur["surface"]
            collapsed.append({"role": "PP", "text": f"{prep} {noun_phrase}"})
            i += 2
            continue
        collapsed.append({"role": "TOKEN", "token": cur})
        i += 1

    # Pass 2: Extract Subject, Direct Object, Prepositional Phrases, and Main Verb
    prefix_conj = ""
    subjects = []
    objects = []
    prep_phrases = []
    verbs = []

    for item in collapsed:
        if item["role"] == "PP":
            prep_phrases.append(item["text"])
            continue

        tok = item["token"]
        tag = tok["tag"]
        surf = tok["surface"]

        if tag.startswith("NOM_"):
            phrase = f"the {surf}" if tag == "NOM_SG" else surf
            subjects.append(phrase)
        elif tag.startswith("ACC_"):
            phrase = f"the {surf}" if tag == "ACC_SG" else surf
            objects.append(phrase)
        elif tag.startswith(("DAT_", "LOC_", "ABL_", "INS_")):
            prep_phrases.append(surf)
        elif tag == "PAST_CAUSAL":
            prefix_conj = "Because"
            verbs.append(to_english_past(surf))
        elif tag.startswith("PAST_"):
            verbs.append(to_english_past(surf))
        elif tag == "ADV_PART":
            verbs.append(to_english_past(surf))
        else:
            verbs.append(surf)

    # Assemble in English order: [Conjunction] + [Subject] + [Verb] + [Object] + [Prep Phrases]
    parts = []
    if prefix_conj:
        parts.append(prefix_conj)
    parts.extend(subjects)
    parts.extend(verbs)
    parts.extend(objects)
    parts.extend(prep_phrases)

    return " ".join(parts).strip()


def initialize_database() -> list[str]:
    """Runs once per app startup/cache refresh to sync patches/*.json into SQLite."""
    logs = []
    os.makedirs(PATCH_DIR, exist_ok=True)
    with sqlite3.connect(DB_PATH) as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS tamil_lexicon (
                lemma TEXT PRIMARY KEY, stem TEXT NOT NULL, paradigm TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS tamil_paradigms (
                paradigm TEXT, section TEXT, tag TEXT, suffix TEXT NOT NULL,
                drop_chars INTEGER DEFAULT 0, PRIMARY KEY (paradigm, section, tag)
            );
            CREATE TABLE IF NOT EXISTS tamil_surface_index (
                surface_iso TEXT, lemma TEXT, tag TEXT,
                PRIMARY KEY (surface_iso, lemma, tag)
            );
            CREATE TABLE IF NOT EXISTS bilingual_lexicon (
                src_lemma TEXT, target_lang TEXT, target_stem TEXT NOT NULL,
                paradigm TEXT NOT NULL, PRIMARY KEY (src_lemma, target_lang)
            );
            CREATE TABLE IF NOT EXISTS target_paradigms (
                target_lang TEXT, paradigm TEXT, section TEXT, tag TEXT,
                template TEXT NOT NULL, PRIMARY KEY (target_lang, paradigm, section, tag)
            );
            CREATE TABLE IF NOT EXISTS build_meta (
                key TEXT PRIMARY KEY, value TEXT NOT NULL
            );
        """)

        applied = 0
        for filepath in sorted(glob.glob(os.path.join(PATCH_DIR, "*.json"))):
            filename = os.path.basename(filepath)
            meta_key = f"patch:{filename}"
            digest = file_sha256(filepath)
            row = conn.execute("SELECT value FROM build_meta WHERE key = ?", (meta_key,)).fetchone()
            if row and row[0] == digest:
                continue

            with open(filepath, "r", encoding="utf-8-sig") as f:
                raw_text = f.read()
                if not raw_text.strip():
                    continue
                try:
                    data = json.loads(raw_text)
                except json.JSONDecodeError as e:
                    raise ValueError(f"Invalid JSON in {filename} at line {e.lineno}, col {e.colno}: {e.msg}") from e

            for p in data.get("tamil_paradigms", []):
                conn.execute(
                    "INSERT OR REPLACE INTO tamil_paradigms VALUES (?, ?, ?, ?, ?)",
                    (p["paradigm"], p["section"], p["tag"], normalize_nfc(p["suffix"]), p.get("drop_chars", 0)),
                )
            for tp in data.get("target_paradigms", []):
                conn.execute(
                    "INSERT OR REPLACE INTO target_paradigms VALUES (?, ?, ?, ?, ?)",
                    (tp["target_lang"], tp["paradigm"], tp["section"], tp["tag"], normalize_nfc(tp["template"])),
                )
            for lex in data.get("tamil_lexicon", []):
                conn.execute(
                    "INSERT OR REPLACE INTO tamil_lexicon VALUES (?, ?, ?)",
                    (normalize_nfc(lex["lemma"]), normalize_nfc(lex["stem"]), lex["paradigm"]),
                )
            for bi in data.get("bilingual_lexicon", []):
                conn.execute(
                    "INSERT OR REPLACE INTO bilingual_lexicon VALUES (?, ?, ?, ?)",
                    (normalize_nfc(bi["src_lemma"]), bi["target_lang"], normalize_nfc(bi["target_stem"]), bi["paradigm"]),
                )

            conn.execute("INSERT OR REPLACE INTO build_meta VALUES (?, ?)", (meta_key, digest))
            applied += 1
            logs.append(f"Applied {filename} ({digest[:8]})")

        if applied > 0:
            conn.execute("DELETE FROM tamil_surface_index")
            rows = conn.execute("""
                SELECT l.lemma, l.stem, p.tag, p.suffix, p.drop_chars
                FROM tamil_lexicon l JOIN tamil_paradigms p ON l.paradigm = p.paradigm
            """).fetchall()
            for lemma, stem, tag, suffix, drop_chars in rows:
                base = stem[:-drop_chars] if drop_chars > 0 else stem
                surface = normalize_nfc(base + suffix)
                conn.execute("INSERT OR IGNORE INTO tamil_surface_index VALUES (?, ?, ?)", (surface, lemma, tag))
            logs.append(f"Materialized surface index from {applied} new patch(es).")

        conn.commit()
    return logs


def get_available_paradigms() -> dict:
    """Fetches existing paradigm IDs so the Streamlit UI can populate dropdowns."""
    with sqlite3.connect(DB_PATH) as conn:
        ta = [r[0] for r in conn.execute("SELECT DISTINCT paradigm FROM tamil_paradigms").fetchall()]
        targets = {}
        for lang in TARGET_LANGS:
            targets[lang] = [
                r[0] for r in conn.execute(
                    "SELECT DISTINCT paradigm FROM target_paradigms WHERE target_lang = ?", (lang,)
                ).fetchall()
            ]
    return {"TA": ta, **targets}


def translate_text(passage: str) -> dict:
    start = time.perf_counter()
    outputs = {lang: [] for lang in TARGET_LANGS}
    pass_tokens = []
    seen_pass = set()

    with sqlite3.connect(DB_PATH) as conn:
        clauses = [c.strip() for c in re.split(r"(?<!\d)[,;।.!?]+(?!\d)", passage) if c.strip()]
        for clause in clauses:
            clause_words = {lang: [] for lang in TARGET_LANGS}
            en_tokens = []

            for raw_token in clause.split():
                clean = normalize_nfc(raw_token)
                candidates = [clean]
                if len(clean) > 2 and clean.endswith(("க்", "ச்", "த்", "ப்")):
                    candidates.append(clean[:-2])

                match = None
                for cand in candidates:
                    match = conn.execute(
                        "SELECT lemma, tag FROM tamil_surface_index WHERE surface_iso = ?", (cand,)
).fetchone()
if match:
  break
if not match:
if clean not in seen_pass:
  seen_pass.add(clean)
pass_tokens.append(clean)
for lang in TARGET_LANGS:
  clause_words[lang].append(f"[PASS:{clean}]")
en_tokens.append({"surface": f"[PASS:{clean}]", "tag": "", "lemma": "", "pass": True, "missing": False})
continue
lemma, tag = match
for lang in TARGET_LANGS:
row = conn.execute("""
SELECT b.target_stem, tp.template
FROM bilingual_lexicon b
JOIN target_paradigms tp
ON b.target_lang = tp.target_lang AND b.paradigm = tp.paradigm
WHERE b.src_lemma = ? AND b.target_lang = ? AND tp.tag = ?
""", (lemma, lang, tag)).fetchone()
if row:
  surface = row[1].format(stem=row[0])
verify_script_isolation(surface, lang)
clause_words[lang].append(surface)
if lang == "EN":
  en_tokens.append({"surface": surface, "tag": tag, "lemma": lemma, "pass": False, "missing": False})
else:
miss = f"[MISSING_TAG:{lemma}:{tag}]"
clause_words[lang].append(miss)
if lang == "EN":
  en_tokens.append({"surface": miss, "tag": tag, "lemma": lemma, "pass": False, "missing": True})
for lang in TARGET_LANGS:
if lang == "EN":
  outputs["EN"].append(render_english_clause(en_tokens))
else:
outputs[lang].append(" ".join(clause_words[lang]))
en_sentence = ", ".join(outputs["EN"])
if en_sentence:
en_sentence = en_sentence[0].upper() + en_sentence[1:] + "."
return {
"translations": {
"ML": ", ".join(outputs["ML"]),
"KN": ", ".join(outputs["KN"]),
"TE": ", ".join(outputs["TE"]),
"EN": en_sentence,
},
"pass_tokens": pass_tokens,
"latency_ms": round((time.perf_counter() - start) * 1000, 2),
}
