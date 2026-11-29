"""
ingest_folder.py: load a folder of documents (and optionally web pages) into the RAG database.

Usage:
    ./venv/bin/python ingest_folder.py knowledge/cybersecurity
    ./venv/bin/python ingest_folder.py knowledge/cybersecurity --url https://www.kali.org/tools/nmap/
    ./venv/bin/python ingest_folder.py --urls-file knowledge/cyber_urls.txt
    ./venv/bin/python ingest_folder.py --list            # show what is indexed
    ./venv/bin/python ingest_folder.py --remove kali_linux.md

Re-running is safe: a file that is ingested again replaces its old chunks.
"""

import argparse
import os
import sys
import urllib.request

import knowledge_base as kb


def ingest_folder(folder: str) -> int:
    total = 0
    for root, _, files in os.walk(folder):
        for name in sorted(files):
            if not name.lower().endswith(kb.SUPPORTED_EXTENSIONS):
                continue
            path = os.path.join(root, name)
            # Use the path relative to the folder so two "README.md" files don't overwrite each other.
            source = os.path.relpath(path, folder)
            try:
                with open(path, "rb") as f:
                    text = kb.extract_text(name, f.read())
                count = kb.ingest_raw_text(text, source)
                total += count
                print(f"  [+] {source}: {count} chunks")
            except Exception as e:
                print(f"  [!] {source}: failed ({e})")
    return total


def ingest_url(url: str) -> int:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (LocalRAGAssistant)"})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw = resp.read()
            ctype = resp.headers.get("Content-Type", "")
        path = url.lower().split("?")[0]
        if "pdf" in ctype or path.endswith(".pdf"):
            text = kb.extract_text("page.pdf", raw)
        elif "text/plain" in ctype or path.endswith((".md", ".txt")):
            text = raw.decode("utf-8", errors="ignore")
        else:
            text = kb.html_to_text(raw.decode("utf-8", errors="ignore"))
        count = kb.ingest_raw_text(text, url)
        print(f"  [+] {url}: {count} chunks")
        return count
    except Exception as e:
        print(f"  [!] {url}: failed ({e})")
        return 0


def list_sources():
    metas = kb.collection.get(include=["metadatas"])["metadatas"]
    counts = {}
    for m in metas:
        counts[m.get("source", "unknown")] = counts.get(m.get("source", "unknown"), 0) + 1
    for source, n in sorted(counts.items()):
        print(f"  {n:4d} chunks  {source}")
    print(f"  {sum(counts.values()):4d} chunks total in {len(counts)} sources")


def main():
    parser = argparse.ArgumentParser(description="Load documents into the chatbot's knowledge base.")
    parser.add_argument("folders", nargs="*", help="Folders of .txt/.md/.pdf/.html files")
    parser.add_argument("--url", action="append", default=[], help="Web page or PDF URL to ingest (repeatable)")
    parser.add_argument("--urls-file", help="Text file with one URL per line (# for comments)")
    parser.add_argument("--list", action="store_true", help="List indexed sources")
    parser.add_argument("--remove", action="append", default=[], help="Remove a source by name (repeatable)")
    args = parser.parse_args()

    if not (args.folders or args.url or args.urls_file or args.list or args.remove):
        parser.print_help()
        sys.exit(1)

    for source in args.remove:
        kb.collection.delete(where={"source": source})
        print(f"  [-] removed {source}")

    urls = list(args.url)
    if args.urls_file:
        with open(args.urls_file, encoding="utf-8") as f:
            urls += [l.strip() for l in f if l.strip() and not l.startswith("#")]

    total = 0
    for folder in args.folders:
        if not os.path.isdir(folder):
            print(f"[!] Not a folder: {folder}")
            continue
        print(f"[*] Ingesting folder {folder}")
        total += ingest_folder(folder)
    if urls:
        print(f"[*] Ingesting {len(urls)} URL(s)")
        for url in urls:
            total += ingest_url(url)

    if args.folders or urls:
        print(f"[+] Done: {total} chunks added. Restart the server (server.py) so it picks up the new documents.")
    if args.list:
        list_sources()


if __name__ == "__main__":
    main()
