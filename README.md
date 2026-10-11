# Local RAG LLM Assistant

A privacy-focused, low-latency AI chatbot powered by a local transformer architecture, served via an asynchronous FastAPI streaming engine, and augmented with dynamic Retrieval-Augmented Generation (RAG) using ChromaDB.

![Python](https://img.shields.io/badge/Python-3.12-blue?logo=python)
![PyTorch](https://img.shields.io/badge/PyTorch-2.0+-red?logo=pytorch)
![FastAPI](https://img.shields.io/badge/FastAPI-0.110+-green?logo=fastapi)
![ChromaDB](https://img.shields.io/badge/VectorDB-ChromaDB-purple)
![License](https://img.shields.io/badge/License-MIT-green)

---

## Architecture Overview

```
User Query / Document (.txt, .pdf)
               │
               ▼
   ┌───────────────────────┐
   │ Dynamic Web Interface │
   └───────────┬───────────┘
               │ HTTP POST / Server-Sent Events (SSE)
               ▼
   ┌───────────────────────┐       Semantic Similarity
   │    FastAPI Server     │ ──────────────────────────────┐
   └───────────┬───────────┘                               ▼
               │                                ┌──────────────────────┐
               │ Context Guardrail              │   ChromaDB Storage   │
               │ (Cosine Distance <= 0.70)      │  (all-MiniLM-L6-v2)  │
               ▼                                └──────────────────────┘
   ┌───────────────────────┐
   │ SmolLM-135M-Instruct  │
   │  (PyTorch Inference)  │
   └───────────────────────┘
```

---

## Key Features

- **Modern Transformer Architecture:** Custom implementation of modern LLM primitives in PyTorch, featuring Rotary Positional Embeddings (RoPE), Pre-RMSNorm, and SwiGLU activation functions.
- **Asynchronous Token Streaming:** Real-time generation powered by Hugging Face's `TextIteratorStreamer` and FastAPI `StreamingResponse` using Server-Sent Events (SSE).
- **Dynamic In-Browser Document Ingestion:** Upload `.pdf` or `.txt` documents directly through the web UI. Files are extracted, chunked using sliding-window overlap, vectorized via `all-MiniLM-L6-v2`, and indexed into ChromaDB on the fly.
- **Distance-Threshold Guardrails:** Enforces a cosine distance threshold ($\le 0.70$) to prevent context bleeding during regular conversation while grounding factual queries.
- **100% Offline & Private:** Fully self-hosted on local hardware with zero external API calls or telemetry.

---

## Project Structure

```text
├── model.py              # PyTorch transformer architecture (RoPE, RMSNorm, SwiGLU)
├── knowledge_base.py     # Document chunking, vector indexing, and semantic search
├── server.py             # FastAPI backend with SSE streaming and /upload endpoints
├── index.html            # Responsive UI with live document upload & chat streaming
├── requirements.txt      # Project dependencies
├── .gitignore            # Rules preventing commit of model weights and DB caches
└── README.md             # Project documentation
```

---

## Getting Started

### 1. Prerequisites
- Python 3.10 or higher
- Linux, macOS, or Windows (WSL2 recommended)

### 2. Setup Environment

```bash
git clone https://github.com/<YOUR_GITHUB_USERNAME>/local-rag-llm-assistant.git
cd local-rag-llm-assistant

python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### 3. Download the SmolLM Weights

Fetch and cache the `SmolLM-135M-Instruct` checkpoint locally:

```bash
python -c "
from transformers import AutoModelForCausalLM, AutoTokenizer
model_id = 'HuggingFaceTB/SmolLM-135M-Instruct'
tokenizer = AutoTokenizer.from_pretrained(model_id)
model = AutoModelForCausalLM.from_pretrained(model_id)
tokenizer.save_pretrained('./smollm_local')
model.save_pretrained('./smollm_local')
"
```

### 4. Run the Backend

```bash
python server.py
```

### 5. Launch the Client

Open `index.html` in your web browser. You can now chat locally or upload `.txt` / `.pdf` files to query your custom documents in real time.

---

## License

This project is licensed under the MIT License.