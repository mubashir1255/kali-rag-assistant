import html
import json
import re
import urllib.parse
import urllib.request
from bs4 import BeautifulSoup

def search_web(query: str, max_results: int = 3) -> str:
    """
    Performs a live web search using DuckDuckGo HTML with a Wikipedia fallback.
    Returns cleaned, formatted search snippets.
    """
    clean_query = query.strip()
    if not clean_query:
        return ""

    results = []

    # 1. DuckDuckGo HTML search
    try:
        url = "https://html.duckduckgo.com/html/?q=" + urllib.parse.quote(clean_query)
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            }
        )
        with urllib.request.urlopen(req, timeout=6) as resp:
            soup = BeautifulSoup(resp.read().decode("utf-8", errors="ignore"), "html.parser")
            for item in soup.select(".result__body")[:max_results]:
                title_elem = item.select_one(".result__title")
                snippet_elem = item.select_one(".result__snippet")
                if snippet_elem:
                    title = html.unescape(title_elem.get_text().strip()) if title_elem else "Result"
                    snippet = html.unescape(snippet_elem.get_text().strip())
                    snippet = re.sub(r"\s+", " ", snippet)
                    results.append(f"• {title}: {snippet}")
    except Exception as e:
        print(f"[WebSearch] DuckDuckGo query failed: {e}")

    # 2. Wikipedia: add the intro of the best-matching article. DDG snippets are one-liners
    #    and often miss the actual answer; the intro paragraph usually contains it.
    wiki = _wikipedia_intro(clean_query)
    if wiki:
        results.insert(0, wiki)

    return "\n".join(results)


def _wikipedia_intro(query: str, max_chars: int = 2000) -> str:
    api = "https://en.wikipedia.org/w/api.php?"
    headers = {"User-Agent": "LocalRAGAssistant/1.0"}
    try:
        search_url = api + urllib.parse.urlencode(
            {"action": "query", "list": "search", "format": "json", "srlimit": 1, "srsearch": query})
        with urllib.request.urlopen(urllib.request.Request(search_url, headers=headers), timeout=5) as resp:
            hits = json.loads(resp.read().decode()).get("query", {}).get("search", [])
        if not hits:
            return ""
        title = hits[0]["title"]
        extract_url = api + urllib.parse.urlencode(
            {"action": "query", "prop": "extracts", "exintro": 1, "explaintext": 1,
             "redirects": 1, "format": "json", "titles": title})
        with urllib.request.urlopen(urllib.request.Request(extract_url, headers=headers), timeout=5) as resp:
            pages = json.loads(resp.read().decode()).get("query", {}).get("pages", {})
        text = next(iter(pages.values()), {}).get("extract", "").strip()
        text = re.sub(r"\s+", " ", text)[:max_chars]
        return f"• Wikipedia – {title}: {text}" if text else ""
    except Exception as e:
        print(f"[WebSearch] Wikipedia lookup failed: {e}")
        return ""
