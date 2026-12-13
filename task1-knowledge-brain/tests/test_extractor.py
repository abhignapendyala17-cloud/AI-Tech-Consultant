from app.processing.extractor import extract_article

URL = "https://example.com/support/solutions/articles/1-sample"

HTML = """<html><head>
<meta property="og:title" content="Sample Title">
<meta name="description" content="A short description">
</head><body>
<img src="/promo.png" alt="promo banner">
<section id="article-show-1"><article id="article-body" class="article-body">
<h2>Setup</h2>
<p>Open <a href="/x">settings</a> now.</p>
<ul><li>One</li><li>Two<ul><li>Nested</li></ul></li></ul>
<ol><li>First</li><li>Second</li></ol>
<table><tr><th>Name</th><th>Value</th></tr><tr><td>A</td><td>1</td></tr></table>
<p><img src="https://cdn.example.com/shot.png" alt="Screenshot of settings"></p>
</article></section></body></html>"""


def test_extract_structure():
    article = extract_article(HTML, URL, "1")
    assert article["title"] == "Sample Title"
    assert article["meta"]["description"] == "A short description"
    assert article["headings"] == [{"level": 2, "text": "Setup"}]
    assert article["tables"] == 1
    assert "## Setup" in article["text"]
    assert "- One" in article["text"]
    assert "  - Nested" in article["text"]
    assert "1. First" in article["text"]
    assert "| Name | Value |" in article["text"]
    assert "| A | 1 |" in article["text"]
    assert "https://example.com/x" in article["links"]


def test_images_only_from_article_body():
    article = extract_article(HTML, URL, "1")
    assert len(article["images"]) == 1
    assert article["images"][0]["url"] == "https://cdn.example.com/shot.png"
    assert article["images"][0]["alt"] == "Screenshot of settings"
    assert article["images"][0]["section"] == "Setup"
    assert "promo" not in article["text"]


def test_no_body_returns_none():
    assert extract_article("<html><body><p>hi</p></body></html>", URL, "2") is None


def test_space_before_wrapped_images():
    html = (
        '<article id="article-body"><ol>'
        '<li>Select it.<p><img src="https://x.com/a.png"></p></li>'
        '<li>Open it.<a href="/z"><img src="https://x.com/b.png"></a></li>'
        "</ol></article>"
    )
    article = extract_article(html, URL, "3")
    assert "1. Select it. [Image:" in article["text"]
    assert "2. Open it. [Image:" in article["text"]
