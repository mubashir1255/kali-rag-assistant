import os
import chromadb
from sentence_transformers import SentenceTransformer

# 1. Persistent ChromaDB client and embedding model
client = chromadb.PersistentClient(path="./rag_storage")
embedder = SentenceTransformer("all-MiniLM-L6-v2")

collection = client.get_or_create_collection(
    name="documents",
    metadata={"hnsw:space": "cosine"}
)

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

def query_knowledge(query_text: str, score_threshold: float = 0.70):
    query_vector = embedder.encode([query_text]).tolist()
    results = collection.query(
        query_embeddings=query_vector,
        n_results=1
    )
    
    docs = results.get("documents", [[]])[0]
    distances = results.get("distances", [[]])[0]

    if distances:
        print(f"[Debug] Query: '{query_text}' | Cosine Distance: {distances[0]:.4f}")

    if docs and distances and distances[0] <= score_threshold:
        return docs[0]
    
    return ""

if __name__ == "__main__":
    target_file = "sample_notes.txt"
    if os.path.exists(target_file):
        ingest_file(target_file)