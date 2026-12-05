import base64
import json
import os
from datetime import datetime
import requests
import streamlit as st
from engine import get_available_paradigms, initialize_database, translate_text

st.set_page_config(page_title="Tolkāppiyam Dravidian MT", layout="wide")


@st.cache_resource
def boot_engine():
    return initialize_database()


boot_logs = boot_engine()

st.title("Tolkāppiyam-Inspired Dravidian MT Engine (v4.1.0)")
st.caption("Deterministic Slot-Matrix Translation across Tamil, Malayalam, Kannada, Telugu & English")

with st.sidebar:
    st.header("System Status")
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
        res = translate_text(passage)
        st.session_state["last_result"] = res

if "last_result" in st.session_state:
    res = st.session_state["last_result"]
    st.subheader(f"Translated Outputs ({res['latency_ms']} ms)")

    labels = {
        "ML": "Malayalam (മലയാളം)",
        "KN": "Kannada (ಕನ್ನಡ)",
        "TE": "Telugu (తెలుగు)",
        "EN": "English (Gloss Transfer)",
    }

    cols = st.columns(2)
    for idx, (lang, title) in enumerate(labels.items()):
        with cols[idx % 2]:
            st.markdown(f"**{title}**")
            st.info(res["translations"][lang])

    # Interactive OOV (PASS) Patch Builder
    if res["pass_tokens"]:
        st.divider()
        st.warning(f"Out-of-Vocabulary (PASS) tokens detected: {', '.join(res['pass_tokens'])}")
        st.markdown("Fill in the root stems and select existing paradigms below to generate a permanent patch:")

        paradigms = get_available_paradigms()
        patch_data = {"tamil_lexicon": [], "bilingual_lexicon": []}

        for tok in res["pass_tokens"]:
            with st.expander(f"Configure Word: {tok}", expanded=True):
                c1, c2, c3 = st.columns(3)
                lemma = c1.text_input("Tamil Root (Lemma)", value=tok, key=f"lem_{tok}")
                stem = c2.text_input("Tamil Stem", value=tok, key=f"stem_{tok}")
                ta_para = c3.selectbox("Tamil Paradigm", paradigms["TA"], key=f"tap_{tok}")

                patch_data["tamil_lexicon"].append({"lemma": lemma, "stem": stem, "paradigm": ta_para})

                for lang in ["ML", "KN", "TE", "EN"]:
                    lc1, lc2 = st.columns(2)
                    t_stem = lc1.text_input(f"{lang} Stem", key=f"s_{lang}_{tok}")
                    t_para = lc2.selectbox(f"{lang} Paradigm", paradigms[lang], key=f"p_{lang}_{tok}")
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
                url = f"https://github.com{st.secrets['GITHUB_REPO']}/contents/patches/{patch_filename}"
                headers = {"Authorization": f"token {st.secrets['GITHUB_TOKEN']}"}
                payload = {
                    "message": f"Add OOV vocabulary patch {patch_filename}",
                    "content": base64.b64encode(patch_json_str.encode("utf-8")).decode("utf-8"),
                }
                r = requests.put(url, headers=headers, json=payload)
                if r.status_code in (200, 201):
                    st.success(f"Committed patches/{patch_filename} to GitHub! Click 'Reload Patches' in the sidebar.")
                else:
                    st.error(f"GitHub API Error: {r.text}")
