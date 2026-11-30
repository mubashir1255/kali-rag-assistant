"""
llm_backend.py — Unified LLM backend.
Uses llama.cpp (GGUF) when available for fast, low-RAM inference.
Falls back to Hugging Face Transformers otherwise.
"""

import os
import threading
from typing import Generator

N_CTX = 2048
# llama.cpp / HF generate are not safe to call from two requests at once.
_gen_lock = threading.Lock()

# Override with the GGUF_PATH environment variable, e.g. to try the 3B model.
GGUF_PATH = os.environ.get("GGUF_PATH", "./gguf_models/qwen2.5-3b-instruct-q4_k_m.gguf")
HF_MODEL_PATH = "./qwen_local"  # 0.5B fallback

_llm = None
_backend = None  # "gguf" or "hf"
_tokenizer = None
_model = None


def _load():
    global _llm, _backend, _tokenizer, _model

    if os.path.exists(GGUF_PATH):
        print(f"[Backend] Loading GGUF model via llama.cpp ({GGUF_PATH})...")
        from llama_cpp import Llama
        _llm = Llama(
            model_path=GGUF_PATH,
            n_ctx=N_CTX,
            # Writing the answer runs fastest on physical cores only (4 on an i5-1035G1),
            # reading the prompt runs fastest on all hardware threads (8).
            n_threads=int(os.environ.get("N_THREADS", max(1, (os.cpu_count() or 4) // 2))),
            n_threads_batch=os.cpu_count() or 4,
            verbose=False
        )
        _backend = "gguf"
        print(f"[Backend] {os.path.basename(GGUF_PATH)} (llama.cpp) ready!")
    else:
        print(f"[Backend] GGUF not found, falling back to HF Transformers ({HF_MODEL_PATH})...")
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer
        _tokenizer = AutoTokenizer.from_pretrained(HF_MODEL_PATH)
        _model = AutoModelForCausalLM.from_pretrained(HF_MODEL_PATH, torch_dtype=torch.float32)
        _model.eval()
        _backend = "hf"
        print("[Backend] Qwen2.5-0.5B (Transformers) ready!")


def load():
    _load()


def get_backend() -> str:
    return _backend or "unknown"


def get_model_name() -> str:
    """Human-readable name of the loaded model, e.g. 'qwen2.5-3b-instruct-q4_k_m'."""
    if _backend == "gguf":
        return os.path.splitext(os.path.basename(GGUF_PATH))[0]
    if _backend == "hf":
        return "Qwen2.5-0.5B (Transformers)"
    return "unknown"


def count_tokens(text: str) -> int:
    if _backend == "gguf":
        return len(_llm.tokenize(text.encode("utf-8"), add_bos=False))
    if _backend == "hf":
        return len(_tokenizer.encode(text))
    return len(text) // 3


def trim_history(messages: list, max_tokens: int) -> list:
    """Keep the system message and the final user message, then add as many of
    the most recent turns as fit so prompt + reply stay inside the context window."""
    budget = N_CTX - max_tokens - 64  # headroom for template tokens
    system = [m for m in messages[:1] if m["role"] == "system"]
    rest = messages[len(system):]
    if not rest:
        return messages
    last, earlier = rest[-1], rest[:-1]
    used = sum(count_tokens(m["content"]) + 4 for m in system + [last])
    kept = []
    for msg in reversed(earlier):
        cost = count_tokens(msg["content"]) + 4
        if used + cost > budget:
            break
        kept.insert(0, msg)
        used += cost
    if used > budget:  # final message alone is too long: cut it from the front
        ids_budget = max(budget - (used - count_tokens(last["content"])), 128)
        last = {**last, "content": last["content"][-ids_budget * 3:]}
    return system + kept + [last]


def stream_generate(messages: list, max_tokens: int = 250, temperature: float = 0.7) -> Generator[str, None, None]:
    """Stream tokens from the loaded backend given a list of chat messages."""
    if _backend not in ("gguf", "hf"):
        yield "[Error] No model loaded."
        return
    messages = trim_history(messages, max_tokens)
    with _gen_lock:
        if _backend == "gguf":
            yield from _stream_gguf(messages, max_tokens, temperature)
        else:
            yield from _stream_hf(messages, max_tokens, temperature)


def _stream_gguf(messages: list, max_tokens: int, temperature: float) -> Generator[str, None, None]:
    # Uses the chat template embedded in the GGUF file, so swapping models just works.
    stream = _llm.create_chat_completion(
        messages=messages,
        max_tokens=max_tokens,
        temperature=temperature,
        top_p=0.85,
        repeat_penalty=1.1,
        stream=True,
    )
    for chunk in stream:
        token = chunk["choices"][0]["delta"].get("content")
        if token:
            yield token


def _stream_hf(messages: list, max_tokens: int, temperature: float) -> Generator[str, None, None]:
    import torch
    from transformers import TextIteratorStreamer

    prompt = _tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
    inputs = _tokenizer(prompt, return_tensors="pt")
    streamer = TextIteratorStreamer(_tokenizer, skip_prompt=True, skip_special_tokens=True)

    gen_kwargs = dict(
        **inputs,
        streamer=streamer,
        max_new_tokens=max_tokens,
        temperature=temperature,
        top_p=0.85,
        do_sample=True,
        repetition_penalty=1.1
    )
    thread = threading.Thread(target=_model.generate, kwargs=gen_kwargs)
    thread.start()
    for token in streamer:
        yield token
    thread.join()
