from app.ingestion.sitemap import parse_sitemap

URLSET = """<?xml version="1.0"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
<url><loc>https://example.com/a</loc><lastmod>2026-01-01</lastmod></url>
<url><loc>https://example.com/b</loc></url>
</urlset>"""

INDEX = """<?xml version="1.0"?>
<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
<sitemap><loc>https://example.com/sitemap-1.xml</loc></sitemap>
</sitemapindex>"""


def test_parse_urlset():
    kind, entries = parse_sitemap(URLSET)
    assert kind == "urlset"
    assert [e["loc"] for e in entries] == ["https://example.com/a", "https://example.com/b"]
    assert entries[0]["lastmod"] == "2026-01-01"
    assert entries[1]["lastmod"] is None


def test_parse_index():
    kind, entries = parse_sitemap(INDEX)
    assert kind == "index"
    assert entries[0]["loc"] == "https://example.com/sitemap-1.xml"
