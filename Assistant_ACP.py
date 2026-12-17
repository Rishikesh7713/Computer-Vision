import threading
import streamlit as st
import torch
from transformers import AutoModelForCausalLM, AutoTokenizer, TextIteratorStreamer

MODEL="HuggingFaceTB/SmolLM2-360M-Instruct"
SUBJECTS=["General", "Math", "Science", "History", "English", "Computer Science"]
LEVELS={"Beginner": "Use very simple words and one everyday example.",
       "Intermediate": "Give a clear explanation with a short example.",
       "Advanced": "Give a detailed, technically accurate explanation."} 
MAX_HISTORY=6

@st.cache_resource(show_spinner="Loading local Model (first run downloads it once)...")
def load_model():
    device="cuda" if torch.cuda.is_available() else "cpu"
    dtype=torch.float16 if device=="cuda" else torch.float32
    tok=AutoTokenizer.from_pretrained(MODEL)
    return tok, AutoModelForCausalLM.from_pretrained(MODEL, torch_dtype=dtype).to(device), device

def build_messages(history: list, question: str, subject: str, level: str)->list:
    system=(f"You are a friendly {subject} teaching assistant. {LEVELS[level]} "
            "Answer in short numbered points and finish every point completely.")
    return [{"role": "system", "content": system}, *history[-MAX_HISTORY:],
            {"role": "user", "content": question}]

def stream_answer(messages: list, temperature: float, max_tokens: int):
    tok, model, device=load_model()
    inputs=tok.apply_chat_template(messages, add_generation_prompt=True, return_tensors="pt", return_dict=True).to(device)
    streamer=TextIteratorStreamer(tok, skip_prompt=True, skip_special_tokens=True)
    kwargs=dict(**inputs, streamer=streamer, max_new_tokens=max_tokens, do_sample=temperature > 0, pad_token_id=tok.eos_token_id)
    if temperature>0:
        kwargs["temperature"]=temperature
    threading.Thread(target=model.generate, kwargs=kwargs, daemon=True).start()
    yield from streamer

def looks_incomplete(text: str)->bool:
    t=text.strip()
    if len(t)<10 or t.count("**")%2:
        return True
    return not t.endswith((".", "!", "?", ")", "'", "*"))

def sidebar()->dict:
    sb=st.sidebar
    sb.header("Settings")
    cfg={"subject": sb.selectbox("Subject", SUBJECTS),
         "level": sb.radio("Explanation level", list(LEVELS)),
         "temperature": sb.slider("Creativity", 0.0, 1.0, 0.3, 0.1),
         "max_tokens": sb.slider("Max answer length (tokens)", 128, 1024, 512, 64)}
    if sb.button("Clear chat"):
        st.session_state.chat = []
        st.rerun()
    text = "\n\n".join(f"{m['role'].upper()}: {m['content']}" for m in st.session_state.chat)
    sb.download_button("Download chat", text or "No messages yet.", "chat.txt")
    return cfg


def main():
    st.set_page_config(page_title="AI Teaching Assistant", page_icon="🎓")
    st.title("🎓 AI Teaching Assistant")
    st.caption("Ask me anything. Answers come from a model running on your own computer.")
    st.session_state.setdefault("chat", []); cfg = sidebar()

    if not st.session_state.chat:
        st.info("Type a question below to get started.")
    for m in st.session_state.chat:
        st.chat_message(m["role"]).markdown(m["content"])

    question = st.chat_input("Enter your question here...")
    if not question:
        return
    st.chat_message("user").markdown(question)
    messages = build_messages(st.session_state.chat, question, cfg["subject"], cfg["level"])

    with st.chat_message("assistant"):
        try:
            answer = st.write_stream(stream_answer(messages, cfg.get("temperature", 0.3), cfg["max_tokens"]))
        except Exception as e:
            return st.error(f"Could not generate an answer: {type(e).__name__}: {e}")
        if looks_incomplete(answer):
            st.warning("This answer may be cut off. Raise 'Max answer length' in the sidebar and ask again.")
    st.session_state.chat += [{"role": "user", "content": question},
                              {"role": "assistant", "content": answer}]


if __name__ == "__main__":
    main()