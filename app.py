"""The chat screen: streamlit run app.py"""

import uuid

import pandas as pd
import streamlit as st

from agent import settings
from agent.graph import answer_approval, ask, build_graph, waiting_for_approval
from agent.lake import Lake
from agent.load_lake import load_lake

NAMES = {
    "insights_analyst": "Insights analyst",
    "datalake_dev": "Data lake developer",
    "web_researcher": "Web researcher",
    "none": "Router",
}
EXAMPLES = [
    "Which shipping method is late most?",
    "Is the late rate better or worse?",
    "Which region is late most?",
    "Create a bucket called reports",
    "Save that to reports as late.csv",
    "Delete late.csv from reports",
]

st.set_page_config(page_title="Delivery Data Lake Agent", layout="wide")


@st.cache_resource(show_spinner="Loading the data lake...")
def start():
    lake = Lake()
    load_lake(lake)
    return lake, build_graph(settings.get_model(), lake)


lake, graph = start()
state = st.session_state
state.setdefault("chat_id", str(uuid.uuid4()))
state.setdefault("turns", [])


def run(action, question=None):
    """Run the graph and keep the reply. Show AI provider errors in plain words."""
    try:
        with st.spinner("Working..."):
            out = action()
    except Exception as problem:
        st.error(f"The AI model returned an error: {str(problem)[:300]}")
        st.stop()
    if question:
        state.turns.append({"question": question, "out": out})
    else:
        state.turns[-1]["out"] = out
    st.rerun()


def size_in_words(size):
    if size >= 1024 ** 2:
        return f"{size / 1024 ** 2:.1f} MB"
    return f"{size / 1024:.0f} KB" if size >= 1024 else f"{size} B"


def show_reply(out, key):
    waiting = waiting_for_approval(out)
    st.caption(NAMES[out["agent"]])
    if waiting:
        st.warning("Waiting for your approval to " + " and ".join(waiting) + ". This can't be undone.")
        yes, no, _ = st.columns([1, 1, 4])
        if yes.button("Approve", key=f"yes{key}", width="stretch"):
            run(lambda: answer_approval(graph, out, True, state.chat_id))
        if no.button("Don't delete", key=f"no{key}", type="primary", width="stretch"):
            run(lambda: answer_approval(graph, out, False, state.chat_id))
        return
    st.markdown(out["messages"][-1].text)
    if out.get("result"):
        table = pd.DataFrame(out["result"]["rows"], columns=out["result"]["columns"])
        st.dataframe(table, hide_index=True, width="content")
    with st.expander("How it got there"):
        for number, step in enumerate(out["steps"], 1):
            st.text(f"{number}. {step}")
        if out.get("sql"):
            st.code(out["sql"], language="sql")


# ---------- side panel ----------

with st.sidebar:
    st.subheader("Data lake")
    for bucket in lake.list_buckets():
        files = lake.list_files(bucket)
        st.text(bucket + ("  (read only)" if bucket == settings.CLEAN_BUCKET else ""))
        lines = [f"`{name}` {size_in_words(size)}" for name, size in files]
        st.caption("  \n".join(lines) or "empty")
    st.subheader("AI model")
    if settings.MODEL:
        st.text(settings.MODEL)
    else:
        st.text("Demo mode")
        st.caption("Fixed rules, no AI. It knows the example questions only. Add a model in .env to ask anything.")

# ---------- chat ----------

st.title("Delivery Data Lake Agent")
st.write("Ask about 65,752 delivery orders, look after files in the lake, or search the web.")

for number, turn in enumerate(state.turns):
    with st.chat_message("user", avatar=":material/person:"):
        st.text(turn["question"])
    with st.chat_message("assistant", avatar=":material/smart_toy:"):
        show_reply(turn["out"], number)

paused = bool(state.turns and waiting_for_approval(state.turns[-1]["out"]))
picked = None
if not paused:
    st.caption("Examples")
    columns = st.columns(3)
    for number, example in enumerate(EXAMPLES):
        if columns[number % 3].button(example, width="stretch"):
            picked = example

typed = st.chat_input("Approve or refuse the deletion first" if paused else "Type a message", disabled=paused)
if text := typed or picked:
    run(lambda: ask(graph, text, state.chat_id), question=text)
