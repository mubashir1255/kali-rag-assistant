import json
import os
import re
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
from typing import List
from fastapi import FastAPI, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, FileResponse
from pydantic import BaseModel
from knowledge_base import query_knowledge, ingest_raw_text, extract_text, SUPPORTED_EXTENSIONS
from web_search import search_web
import llm_backend

app = FastAPI(title="Local Intelligent Chatbot")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/")
def serve_index():
    return FileResponse("index.html")

# Load the best available model at startup
llm_backend.load()
print(f"Active backend: {llm_backend.get_backend()}")


@app.get("/model")
def model_info():
    return {"backend": llm_backend.get_backend(), "model": llm_backend.get_model_name()}

class Message(BaseModel):
    role: str
    content: str

class ChatHistoryRequest(BaseModel):
    messages: List[Message]
    use_rag: bool = True
    use_web_search: bool = True
    max_tokens: int = 250
    temperature: float = 0.6

CHAT_LOG = "chat_log.jsonl"

def log_interaction(query: str, answer: str, source: str):
    """Review log only. These are unverified model outputs: do NOT fine-tune on them,
    or the model learns its own mistakes."""
    try:
        entry = {"query": query, "answer": answer, "source": source}
        with open(CHAT_LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception as e:
        print(f"[Logging] Error saving interaction: {e}")

def is_conversational_chitchat(query: str) -> bool:
    q = query.lower().strip()
    q_clean = re.sub(r"[^\w\s]", "", q).strip()
    
    chitchat_exact = {
        "hi", "hello", "hey", "hlo", "yo", "sup", "salam", "assalam o alaikum", "aoa",
        "how are you", "how r u", "how are you doing", "how are u",
        "kese ho", "kaise ho", "kya haal hai", "kya chal raha hai", "kya ho raha hai",
        "whats up", "what's up", "good morning", "good evening", "good afternoon", "good night",
        "who are you", "what can you do", "introduce yourself", "tum kaun ho", "aap kaun ho",
        "thanks", "thank you", "thx", "shukriya", "bye", "goodbye", "allah hafiz",
        "ok", "okay", "cool", "great", "nice", "fine", "good",
        "bro", "bhai", "haha", "yes", "no", "haan", "nahi"
    }
    
    if q_clean in chitchat_exact:
        return True
        
    words = q_clean.split()
    if len(words) <= 3 and any(g in q_clean for g in ["hi", "hello", "hey", "kese", "kaise", "haal", "who are you", "how are you"]):
        return True
        
    casual_starts = ("i am asking", "i asked", "bro i", "bhai main", "listen", "suno", "tell me something", "just talk")
    if any(q_clean.startswith(s) for s in casual_starts) and len(words) < 10:
        return True

    return False

_ABOUT_ASSISTANT = {"you", "your", "u", "ur", "ap", "aap", "apka", "apko", "tum", "tumhe", "tumhara", "tumko"}
_RECENCY_WORDS = {"latest", "news", "today", "current", "currently", "now", "recent", "recently",
                  "price", "score", "weather", "aaj", "abhi", "kal"}
_QUESTION_STARTS = ("who", "what", "when", "where", "which", "how many", "how much",
                    "kaun", "kon", "kab", "kahan", "kitna", "kitne", "kitni")

def needs_web_search(query: str) -> bool:
    """Only hit the web for factual / time-sensitive questions, not for talk about the assistant."""
    q = re.sub(r"[^\w\s]", " ", query.lower())
    words = set(q.split())
    if words & _ABOUT_ASSISTANT:
        return False
    if words & _RECENCY_WORDS or re.search(r"\b20[2-9]\d\b", q):
        return True
    return q.strip().startswith(_QUESTION_STARTS)

SYSTEM_PROMPT = (
    "You are a cybersecurity assistant for a student learning ethical hacking, penetration testing "
    "and defensive security, mostly on Kali Linux.\n"
    "How to answer:\n"
    "- Explain step by step: what a tool or technique does, the exact command, and what each flag means.\n"
    "- Prefer concrete commands and examples over vague descriptions. Put commands in code blocks.\n"
    "- Mention how to detect or defend against an attack when you explain it.\n"
    "- Assume testing is on systems the user owns or is authorised to test (labs, CTFs, HackTheBox, TryHackMe). "
    "If a request clearly targets someone else's system without permission, say it needs authorisation.\n"
    "- When reference information with [Source: ...] labels is given, base the answer on it and name the source. "
    "If you are not sure about a command or fact, say so instead of inventing flags or tools.\n"
    "Language: reply in the user's language. Roman Urdu gets natural Roman Urdu, Urdu script gets Urdu, "
    "English gets English. Keep tool names and commands in English. Never repeat the user's message back."
)

def stream_tokens(history: List[dict], use_rag: bool, use_web_search: bool, max_tokens: int, temperature: float):
    user_msgs = [m["content"] for m in history if m["role"] == "user"]
    last_user_query = user_msgs[-1] if user_msgs else ""

    retrieved_context = ""
    source_info = ""

    # Check if this is natural chit-chat / conversational pleasantry
    is_chitchat = is_conversational_chitchat(last_user_query)

    if not is_chitchat:
        # 1. Check local RAG vector DB first (offline memory)
        if use_rag and last_user_query:
            retrieved_context = query_knowledge(last_user_query)
            if retrieved_context:
                source_info = "local_memory"
                print(f"\n[Relevant RAG Hit from local memory]:\n{retrieved_context[:120]}...\n")
            else:
                print("\n[RAG]: No matching local document found.")

        # 2. If no local match and web search is enabled, search live web!
        if not retrieved_context and use_web_search and last_user_query and needs_web_search(last_user_query):
            print(f"\n[Live Web Search]: Querying web for '{last_user_query}'...")
            search_results = search_web(last_user_query, max_results=3)
            if search_results:
                retrieved_context = search_results
                source_info = "web_search"

    # Send meta notification to UI
    if source_info == "web_search":
        yield f"data: {json.dumps({'meta': '🌐 Grounded with live web search'})}\n\n"
    elif source_info == "local_memory":
        yield f"data: {json.dumps({'meta': '🧠 Recalled from uploaded document'})}\n\n"

    # Multilingual conversational system instruction
    system_text = SYSTEM_PROMPT
    formatted_messages = [{"role": "system", "content": system_text}]

    # Prior conversation history
    for msg in history[:-1]:
        formatted_messages.append(msg)

    # Inject context
    if retrieved_context:
        prompt_with_context = (
            f"Reference information:\n{retrieved_context}\n\n"
            f"Question: {last_user_query}\n"
            "Answer using only the reference information above, concisely and in the same language as the question. "
            "Only state a fact if the reference says it about exactly the thing asked. "
            "A detail about one user, host or account (for example a password) is not a detail about another one. "
            "If the reference does not contain the answer, say that you don't know instead of guessing."
        )
        formatted_messages.append({"role": "user", "content": prompt_with_context})
        gen_temp = 0.2
    else:
        formatted_messages.append({"role": "user", "content": last_user_query})
        gen_temp = 0.7

    accumulated = []
    for token in llm_backend.stream_generate(formatted_messages, max_tokens, gen_temp):
        accumulated.append(token)
        yield f"data: {json.dumps({'text': token})}\n\n"

    # Log to fine-tuning dataset
    complete_ans = "".join(accumulated).strip()
    if last_user_query and complete_ans:
        log_interaction(last_user_query, complete_ans, source=source_info or "conversational_chat")

@app.post("/chat")
def chat_endpoint(req: ChatHistoryRequest):
    history_dicts = [{"role": m.role, "content": m.content} for m in req.messages]
    return StreamingResponse(
        stream_tokens(history_dicts, req.use_rag, req.use_web_search, req.max_tokens, req.temperature),
        media_type="text/event-stream"
    )

@app.post("/upload")
async def upload_document(file: UploadFile = File(...)):
    filename = file.filename
    content = await file.read()

    try:
        try:
            extracted_text = extract_text(filename, content)
        except ValueError:
            return {"status": "error", "message": f"Supported file types: {', '.join(SUPPORTED_EXTENSIONS)}."}

        chunk_count = ingest_raw_text(extracted_text, filename)

        if chunk_count == 0:
            return {"status": "warning", "message": f"'{filename}' was empty or had no readable text."}

        return {
            "status": "success",
            "message": f"Successfully ingested '{filename}' ({chunk_count} chunks)."
        }
    except Exception as e:
        return {"status": "error", "message": f"Ingestion failed: {str(e)}"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)