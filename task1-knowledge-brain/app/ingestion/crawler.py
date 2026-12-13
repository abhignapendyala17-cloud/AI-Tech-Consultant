"""Polite, resumable crawler: downloads article HTML listed in the sitemap."""
import argparse
import hashlib
import json
import logging
import re
import sqlite3
import time
from pathlib import Path
from urllib.robotparser import RobotFileParser

import httpx
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

logger = logging.getLogger(__name__)

SITEMAP_FILE = Path("data/sitemap_urls.json")
DB_FILE = Path("data/crawl.db")
RAW_DIR = Path("data/raw")
ROBOTS_URL = "https://support.brilliantdirectories.com/robots.txt"
USER_AGENT = "AITechConsultantBot/0.1 (capstone project)"
ARTICLE_RE = re.compile(r"/articles/(\d+)")
DELAY_SECONDS = 1.0
MAX_ATTEMPTS = 3


def init_db(path: Path = DB_FILE) -> sqlite3.Connection:
    """Open (or create) the checkpoint database."""
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """CREATE TABLE IF NOT EXISTS pages (
            url TEXT PRIMARY KEY,
            article_id TEXT,
            lastmod TEXT,
            status TEXT NOT NULL DEFAULT 'pending',
            attempts INTEGER NOT NULL DEFAULT 0,
            http_status INTEGER,
            content_hash TEXT,
            error TEXT,
            fetched_at TEXT
        )"""
    )
    conn.commit()
    return conn


def seed_pages(conn: sqlite3.Connection, entries: list[dict]) -> int:
    """Add new article URLs. If lastmod changed, mark the page pending again."""
    added = 0
    for entry in entries:
        url = entry["loc"]
        match = ARTICLE_RE.search(url)
        if not match:
            continue
        lastmod = entry.get("lastmod")
        row = conn.execute("SELECT lastmod FROM pages WHERE url = ?", (url,)).fetchone()
        if row is None:
            conn.execute(
                "INSERT INTO pages (url, article_id, lastmod) VALUES (?, ?, ?)",
                (url, match.group(1), lastmod),
            )
            added += 1
        elif row["lastmod"] != lastmod:
            conn.execute(
                "UPDATE pages SET lastmod = ?, status = 'pending', attempts = 0 WHERE url = ?",
                (lastmod, url),
            )
    conn.commit()
    return added


def load_robots(client: httpx.Client) -> RobotFileParser:
    """Download and parse robots.txt (empty rules if it cannot be read)."""
    parser = RobotFileParser()
    try:
        response = client.get(ROBOTS_URL)
        lines = response.text.splitlines() if response.status_code == 200 else []
    except httpx.HTTPError as exc:
        logger.warning("Could not read robots.txt: %s", exc)
        lines = []
    parser.parse(lines)
    return parser


def _should_retry(exc: BaseException) -> bool:
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        return code == 429 or code >= 500
    return isinstance(exc, httpx.TransportError)


@retry(
    retry=retry_if_exception(_should_retry),
    stop=stop_after_attempt(3),
    wait=wait_exponential(min=2, max=20),
    reraise=True,
)
def fetch_page(client: httpx.Client, url: str) -> httpx.Response:
    response = client.get(url)
    response.raise_for_status()
    return response


def crawl(conn, client, robots, limit=None, delay=DELAY_SECONDS) -> dict:
    """Download every pending/failed page, saving a checkpoint after each one."""
    rows = conn.execute(
        "SELECT url, article_id FROM pages "
        "WHERE status IN ('pending', 'failed') AND attempts < ? ORDER BY url",
        (MAX_ATTEMPTS,),
    ).fetchall()
    if limit:
        rows = rows[:limit]
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    stats = {"done": 0, "failed": 0, "blocked": 0}
    for index, row in enumerate(rows, start=1):
        url = row["url"]
        if not robots.can_fetch(USER_AGENT, url):
            conn.execute(
                "UPDATE pages SET status = 'blocked', error = 'robots.txt' WHERE url = ?",
                (url,),
            )
            conn.commit()
            stats["blocked"] += 1
            continue
        try:
            response = fetch_page(client, url)
            html = response.text
            (RAW_DIR / f"{row['article_id']}.html").write_text(html, encoding="utf-8")
            digest = hashlib.sha256(html.encode("utf-8")).hexdigest()
            conn.execute(
                "UPDATE pages SET status = 'done', http_status = ?, content_hash = ?, "
                "error = NULL, fetched_at = datetime('now'), attempts = attempts + 1 "
                "WHERE url = ?",
                (response.status_code, digest, url),
            )
            stats["done"] += 1
        except Exception as exc:  # keep crawling even if one page fails
            code = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else None
            conn.execute(
                "UPDATE pages SET status = 'failed', http_status = ?, error = ?, "
                "attempts = attempts + 1 WHERE url = ?",
                (code, str(exc)[:300], url),
            )
            stats["failed"] += 1
            logger.warning("Failed %s: %s", url, exc)
        conn.commit()
        if index % 25 == 0:
            logger.info("Progress %d/%d %s", index, len(rows), stats)
        time.sleep(delay)
    return stats


def main() -> None:
    parser = argparse.ArgumentParser(description="Crawl article pages from the sitemap")
    parser.add_argument("--limit", type=int, default=None, help="max pages this run")
    parser.add_argument("--delay", type=float, default=DELAY_SECONDS, help="seconds between requests")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    entries = json.loads(SITEMAP_FILE.read_text(encoding="utf-8"))
    conn = init_db()
    added = seed_pages(conn, entries)
    logger.info("Seeded %d new article URLs", added)
    headers = {"User-Agent": USER_AGENT}
    with httpx.Client(headers=headers, timeout=30, follow_redirects=True) as client:
        robots = load_robots(client)
        stats = crawl(conn, client, robots, limit=args.limit, delay=args.delay)
    print("This run:", stats)
    totals = conn.execute("SELECT status, COUNT(*) AS n FROM pages GROUP BY status").fetchall()
    print("Overall:", {row["status"]: row["n"] for row in totals})


if __name__ == "__main__":
    main()
