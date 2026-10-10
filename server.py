import json
import threading
from typing import List
import torch
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from transformers import AutoModelForCausalLM, AutoTokenizer, TextIteratorStreamer
from knowledge_base import query_knowledge

app = FastAPI(title="Local SmolLM Smart RAG")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

device = "cuda" if torch.cuda.is_available() else "cpu"
print(f"Loading SmolLM-135M on: {device}...")

MODEL_PATH = "./smollm_local"
tokenizer = AutoTokenizer.from_pretrained(MODEL_PATH)
model = AutoModelForCausalLM.from_pretrained(MODEL_PATH).to(device)
model.eval()

print("Model ready!")

class Message(BaseModel):
    role: str
    content: str

class ChatHistoryRequest(BaseModel):
    messages: List[Message]
    use_rag: bool = True
    max_tokens: int = 250
    temperature: float = 0.6

def stream_tokens(history: List[dict], use_rag: bool, max_tokens: int, temperature: float):
    user_msgs = [m["content"] for m in history if m["role"] == "user"]
    last_user_query = user_msgs[-1] if user_msgs else ""

    # Check vector DB with distance filtering
    retrieved_context = ""
    if use_rag and last_user_query:
        retrieved_context = query_knowledge(last_user_query)
        if retrieved_context:
            print(f"\n[Relevant RAG Hit]:\n{retrieved_context}\n")
        else:
            print("\n[RAG]: No relevant document found. Answering with base LLM knowledge.\n")

    # System instruction
    system_text = "You are a concise, helpful, and friendly local AI assistant."
    formatted_messages = [{"role": "system", "content": system_text}]

    # Prior conversation history
    for msg in history[:-1]:
        formatted_messages.append(msg)

    # Inject context only if a valid threshold match occurred
    if retrieved_context:
        prompt_with_context = (
            f"Reference information:\n{retrieved_context}\n\n"
            f"Question: {last_user_query}\n"
            "Answer concisely based on the reference information above:"
        )
        formatted_messages.append({"role": "user", "content": prompt_with_context})
        gen_temp = 0.1  # Strict for facts
    else:
        formatted_messages.append({"role": "user", "content": last_user_query})
        gen_temp = temperature  # Conversational for general chat

    prompt = tokenizer.apply_chat_template(
        formatted_messages, 
        tokenize=False, 
        add_generation_prompt=True
    )

    inputs = tokenizer(prompt, return_tensors="pt").to(device)
    streamer = TextIteratorStreamer(tokenizer, skip_prompt=True, skip_special_tokens=True)

    generation_kwargs = dict(
        **inputs,
        streamer=streamer,
        max_new_tokens=max_tokens,
        temperature=gen_temp,
        top_p=0.9,
        do_sample=gen_temp > 0.0,
        repetition_penalty=1.1
    )

    thread = threading.Thread(target=model.generate, kwargs=generation_kwargs)
    thread.start()

    for new_text in streamer:
        yield f"data: {json.dumps({'text': new_text})}\n\n"

    thread.join()

@app.post("/chat")
def chat_endpoint(req: ChatHistoryRequest):
    history_dicts = [{"role": m.role, "content": m.content} for m in req.messages]
    return StreamingResponse(
        stream_tokens(history_dicts, req.use_rag, req.max_tokens, req.temperature),
        media_type="text/event-stream"
    )

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)
    import io
from pypdf import PdfReader
from fastapi import UploadFile, File

@app.post("/upload")
async def upload_document(file: UploadFile = File(...)):
    filename = file.filename
    content = await file.read()
    extracted_text = ""

    try:
        if filename.endswith(".pdf"):
            pdf_reader = PdfReader(io.BytesIO(content))
            for page in pdf_reader.pages:
                text = page.extract_text()
                if text:
                    extracted_text += text + "\n"
        elif filename.endswith(".txt") or filename.endswith(".md"):
            extracted_text = content.decode("utf-8", errors="ignore")
        else:
            return {"status": "error", "message": "Only .txt, .md, and .pdf files are supported."}

        from knowledge_base import ingest_raw_text
        chunk_count = ingest_raw_text(extracted_text, filename)

        if chunk_count == 0:
            return {"status": "warning", "message": f"'{filename}' was empty or had no readable text."}

        return {
            "status": "success",
            "message": f"Successfully ingested '{filename}' ({chunk_count} chunks)."
        }
    except Exception as e:
        return {"status": "error", "message": f"Ingestion failed: {str(e)}"}