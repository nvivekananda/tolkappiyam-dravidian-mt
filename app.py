import base64
import json
import re
import unicodedata
from datetime import datetime
import requests
import streamlit as st
from engine import get_available_paradigms, initialize_database, translate_text

st.set_page_config(page_title="Tolkāppiyam Dravidian MT", layout="wide")

# --- Built-in Multi-Script to ISO 15919 Roman Transliterator (Zero External Dependencies) ---
_INDIC_BLOCKS = {
    "TA": (0x0B80, 0x0BFF, {
        0x05: "a", 0x06: "ā", 0x07: "i", 0x08: "ī", 0x09: "u", 0x0A: "ū",
        0x0E: "e", 0x0F: "ē", 0x10: "ai", 0x12: "o", 0x13: "ō", 0x14: "au",
        0x15: "k", 0x19: "ṅ", 0x1A: "c", 0x1C: "j", 0x1E: "ñ", 0x1F: "ṭ", 0x23: "ṇ",
        0x24: "t", 0x28: "n", 0x29: "ṉ", 0x2A: "p", 0x2E: "m", 0x2F: "y", 0x30: "r",
        0x31: "ṟ", 0x32: "l", 0x33: "ḷ", 0x34: "ḻ", 0x35: "v", 0x37: "ṣ", 0x38: "s", 0x39: "h",
        0x3E: "ā", 0x3F: "i", 0x40: "ī", 0x41: "u", 0x42: "ū",
        0x46: "e", 0x47: "ē", 0x48: "ai", 0x4A: "o", 0x4B: "ō", 0x4C: "au", 0x03: "ḵ"
    }),
    "ML": (0x0D00, 0x0D7F, {
        0x05: "a", 0x06: "ā", 0x07: "i", 0x08: "ī", 0x09: "u", 0x0A: "ū", 0x0B: "r̥",
        0x0E: "e", 0x0F: "ē", 0x10: "ai", 0x12: "o", 0x13: "ō", 0x14: "au",
        0x15: "k", 0x16: "kh", 0x17: "g", 0x18: "gh", 0x19: "ṅ",
        0x1A: "c", 0x1B: "ch", 0x1C: "j", 0x1D: "jh", 0x1E: "ñ",
        0x1F: "ṭ", 0x20: "ṭh", 0x21: "ḍ", 0x22: "ḍh", 0x23: "ṇ",
        0x24: "t", 0x25: "th", 0x26: "d", 0x27: "dh", 0x28: "n",
        0x2A: "p", 0x2B: "ph", 0x2C: "b", 0x2D: "bh", 0x2E: "m",
        0x2F: "y", 0x30: "r", 0x31: "ṟ", 0x32: "l", 0x33: "ḷ", 0x34: "ḻ",
        0x35: "v", 0x36: "ś", 0x37: "ṣ", 0x38: "s", 0x39: "h",
        0x3E: "ā", 0x3F: "i", 0x40: "ī", 0x41: "u", 0x42: "ū", 0x43: "r̥",
        0x46: "e", 0x47: "ē", 0x4A: "o", 0x4B: "ō", 0x4C: "au", 0x02: "ṁ", 0x03: "ḥ"
    }),
    "KN": (0x0C80, 0x0CFF, {
        0x05: "a", 0x06: "ā", 0x07: "i", 0x08: "ī", 0x09: "u", 0x0A: "ū", 0x0B: "r̥",
        0x0E: "e", 0x0F: "ē", 0x10: "ai", 0x12: "o", 0x13: "ō", 0x14: "au",
        0x15: "k", 0x16: "kh", 0x17: "g", 0x18: "gh", 0x19: "ṅ",
        0x1A: "c", 0x1B: "ch", 0x1C: "j", 0x1D: "jh", 0x1E: "ñ",
        0x1F: "ṭ", 0x20: "ṭh", 0x21: "ḍ", 0x22: "ḍh", 0x23: "ṇ",
        0x24: "t", 0x25: "th", 0x26: "d", 0x27: "dh", 0x28: "n",
        0x2A: "p", 0x2B: "ph", 0x2C: "b", 0x2D: "bh", 0x2E: "m",
        0x2F: "y", 0x30: "r", 0x31: "ṟ", 0x32: "l", 0x33: "ḷ",
        0x35: "v", 0x36: "ś", 0x37: "ṣ", 0x38: "s", 0x39: "h",
        0x3E: "ā", 0x3F: "i", 0x40: "ī", 0x41: "u", 0x42: "ū", 0x43: "r̥",
        0x46: "e", 0x47: "ē", 0x48: "ai", 0x4A: "o", 0x4B: "ō", 0x4C: "au", 0x02: "ṁ", 0x03: "ḥ"
    }),
    "TE": (0x0C00, 0x0C7F, {
        0x05: "a", 0x06: "ā", 0x07: "i", 0x08: "ī", 0x09: "u", 0x0A: "ū", 0x0B: "r̥",
        0x0E: "e", 0x0F: "ē", 0x10: "ai", 0x12: "o", 0x13: "ō", 0x14: "au",
        0x15: "k", 0x16: "kh", 0x17: "g", 0x18: "gh", 0x19: "ṅ",
        0x1A: "c", 0x1B: "ch", 0x1C: "j", 0x1D: "jh", 0x1E: "ñ",
        0x1F: "ṭ", 0x20: "ṭh", 0x21: "ḍ", 0x22: "ḍh", 0x23: "ṇ",
        0x24: "t", 0x25: "th", 0x26: "d", 0x27: "dh", 0x28: "n",
        0x2A: "p", 0x2B: "ph", 0x2C: "b", 0x2D: "bh", 0x2E: "m",
        0x2F: "y", 0x30: "r", 0x31: "ṟ", 0x32: "l", 0x33: "ḷ",
        0x35: "v", 0x36: "ś", 0x37: "ṣ", 0x38: "s", 0x39: "h",
        0x3E: "ā", 0x3F: "i", 0x40: "ī", 0x41: "u", 0x42: "ū", 0x43: "r̥",
        0x46: "e", 0x47: "ē", 0x48: "ai", 0x4A: "o", 0x4B: "ō", 0x4C: "au", 0x02: "ṁ", 0x03: "ḥ"
    }),
}


