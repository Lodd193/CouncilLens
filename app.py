import sys
import streamlit as st
import anthropic
import httpx
from pathlib import Path
from config import ANTHROPIC_API_KEY, LLM_MODEL
from modules.retriever import query, list_meetings, get_meeting_chunks

@st.cache_data(ttl=300)
def cached_meetings():
    return list_meetings()

MAX_EXTRACT_CHUNKS = 15  # cap extraction context to ~12k tokens

client = anthropic.Anthropic(
    api_key=ANTHROPIC_API_KEY,
    timeout=httpx.Timeout(60.0),
)

QA_PROMPT = Path("prompts/qa_prompt.txt").read_text()
EXTRACT_PROMPT = Path("prompts/extract_prompt.txt").read_text()


def answer_question(question):
    chunks = query(question)
    if not chunks:
        return "No relevant information found in the indexed minutes."
    context = "\n\n---\n\n".join(
        f"[{c['meeting']}]\n{c['text']}" for c in chunks
    )
    prompt = QA_PROMPT.format(context=context, question=question)
    message = client.messages.create(
        model=LLM_MODEL,
        max_tokens=1024,
        temperature=0,
        messages=[{"role": "user", "content": prompt}],
    )
    if not message.content:
        return "No response received from the model."
    return message.content[0].text


def extract_meeting(meeting_name):
    chunks = get_meeting_chunks(meeting_name)
    if not chunks:
        return "No content found for this meeting."
    text = "\n\n".join(chunks[:MAX_EXTRACT_CHUNKS])
    prompt = EXTRACT_PROMPT.format(text=text)
    message = client.messages.create(
        model=LLM_MODEL,
        max_tokens=1024,
        temperature=0,
        messages=[{"role": "user", "content": prompt}],
    )
    if not message.content:
        return "No response received from the model."
    return message.content[0].text


# ── Page config ──────────────────────────────────────────────────────────────
st.set_page_config(page_title="CouncilLens", page_icon="🏛", layout="centered")

st.title("🏛 CouncilLens")
st.caption("AI assistant for Sandwell Council meeting minutes")

st.divider()

mode = st.radio("Select mode", ["Q&A", "Meeting Extraction"], horizontal=True)

st.divider()

# ── Q&A mode ─────────────────────────────────────────────────────────────────
if mode == "Q&A":
    st.subheader("Ask a question across all minutes")
    question = st.text_input(
        "Question",
        placeholder="What decisions has the council made about housing?",
    )
    if st.button("Ask", type="primary") and question.strip():
        with st.spinner("Searching minutes..."):
            try:
                answer = answer_question(question.strip())
                st.markdown(answer)
            except Exception as e:
                print(f"ERROR: {e}", file=sys.stderr)
                st.error("Something went wrong. Please try again.")

# ── Extraction mode ───────────────────────────────────────────────────────────
else:
    st.subheader("Extract decisions from a meeting")
    meetings = cached_meetings()
    if not meetings:
        st.warning(
            "No meetings indexed yet. Run `python modules/retriever.py` first."
        )
    else:
        selected = st.selectbox(
            "Select meeting",
            meetings,
            format_func=lambda x: x.replace("_", " ").title(),
        )
        if st.button("Extract", type="primary"):
            with st.spinner("Extracting decisions, actions and topics..."):
                try:
                    result = extract_meeting(selected)
                    st.markdown(result)
                except Exception as e:
                    print(f"ERROR: {e}", file=sys.stderr)
                st.error("Something went wrong. Please try again.")
