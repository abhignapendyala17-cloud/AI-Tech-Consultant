from urllib.robotparser import RobotFileParser

import httpx

from app.ingestion import crawler

ENTRIES = [
    {"loc": "https://example.com/support/solutions/articles/111-a", "lastmod": "2026-01-01"},
    {"loc": "https://example.com/support/solutions/articles/222-b", "lastmod": "2026-01-02"},
    {"loc": "https://example.com/support/solutions/folders/333", "lastmod": "2026-01-03"},
]


def make_robots(lines):
    robots = RobotFileParser()
    robots.parse(lines)
    return robots


def make_client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_seed_is_idempotent_and_skips_non_articles(tmp_path):
    conn = crawler.init_db(tmp_path / "c.db")
    assert crawler.seed_pages(conn, ENTRIES) == 2
    assert crawler.seed_pages(conn, ENTRIES) == 0
    assert conn.execute("SELECT COUNT(*) FROM pages").fetchone()[0] == 2


def test_lastmod_change_resets_to_pending(tmp_path):
    conn = crawler.init_db(tmp_path / "c.db")
    crawler.seed_pages(conn, ENTRIES)
    conn.execute("UPDATE pages SET status = 'done'")
    crawler.seed_pages(conn, [dict(ENTRIES[0], lastmod="2026-06-01")])
    row = conn.execute("SELECT status FROM pages WHERE url = ?", (ENTRIES[0]["loc"],)).fetchone()
    assert row["status"] == "pending"


def test_crawl_saves_html_and_resumes(tmp_path, monkeypatch):
    monkeypatch.setattr(crawler, "RAW_DIR", tmp_path / "raw")
    conn = crawler.init_db(tmp_path / "c.db")
    crawler.seed_pages(conn, ENTRIES)
    client = make_client(lambda request: httpx.Response(200, text="<html>hi</html>"))
    robots = make_robots([])
    first = crawler.crawl(conn, client, robots, delay=0)
    assert first["done"] == 2
    assert (tmp_path / "raw" / "111.html").exists()
    second = crawler.crawl(conn, client, robots, delay=0)
    assert second["done"] == 0


def test_robots_disallow_is_respected(tmp_path, monkeypatch):
    monkeypatch.setattr(crawler, "RAW_DIR", tmp_path / "raw")
    conn = crawler.init_db(tmp_path / "c.db")
    crawler.seed_pages(conn, ENTRIES)
    calls = []

    def handler(request):
        calls.append(str(request.url))
        return httpx.Response(200, text="ok")

    robots = make_robots(["User-agent: *", "Disallow: /support/solutions/articles/111"])
    stats = crawler.crawl(conn, make_client(handler), robots, delay=0)
    assert stats["blocked"] == 1
    assert stats["done"] == 1
    assert all("111" not in call for call in calls)


def test_http_error_marks_failed(tmp_path, monkeypatch):
    monkeypatch.setattr(crawler, "RAW_DIR", tmp_path / "raw")
    conn = crawler.init_db(tmp_path / "c.db")
    crawler.seed_pages(conn, ENTRIES)
    client = make_client(lambda request: httpx.Response(404))
    stats = crawler.crawl(conn, client, make_robots([]), delay=0)
    assert stats["failed"] == 2
    row = conn.execute("SELECT attempts, http_status FROM pages").fetchone()
    assert row["attempts"] == 1
    assert row["http_status"] == 404