def to_iso_roman(text: str, lang_code: str) -> str:
    """Safely converts Tamil, Malayalam, Kannada, or Telugu text to ISO 15919 Roman."""
    if not text or lang_code not in _INDIC_BLOCKS:
        return ""
    try:
        text = unicodedata.normalize("NFC", text)
        base_start, base_end, cmap = _INDIC_BLOCKS[lang_code]
        out = []
        i, n = 0, len(text)
        while i < n:
            cp = ord(text[i])
            if base_start <= cp <= base_end:
                offset = cp - base_start
                if 0x15 <= offset <= 0x39 and offset in cmap:
                    cons = cmap[offset]
                    if i + 1 < n and base_start <= ord(text[i + 1]) <= base_end:
                        nxt_off = ord(text[i + 1]) - base_start
                        if nxt_off == 0x4D:
                            out.append(cons)
                            i += 2
                            continue
                        elif 0x3E <= nxt_off <= 0x4C and nxt_off in cmap:
                            out.append(cons + cmap[nxt_off])
                            i += 2
                            continue
                    out.append(cons + "a")
                    i += 1
                elif offset in cmap:
                    out.append(cmap[offset])
                    i += 1
                else:
                    i += 1
            else:
                out.append(text[i])
                i += 1
        return "".join(out)
    except Exception:
        return ""


def strip_sandhi_suffix(token: str) -> str:
    """Strips trailing Tamil vallinam sandhi doublings (க், ச், த், ப்) for cleaner lemma matching."""
    cleaned = re.sub(r"[^\u0B80-\u0BFF]", "", token)
    return re.sub(r"(க்|ச்|த்|ப்)$", "", cleaned)


@st.cache_resource
def boot_engine():
    try:
        return initialize_database(), None
    except Exception as exc:
        return [], f"Engine initialization recovered with warning: {exc}"


boot_logs, boot_error = boot_engine()
st.title("Tolkāppiyam-Inspired Dravidian MT Engine (v4.1.0)")
st.caption("Deterministic Slot-Matrix Translation across Tamil, Malayalam, Kannada, Telugu & English")

with st.sidebar:
    st.header("System Status")
    if boot_error:
        st.warning(boot_error)
    else:
        st.success("SQLite Surface Index Ready")
    if boot_logs:
        for log in boot_logs:
            st.text(f"• {log}")
    if st.button("Reload Patches & Rebuild Index"):
        st.cache_resource.clear()
        st.rerun()

default_passage = "பையன் மரத்தை நோக்கிக் கற்களை எறிந்ததால், பழங்கள் விழுந்தன."
passage = st.text_area("Enter Tamil Passage:", value=default_passage, height=110)

if st.button("Translate Passage", type="primary"):
    if passage.strip():
        try:
            res = translate_text(passage)
            st.session_state["last_result"] = res
            st.session_state["last_input"] = passage.strip()
        except Exception as exc:
            st.error(f"Translation engine recovered safely from an unexpected input error: {exc}")

