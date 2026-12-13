"""Extract clean article content (text, headings, lists, tables, images) from saved HTML."""
import argparse
import json
import logging
import sqlite3
from pathlib import Path
from urllib.parse import urljoin

from bs4 import BeautifulSoup, NavigableString, Tag

logger = logging.getLogger(__name__)

RAW_DIR = Path("data/raw")
OUT_DIR = Path("data/extracted")
DB_FILE = Path("data/crawl.db")
BODY_SELECTORS = ["article#article-body", "div.article-body", "section[id^=article-show] article"]
SKIP_TAGS = {"script", "style", "noscript", "iframe", "form", "button"}
HEADING_TAGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
CONTAINER_TAGS = {"div", "section", "article", "figure", "main", "details", "tbody", "center"}
SPACED_TAGS = {"p", "div", "li", "section", "figure", "blockquote", "td", "th", "center"}


def clean(text: str) -> str:
    return " ".join(text.split())


class _Builder:
    """Walks the article HTML and builds Markdown while collecting images and links."""

    def __init__(self, base_url: str):
        self.base_url = base_url
        self.images: list[dict] = []
        self.links: list[str] = []
        self.headings: list[dict] = []
        self.tables = 0
        self.current_heading = ""

    def image(self, tag: Tag) -> str:
        src = tag.get("src") or tag.get("data-src") or ""
        if not src or src.startswith("data:"):
            return ""
        alt = clean(tag.get("alt") or "")
        self.images.append(
            {"url": urljoin(self.base_url, src), "alt": alt, "section": self.current_heading}
        )
        return f" [Image: {alt or 'no description'}] "

    def raw_inline(self, node: Tag, skip=frozenset()) -> str:
        parts = []
        for child in node.children:
            if isinstance(child, NavigableString):
                parts.append(str(child))
            elif child.name in SKIP_TAGS or child.name in skip:
                continue
            elif child.name == "img":
                parts.append(self.image(child))
            elif child.name == "br":
                parts.append(" ")
            else:
                if child.name == "a" and child.get("href"):
                    self.links.append(urljoin(self.base_url, child["href"]))
                inner = self.raw_inline(child)
                parts.append(f" {inner} " if child.name in SPACED_TAGS else inner)
        return "".join(parts)

    def inline(self, node: Tag, skip=frozenset()) -> str:
        return clean(self.raw_inline(node, skip))

    def list_block(self, node: Tag, depth: int = 0) -> list[str]:
        lines = []
        ordered = node.name == "ol"
        number = 0
        for item in node.find_all("li", recursive=False):
            number += 1
            marker = f"{number}." if ordered else "-"
            lines.append("  " * depth + f"{marker} {self.inline(item, skip={'ul', 'ol'})}")
            for sub in item.find_all(["ul", "ol"], recursive=False):
                lines.extend(self.list_block(sub, depth + 1))
        return lines

    def table_block(self, node: Tag) -> str:
        self.tables += 1
        rows = []
        for tr in node.find_all("tr"):
            cells = [self.inline(c).replace("|", "/") for c in tr.find_all(["th", "td"])]
            if cells:
                rows.append(cells)
        if not rows:
            return ""
        width = max(len(r) for r in rows)
        rows = [r + [""] * (width - len(r)) for r in rows]
        lines = ["| " + " | ".join(rows[0]) + " |", "| " + " | ".join(["---"] * width) + " |"]
        lines += ["| " + " | ".join(r) + " |" for r in rows[1:]]
        return "\n".join(lines)

    def blocks(self, node: Tag) -> list[str]:
        out = []
        for child in node.children:
            if isinstance(child, NavigableString):
                text = clean(str(child))
                if text:
                    out.append(text)
                continue
            name = child.name
            if name in SKIP_TAGS:
                continue
            if name in HEADING_TAGS:
                text = self.inline(child)
                if text:
                    self.current_heading = text
                    self.headings.append({"level": int(name[1]), "text": text})
                    out.append("#" * int(name[1]) + " " + text)
            elif name in ("ul", "ol"):
                out.append("\n".join(self.list_block(child)))
            elif name == "table":
                block = self.table_block(child)
                if block:
                    out.append(block)
            elif name == "pre":
                out.append("```\n" + child.get_text().strip("\n") + "\n```")
            elif name in CONTAINER_TAGS:
                out.extend(self.blocks(child))
            elif name == "img":
                marker = self.image(child).strip()
                if marker:
                    out.append(marker)
            else:
                if name == "a" and child.get("href"):
                    self.links.append(urljoin(self.base_url, child["href"]))
                text = self.inline(child)
                if text:
                    out.append(text)
        return out


