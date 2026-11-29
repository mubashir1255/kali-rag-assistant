import os
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
import io
import chromadb
from sentence_transformers import SentenceTransformer

# 1. Persistent ChromaDB client and embedding model
client = chromadb.PersistentClient(path="./rag_storage")
embedder = SentenceTransformer("all-MiniLM-L6-v2")

collection = client.get_or_create_collection(
    name="documents",
    metadata={"hnsw:space": "cosine"}
)

SUPPORTED_EXTENSIONS = (".txt", ".md", ".pdf", ".html", ".htm")

def extract_text(filename: str, content: bytes) -> str:
    """Turn an uploaded/loaded file into plain text. Raises ValueError for unsupported types."""
    name = filename.lower()
    if name.endswith(".pdf"):
        from pypdf import PdfReader
        pages = (page.extract_text() or "" for page in PdfReader(io.BytesIO(content)).pages)
        return "\n".join(pages)
    if name.endswith((".html", ".htm")):
        return html_to_text(content.decode("utf-8", errors="ignore"))
    if name.endswith((".txt", ".md")):
        return content.decode("utf-8", errors="ignore")
    raise ValueError(f"Unsupported file type: {filename} (use {', '.join(SUPPORTED_EXTENSIONS)})")

def html_to_text(raw_html: str) -> str:
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(raw_html, "html.parser")
    for tag in soup(["script", "style", "nav", "header", "footer", "aside", "form"]):
        tag.decompose()
    main = soup.find("main") or soup.find("article") or soup.body or soup
    lines = (line.strip() for line in main.get_text("\n").splitlines())
    return "\n".join(line for line in lines if line)

def chunk_text(text: str, chunk_size: int = 150, overlap: int = 25):
    words = text.split()
    chunks = []
    i = 0
    while i < len(words):
        chunk = " ".join(words[i:i + chunk_size])
        chunks.append(chunk)
        i += (chunk_size - overlap)
    return chunks

def ingest_raw_text(text: str, source_name: str):
    """Chunks and embeds raw string content into ChromaDB."""
    clean_text = text.strip()
    if not clean_text:
        return 0

    chunks = chunk_text(clean_text)
    embeddings = embedder.encode(chunks).tolist()
    ids = [f"{source_name}_chunk_{i}" for i in range(len(chunks))]
    metadatas = [{"source": source_name} for _ in chunks]

    # Drop chunks from an earlier upload of the same file, otherwise a shorter
    # new version leaves stale chunks behind.
    collection.delete(where={"source": source_name})
    collection.upsert(
        ids=ids,
        documents=chunks,
        embeddings=embeddings,
        metadatas=metadatas
    )
    return len(chunks)

def ingest_file(filepath: str):
    if not os.path.exists(filepath):
        print(f"Error: File '{filepath}' not found.")
        return 0

    with open(filepath, "r", encoding="utf-8") as f:
        text = f.read()

    count = ingest_raw_text(text, os.path.basename(filepath))
    print(f"Ingested {count} chunks from '{filepath}'.")
    return count

def query_knowledge(query_text: str, score_threshold: float = 0.72, max_chunks: int = 3):
    query_vector = embedder.encode([query_text]).tolist()
    results = collection.query(
        query_embeddings=query_vector,
        n_results=max_chunks
    )
    
    docs = results.get("documents", [[]])[0]
    distances = results.get("distances", [[]])[0]
    metas = results.get("metadatas", [[]])[0] or [{}] * len(docs)

    matching_chunks = []
    for idx, (doc, dist, meta) in enumerate(zip(docs, distances, metas)):
        print(f"[Debug] Chunk {idx+1} | Distance: {dist:.4f}")
        if dist <= score_threshold:
            # Label each chunk so the model can say which document it used.
            matching_chunks.append(f"[Source: {meta.get('source', 'unknown')}]\n{doc}")

    if matching_chunks:
        return "\n\n".join(matching_chunks)
    
    return ""

def auto_learn_from_search(query: str, search_text: str):
    """
    Automatically indexes live web search results into ChromaDB
    so that future queries recall this knowledge locally offline.
    """
    clean_text = search_text.strip()
    if not clean_text:
        return 0
    safe_slug = "".join(c if c.isalnum() else "_" for c in query.lower())[:35]
    source_tag = f"web_{safe_slug}"
    return ingest_raw_text(clean_text, source_tag)

if __name__ == "__main__":
    target_file = "sample_notes.txt"
    if os.path.exists(target_file):
        ingest_file(target_file)