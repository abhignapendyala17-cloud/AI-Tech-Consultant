"""Read the sitemap and return all article URLs."""
import json
import logging
import xml.etree.ElementTree as ET
from pathlib import Path

import httpx
from tenacity import retry, stop_after_attempt, wait_exponential

logger = logging.getLogger(__name__)

SITEMAP_URL = "https://support.brilliantdirectories.com/support/sitemap.xml"
NS = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
USER_AGENT = "AITechConsultantBot/0.1 (capstone project)"
OUTPUT_FILE = Path("data/sitemap_urls.json")
MAX_DEPTH = 3


@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=1, max=10), reraise=True)
def fetch_text(client: httpx.Client, url: str) -> str:
    response = client.get(url)
    response.raise_for_status()
    return response.text


def parse_sitemap(xml_text: str) -> tuple[str, list[dict]]:
    """Return ("index" or "urlset", [{"loc": ..., "lastmod": ...}])."""
    root = ET.fromstring(xml_text)
    kind = "index" if root.tag == NS + "sitemapindex" else "urlset"
    entries = []
    for item in root:
        loc = item.findtext(NS + "loc")
        if not loc:
            continue
        entries.append({"loc": loc.strip(), "lastmod": item.findtext(NS + "lastmod")})
    return kind, entries


def collect_urls(client: httpx.Client, url: str, depth: int = 0) -> list[dict]:
    """Follow sitemap indexes (child sitemaps) and return all page entries."""
    if depth > MAX_DEPTH:
        logger.warning("Max depth reached at %s", url)
        return []
    kind, entries = parse_sitemap(fetch_text(client, url))
    if kind == "urlset":
        return entries
    pages = []
    for entry in entries:
        logger.info("Reading child sitemap %s", entry["loc"])
        pages.extend(collect_urls(client, entry["loc"], depth + 1))
    return pages


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    headers = {"User-Agent": USER_AGENT}
    with httpx.Client(headers=headers, timeout=30, follow_redirects=True) as client:
        pages = collect_urls(client, SITEMAP_URL)
    unique = {p["loc"]: p for p in pages}
    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_FILE.write_text(json.dumps(list(unique.values()), indent=2), encoding="utf-8")
    print(f"Total URLs found: {len(pages)}")
    print(f"Unique URLs saved: {len(unique)} -> {OUTPUT_FILE}")
    for page in list(unique.values())[:5]:
        print(page["loc"])


if __name__ == "__main__":
    main()