def _title(soup: BeautifulSoup) -> str:
    og = soup.find("meta", attrs={"property": "og:title"})
    if og and og.get("content"):
        return clean(og["content"])
    if soup.title and soup.title.string:
        return clean(soup.title.string)
    return ""


def _meta(soup: BeautifulSoup) -> dict:
    meta = {}
    for name in ("description", "keywords"):
        tag = soup.find("meta", attrs={"name": name})
        if tag and tag.get("content"):
            meta[name] = clean(tag["content"])
    canonical = soup.find("link", rel="canonical")
    if canonical and canonical.get("href"):
        meta["canonical"] = canonical["href"]
    return meta


def extract_article(html: str, url: str, article_id: str) -> dict | None:
    """Return structured article content, or None if no article body was found."""
    soup = BeautifulSoup(html, "html.parser")
    container = None
    for selector in BODY_SELECTORS:
        container = soup.select_one(selector)
        if container is not None:
            break
    if container is None:
        return None
    builder = _Builder(url)
    blocks = builder.blocks(container)
    return {
        "article_id": article_id,
        "url": url,
        "title": _title(soup),
        "meta": _meta(soup),
        "headings": builder.headings,
        "tables": builder.tables,
        "images": builder.images,
        "links": sorted(set(builder.links)),
        "text": "\n\n".join(b for b in blocks if b.strip()),
    }


def run(limit: int | None = None) -> dict:
    """Extract every downloaded page listed as 'done' in the crawl database."""
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT url, article_id, lastmod FROM pages WHERE status = 'done' ORDER BY url"
    ).fetchall()
    conn.close()
    if limit:
        rows = rows[:limit]
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    stats = {"extracted": 0, "no_body": 0, "missing_file": 0, "headings": 0, "tables": 0, "images": 0}
    for row in rows:
        path = RAW_DIR / f"{row['article_id']}.html"
        if not path.exists():
            stats["missing_file"] += 1
            continue
        article = extract_article(path.read_text(encoding="utf-8"), row["url"], row["article_id"])
        if article is None:
            stats["no_body"] += 1
            logger.warning("No article body found: %s", row["url"])
            continue
        article["lastmod"] = row["lastmod"]
        out_file = OUT_DIR / f"{row['article_id']}.json"
        out_file.write_text(json.dumps(article, indent=2, ensure_ascii=False), encoding="utf-8")
        stats["extracted"] += 1
        stats["headings"] += len(article["headings"])
        stats["tables"] += article["tables"]
        stats["images"] += len(article["images"])
    return stats


def main() -> None:
    parser = argparse.ArgumentParser(description="Extract article content from saved HTML")
    parser.add_argument("--limit", type=int, default=None, help="max pages to process")
    parser.add_argument("--show", help="print one extracted article by article id")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if args.show:
        article = extract_article((RAW_DIR / f"{args.show}.html").read_text(encoding="utf-8"), "", args.show)
        if article is None:
            print("No article body found")
            return
        print("TITLE:", article["title"])
        print("META:", article["meta"])
        print("IMAGES:", article["images"])
        print("-" * 40)
        print(article["text"])
        return
    print("Extraction:", run(limit=args.limit))


if __name__ == "__main__":
    main()
