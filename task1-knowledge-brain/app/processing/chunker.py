"""Split extracted articles into meaningful, self-contained chunks."""
import argparse
import json
import logging
import re
from pathlib import Path

logger = logging.getLogger(__name__)

IN_DIR = Path("data/extracted")
OUT_FILE = Path("data/chunks.jsonl")
MAX_CHARS = 1200
MIN_CHARS = 300
HEADING_RE = re.compile(r"^(#{1,6}) (.+)$")


def split_blocks(text: str) -> list[str]:
    """Split Markdown into blocks at blank lines, never inside a code fence."""
    blocks, current, in_fence = [], [], False
    for line in text.split("\n"):
        if line.startswith("```"):
            in_fence = not in_fence
        if not line.strip() and not in_fence:
            if current:
                blocks.append("\n".join(current))
                current = []
        else:
            current.append(line)
    if current:
        blocks.append("\n".join(current))
    return blocks


def _is_heading(block: str) -> re.Match | None:
    return HEADING_RE.match(block) if "\n" not in block else None


def _wrap_long(line: str, width: int) -> list[str]:
    """Break one very long line at spaces."""
    if len(line) <= width:
        return [line]
    out, current = [], ""
    for word in line.split(" "):
        if current and len(current) + len(word) + 1 > width:
            out.append(current)
            current = word
        else:
            current = f"{current} {word}" if current else word
    if current:
        out.append(current)
    return out


def split_oversized(block: str, max_chars: int) -> list[str]:
    """Split a block that is too big. Code fences and table headers are repeated."""
    if len(block) <= max_chars:
        return [block]
    lines = block.split("\n")
    header, footer = [], []
    if lines[0].startswith("```"):
        header, lines = [lines[0]], lines[1:]
        if lines and lines[-1].strip() == "```":
            footer, lines = ["```"], lines[:-1]
    elif lines[0].startswith("|") and len(lines) > 2:
        header, lines = lines[:2], lines[2:]
    width = max(max_chars - sum(len(x) + 1 for x in header + footer), 200)
    expanded = [piece for line in lines for piece in _wrap_long(line, width)]
    parts, current, size = [], [], 0
    for line in expanded:
        if current and size + len(line) + 1 > width:
            parts.append("\n".join(header + current + footer))
            current, size = [], 0
        current.append(line)
        size += len(line) + 1
    if current:
        parts.append("\n".join(header + current + footer))
    return parts


def _size(blocks: list[str]) -> int:
    return sum(len(b) + 2 for b in blocks)


def _context(title: str, path: list[str]) -> str:
    parts = []
    for item in [title] + path:
        if item and (not parts or parts[-1] != item):
            parts.append(item)
    return " > ".join(parts)


def chunk_article(article: dict, max_chars: int = MAX_CHARS, min_chars: int = MIN_CHARS) -> list[dict]:
    """Turn one extracted article into a list of chunk records."""
    title = article.get("title") or ""
    stack: list[tuple[int, str]] = []
    pieces: list[tuple[list[str], list[str]]] = []
    cur_path: list[str] = []
    cur_blocks: list[str] = []

    def flush() -> None:
        nonlocal cur_path, cur_blocks
        if cur_blocks:
            pieces.append((cur_path, cur_blocks))
        cur_path, cur_blocks = [], []

    for block in split_blocks(article.get("text", "")):
        match = _is_heading(block)
        if match:
            level = len(match.group(1))
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, match.group(2).strip()))
            if level <= 2 and _size(cur_blocks) >= min_chars:
                flush()
        for part in split_oversized(block, max_chars):
            if cur_blocks and _size(cur_blocks) + len(part) > max_chars:
                carry = []
                while cur_blocks and _is_heading(cur_blocks[-1]):
                    carry.insert(0, cur_blocks.pop())
                flush()
                if carry:
                    cur_blocks = carry
                    cur_path = [text for _, text in stack]
            if not cur_blocks:
                cur_path = [text for _, text in stack]
            cur_blocks.append(part)
    flush()

    images = article.get("images", [])
    marker_total = sum(b.count("[Image:") for _, blocks in pieces for b in blocks)
    by_order = marker_total == len(images)
    seen = 0
    records = []
    for index, (path, blocks) in enumerate(pieces):
        body = "\n\n".join(blocks)
        count = body.count("[Image:")
        if by_order:
            chunk_images = images[seen:seen + count]
        else:
            last = path[-1] if path else ""
            chunk_images = [i for i in images if i.get("section") == last] if count else []
        seen += count
        records.append({
            "chunk_id": f"{article['article_id']}-{index}",
            "article_id": article["article_id"],
            "url": article.get("url", ""),
            "title": title,
            "heading_path": path,
            "lastmod": article.get("lastmod"),
            "text": body,
            "embed_text": f"{_context(title, path)}\n\n{body}",
            "images": chunk_images,
            "has_table": any(b.startswith("|") for b in blocks),
            "has_code": any(b.startswith("```") for b in blocks),
        })
    return records


def run(limit: int | None = None) -> dict:
    """Chunk every extracted article and rewrite data/chunks.jsonl."""
    files = sorted(IN_DIR.glob("*.json"))
    if limit:
        files = files[:limit]
    OUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    sizes, tables, code, images = [], 0, 0, 0
    with OUT_FILE.open("w", encoding="utf-8") as out:
        for path in files:
            article = json.loads(path.read_text(encoding="utf-8"))
            for record in chunk_article(article):
                out.write(json.dumps(record, ensure_ascii=False) + "\n")
                sizes.append(len(record["text"]))
                tables += record["has_table"]
                code += record["has_code"]
                images += len(record["images"])
    return {
        "articles": len(files),
        "chunks": len(sizes),
        "avg_chars": round(sum(sizes) / len(sizes)) if sizes else 0,
        "min_chars": min(sizes) if sizes else 0,
        "max_chars": max(sizes) if sizes else 0,
        "with_table": tables,
        "with_code": code,
        "images_attached": images,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Split extracted articles into chunks")
    parser.add_argument("--limit", type=int, default=None, help="max articles to process")
    parser.add_argument("--show", help="print the chunks of one article id")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if args.show:
        article = json.loads((IN_DIR / f"{args.show}.json").read_text(encoding="utf-8"))
        for record in chunk_article(article):
            print("=" * 60)
            print(record["chunk_id"], "|", " > ".join(record["heading_path"]), "|", len(record["text"]), "chars")
            print("-" * 60)
            print(record["embed_text"])
        return
    print("Chunking:", run(limit=args.limit))


if __name__ == "__main__":
    main()
