# Local RAG Cybersecurity Assistant

A private, offline-first AI chatbot for learning cybersecurity and Kali Linux. It runs **Qwen2.5-3B-Instruct** locally on the CPU through llama.cpp, streams answers to a web UI, and grounds them in your own documents (ChromaDB retrieval) or a live web search when needed. It answers in English, Roman Urdu or Urdu.

![Python](https://img.shields.io/badge/Python-3.12-blue?logo=python)
![llama.cpp](https://img.shields.io/badge/llama.cpp-GGUF-orange)
![FastAPI](https://img.shields.io/badge/FastAPI-0.110+-green?logo=fastapi)
![ChromaDB](https://img.shields.io/badge/VectorDB-ChromaDB-purple)

---

## Architecture Overview

```
User question / uploaded document (.txt .md .pdf .html)
               │
               ▼
   ┌───────────────────────┐
   │     Web interface     │  index.html
   └───────────┬───────────┘
               │ HTTP POST / Server-Sent Events (SSE)
               ▼
   ┌───────────────────────┐   1. search local documents   ┌──────────────────────┐
   │    FastAPI server     │ ────────────────────────────▶ │   ChromaDB storage   │
   │      server.py        │                               │  (all-MiniLM-L6-v2)  │
   └───────────┬───────────┘                               └──────────────────────┘
               │ 2. no match + factual/recent question?
               │    → DuckDuckGo + Wikipedia intro
               ▼
   ┌───────────────────────┐
   │ Qwen2.5-3B Q4_K_M     │  llm_backend.py (llama.cpp, CPU)
   │ cybersecurity prompt  │  falls back to HF Transformers (Qwen2.5-0.5B)
   └───────────────────────┘
```

---

## Key Features

- **Runs on a normal laptop:** Qwen2.5-3B quantised to 4-bit (Q4_K_M) needs no GPU. The whole server uses about 4 GB of RAM; the lighter 1.5B model is an option for smaller machines.
- **Cybersecurity assistant:** the system prompt asks for step-by-step explanations with exact commands, what each flag does, and how to defend against the attack. It assumes you are working in a lab, a CTF or on systems you are authorised to test.
- **Answers grounded in your documents:** retrieved chunks are labelled with their source, and the model is told to say "I don't know" when the reference does not contain the answer.
- **Ships with a Kali Linux knowledge pack:** a hand-written Kali reference (setup, nmap, Metasploit, Burp, sqlmap, Hashcat, Hydra, aircrack-ng, privilege escalation, Active Directory, OSINT, forensics, practice labs), a history of hacking (phone phreaking, the Morris worm, Kevin Mitnick, Stuxnet, WannaCry and more), plus the OWASP Top 10 and official Kali tool pages.
- **Smart web search:** only runs for factual or time-sensitive questions. It combines DuckDuckGo snippets with the intro paragraph of the best-matching Wikipedia article.
- **Long chats never overflow the context:** older messages are dropped automatically to fit the 2048-token window.
- **Streaming replies** over Server-Sent Events, with in-browser uploads of `.txt`, `.md`, `.pdf` and `.html` files.
- **Multilingual:** replies in English, Roman Urdu or Urdu script to match the user.

---

## Project Structure

```text
├── server.py                  # FastAPI app: /chat (SSE streaming), /upload, system prompt, search routing
├── llm_backend.py             # llama.cpp GGUF backend (HF Transformers fallback), history trimming
├── knowledge_base.py          # Text extraction, chunking, ChromaDB indexing and retrieval
├── web_search.py              # DuckDuckGo + Wikipedia search
├── ingest_folder.py           # CLI: load folders, URLs and URL lists into the knowledge base
├── knowledge/
│   ├── cybersecurity/
│   │   └── kali_linux.md      # Kali Linux reference
│   └── cyber_urls.txt         # OWASP Top 10 + Kali docs to index
├── index.html                 # Chat UI with document upload and web-search toggle
├── model.py                   # Experimental from-scratch transformer (RoPE, RMSNorm, SwiGLU); not used by the server
└── requirements.txt
```

---

## Getting Started

### 1. Prerequisites
- Python 3.10 or higher
- About 4 GB of free RAM (about 3 GB with the 1.5B model)
- Linux, macOS, or Windows (WSL2 recommended)

### 2. Set up the environment

```bash
git clone https://github.com/mubashir1255/kali-rag-assistant.git
cd kali-rag-assistant

python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### 3. Download the model

```bash
hf download Qwen/Qwen2.5-3B-Instruct-GGUF qwen2.5-3b-instruct-q4_k_m.gguf --local-dir ./gguf_models
```

On a machine with less RAM, use the 1.5B model instead. It is about twice as fast but makes more mistakes:

```bash
hf download Qwen/Qwen2.5-1.5B-Instruct-GGUF qwen2.5-1.5b-instruct-q4_k_m.gguf --local-dir ./gguf_models
GGUF_PATH=./gguf_models/qwen2.5-1.5b-instruct-q4_k_m.gguf python server.py
```

If the GGUF file is missing, the server falls back to Hugging Face Transformers with `./qwen_local` (Qwen2.5-0.5B-Instruct):

```bash
hf download Qwen/Qwen2.5-0.5B-Instruct --local-dir ./qwen_local
```

The embedding model (`all-MiniLM-L6-v2`) downloads automatically the first time. After that the app runs offline (web search aside).

### 4. Load the cybersecurity knowledge

```bash
python ingest_folder.py knowledge/cybersecurity --urls-file knowledge/cyber_urls.txt
```

### 5. Run the server

```bash
python server.py
```

Open http://127.0.0.1:8000 in your browser.

---

## Adding your own knowledge

Drop notes, CTF write-ups or PDFs into `knowledge/cybersecurity/` (or any folder) and load them:

```bash
python ingest_folder.py knowledge/cybersecurity                    # a folder of .txt .md .pdf .html
python ingest_folder.py --url https://www.kali.org/tools/hashcat/  # a single web page or PDF
python ingest_folder.py --urls-file knowledge/cyber_urls.txt       # a list of URLs
python ingest_folder.py --list                                     # what is indexed
python ingest_folder.py --remove kali_linux.md                     # remove a source
```

Re-running is safe: a document that is loaded again replaces its old chunks. Restart `server.py` afterwards. You can also upload files from the chat page.

Pages that are rendered with JavaScript come back empty. That is why the OWASP Top 10 is loaded from its Markdown files on GitHub and not from owasp.org.

---

## Configuration

| Setting | Where | Default |
|---|---|---|
| Model file | `GGUF_PATH` environment variable or `llm_backend.py` | `gguf_models/qwen2.5-3b-instruct-q4_k_m.gguf` |
| Context window | `N_CTX` in `llm_backend.py` | 2048 tokens |
| CPU threads | `N_THREADS` environment variable | half the hardware threads for writing the answer, all of them for reading the prompt |
| System prompt | `SYSTEM_PROMPT` in `server.py` | cybersecurity assistant |
| Retrieval cut-off | `score_threshold` in `knowledge_base.py` | 0.72 cosine distance (lower = stricter) |
| Chunk size | `chunk_text` in `knowledge_base.py` | 150 words, 25 overlap |

Chats are logged to `chat_log.jsonl` (git-ignored) for review only. They are unverified model output, so don't fine-tune on them.

---

## Limitations

- Small models (3B and 1.5B) sometimes mix up details, for example giving one user's password as another's, or reply in English to Roman Urdu questions. Check passwords, flags and commands against your notes before using them.
- The embedder is English-only, so Urdu questions may not find English documents. `paraphrase-multilingual-MiniLM-L12-v2` fixes this at the cost of about 600 MB more RAM.
- The 3B model takes about 20 seconds per answer on a laptop CPU. The 1.5B model is about twice as fast but less accurate.

---

## Legal

Use the techniques and tools described here only on systems you own or have written permission to test.