if "last_result" in st.session_state:
    res = st.session_state["last_result"]
    src_text = st.session_state.get("last_input", passage.strip())
    src_roman = to_iso_roman(src_text, "TA")

    st.subheader(f"Comparative Outputs ({res.get('latency_ms', 0)} ms)")

    # Repeat Tamil Source Input with ISO 15919 Roman Transliteration in brackets
    st.markdown("**Tamil Source Input (தமிழ்)**")
    st.success(f"{src_text}\n\n`[{src_roman}]`")

    labels = {
        "ML": "Malayalam (മലയാളം)",
        "KN": "Kannada (ಕನ್ನಡ)",
        "TE": "Telugu (తెలుగు)",
        "EN": "English (Gloss Transfer)",
    }

    translations = res.get("translations", {})
    cols = st.columns(2)
    for idx, (lang, title) in enumerate(labels.items()):
        with cols[idx % 2]:
            st.markdown(f"**{title}**")
            out_text = translations.get(lang, "")
            roman_str = to_iso_roman(out_text, lang)
            if roman_str and lang != "EN":
                st.info(f"{out_text}\n\n`[{roman_str}]`")
            else:
                st.info(out_text)

    # Interactive OOV (PASS) Patch Builder with Zero-Crash Defaults
    pass_tokens = res.get("pass_tokens", [])
    if pass_tokens:
        st.divider()
        oov_display = [f"{t} ({to_iso_roman(t, 'TA')})" for t in pass_tokens]
        st.warning(f"Out-of-Vocabulary (PASS) tokens detected: {', '.join(oov_display)}")
        st.markdown("Review auto-normalized stems below or generate a patch file with minimal intervention:")

        try:
            paradigms = get_available_paradigms()
        except Exception:
            paradigms = {}

        default_paras = {
            "TA": paradigms.get("TA") or ["N_DEFAULT", "V_DEFAULT"],
            "ML": paradigms.get("ML") or ["N_DEFAULT", "V_DEFAULT"],
            "KN": paradigms.get("KN") or ["N_DEFAULT", "V_DEFAULT"],
            "TE": paradigms.get("TE") or ["N_DEFAULT", "V_DEFAULT"],
            "EN": paradigms.get("EN") or ["N_DEFAULT", "V_DEFAULT"],
        }

        patch_data = {"tamil_lexicon": [], "bilingual_lexicon": []}

        for tok in pass_tokens:
            norm_tok = strip_sandhi_suffix(tok) or tok
            tok_roman = to_iso_roman(tok, "TA")
            with st.expander(f"Configure Word: {tok} [{tok_roman}]", expanded=False):
                c1, c2, c3 = st.columns(3)
                lemma = c1.text_input("Tamil Root (Lemma)", value=norm_tok, key=f"lem_{tok}")
                stem = c2.text_input("Tamil Stem", value=norm_tok, key=f"stem_{tok}")
                ta_para = c3.selectbox("Tamil Paradigm", default_paras["TA"], key=f"tap_{tok}")

                patch_data["tamil_lexicon"].append({"lemma": lemma, "stem": stem, "paradigm": ta_para})

                for lang in ["ML", "KN", "TE", "EN"]:
                    lc1, lc2 = st.columns(2)
                    t_stem = lc1.text_input(f"{lang} Stem", key=f"s_{lang}_{tok}")
                    t_para = lc2.selectbox(f"{lang} Paradigm", default_paras[lang], key=f"p_{lang}_{tok}")
                    if t_stem.strip():
                        patch_data["bilingual_lexicon"].append({
                            "src_lemma": lemma,
                            "target_lang": lang,
                            "target_stem": t_stem.strip(),
                            "paradigm": t_para,
                        })

        patch_json_str = json.dumps(patch_data, ensure_ascii=False, indent=2)
        patch_filename = f"patch_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.json"

        col_dl, col_gh = st.columns(2)
        col_dl.download_button(
            label="Download JSON Patch",
            data=patch_json_str,
            file_name=patch_filename,
            mime="application/json",
        )

        # Optional 1-Click GitHub Commit if Secrets are configured
        if "GITHUB_TOKEN" in st.secrets and "GITHUB_REPO" in st.secrets:
            if col_gh.button("Commit Patch Directly to GitHub"):
                try:
                    repo_slug = st.secrets["GITHUB_REPO"].strip("/")
                    url = f"https://github.com{repo_slug}/contents/patches/{patch_filename}"
                    headers = {
                        "Authorization": f"token {st.secrets['GITHUB_TOKEN']}",
                        "Accept": "application/vnd.github.v3+json",
                    }
                    payload = {
                        "message": f"Add OOV vocabulary patch {patch_filename}",
                        "content": base64.b64encode(patch_json_str.encode("utf-8")).decode("utf-8"),
                    }
                    r = requests.put(url, headers=headers, json=payload, timeout=15)
                    if r.status_code in (200, 201):
                        st.success(f"Committed patches/{patch_filename} to GitHub! Click 'Reload Patches' in the sidebar.")
                    else:
                        st.error(f"GitHub API Error ({r.status_code}): {r.text}")
                except Exception as exc:
                    st.error(f"Network or GitHub commit error handled safely: {exc}")
