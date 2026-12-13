from app.processing.chunker import chunk_article, split_blocks, split_oversized

FENCE = "`" * 3

ARTICLE_TEXT = """# Database Administration

Link: https://example.com/a

The MySQL Database Manager allows direct access to the database.

# Access the Database Manager

1. Navigate to Developer Hub.
2. Select MySQL Database. [Image: no description]
3. Select the table to query. [Image: no description]

# Retrieve Data

The SELECT statement retrieves information.

### Retrieve all members

~~~
SELECT * FROM users_data;

-- blank line above stays inside the code block
~~~

The asterisk (*) returns every column.

# Summary

| Statement | Purpose |
| --- | --- |
| SELECT | Retrieve data |
| UPDATE | Modify records |

Always verify with a SELECT before UPDATE or DELETE.""".replace("~~~", FENCE)

IMAGES = [
    {"url": "https://x.com/1.png", "alt": "", "section": "Access the Database Manager"},
    {"url": "https://x.com/2.png", "alt": "", "section": "Access the Database Manager"},
]


def make_article(text=ARTICLE_TEXT, images=IMAGES):
    return {
        "article_id": "1", "url": "https://example.com/a", "title": "Database Administration",
        "lastmod": "2026-01-01", "text": text, "images": images,
    }


def test_split_blocks_keeps_code_fence_together():
    text = "intro\n\n~~~\na\n\nb\n~~~\n\noutro".replace("~~~", FENCE)
    blocks = split_blocks(text)
    assert blocks == ["intro", FENCE + "\na\n\nb\n" + FENCE, "outro"]


def test_chunks_respect_max_size_and_have_ids():
    chunks = chunk_article(make_article(), max_chars=300, min_chars=100)
    assert len(chunks) > 1
    assert all(len(c["text"]) <= 300 for c in chunks)
    assert [c["chunk_id"] for c in chunks] == [f"1-{i}" for i in range(len(chunks))]
    assert all(c["url"] == "https://example.com/a" for c in chunks)


def test_embed_text_has_title_and_heading_context():
    chunks = chunk_article(make_article(), max_chars=300, min_chars=100)
    retrieve = next(c for c in chunks if "SELECT * FROM users_data" in c["text"])
    assert retrieve["embed_text"].startswith("Database Administration > ")
    assert "Retrieve Data" in retrieve["embed_text"].split("\n")[0]


def test_code_block_is_never_cut_in_half():
    chunks = chunk_article(make_article(), max_chars=300, min_chars=100)
    for chunk in chunks:
        assert chunk["text"].count(FENCE) % 2 == 0


def test_heading_is_not_left_alone_at_chunk_end():
    chunks = chunk_article(make_article(), max_chars=120, min_chars=50)
    for chunk in chunks:
        last_block = chunk["text"].split("\n\n")[-1]
        assert not last_block.startswith("#")


def test_images_follow_document_order():
    chunks = chunk_article(make_article(), max_chars=300, min_chars=100)
    attached = [img["url"] for c in chunks for img in c["images"]]
    assert attached == ["https://x.com/1.png", "https://x.com/2.png"]
    for chunk in chunks:
        assert len(chunk["images"]) == chunk["text"].count("[Image:")


def test_image_fallback_when_counts_do_not_match():
    chunks = chunk_article(make_article(images=IMAGES[:1]), max_chars=300, min_chars=100)
    with_images = [c for c in chunks if "[Image:" in c["text"]]
    assert with_images
    assert all(img["section"] == "Access the Database Manager" for c in with_images for img in c["images"])


def test_oversized_table_repeats_header_row():
    rows = "\n".join(f"| item{i} | value{i} |" for i in range(60))
    table = "| Name | Value |\n| --- | --- |\n" + rows
    parts = split_oversized(table, 300)
    assert len(parts) > 1
    for part in parts:
        assert part.startswith("| Name | Value |\n| --- | --- |")
        assert len(part) <= 330


def test_oversized_code_block_keeps_fences():
    code = FENCE + "\n" + "\n".join(f"SELECT {i} FROM t;" for i in range(80)) + "\n" + FENCE
    parts = split_oversized(code, 300)
    assert len(parts) > 1
    for part in parts:
        assert part.startswith(FENCE) and part.endswith(FENCE)


def test_flags_for_tables_and_code():
    chunks = chunk_article(make_article(), max_chars=300, min_chars=100)
    assert any(c["has_table"] for c in chunks)
    assert any(c["has_code"] for c in chunks)
