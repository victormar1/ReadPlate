"""Check local Markdown links and heading fragments in checkouts and unpacked kits."""

import os
import re
import tempfile
import unittest
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]


def pages(root):
    yield from root.glob("*.md")
    for folder in (".github", "docs", "validation"):
        yield from (root / folder).rglob("*.md")


def prose(page):
    text = page.read_text(encoding="utf-8-sig")
    # Shell comments in fenced examples are not headings.
    return re.sub(r"^ {0,3}(`{3,}|~{3,}).*?^ {0,3}\1[ \t]*$", "", text, flags=re.M | re.S)


def heading_ids(page):
    """GitHub-style slugs for the ATX headings used in this project."""
    ids = set()
    for title in re.findall(r"^ {0,3}#{1,6}[ \t]+(.+)$", prose(page), re.M):
        base = re.sub(r"[^\w -]", "", title.strip().lower()).replace(" ", "-")
        slug = base
        suffix = 0
        while slug in ids:
            suffix += 1
            slug = f"{base}-{suffix}"
        ids.add(slug)
    return ids


def check_link(root, page, link):
    url = urlsplit(link)
    if url.scheme or url.netloc:
        return
    target = page.parent if url.path else page
    for part in PurePosixPath(unquote(url.path)).parts:
        if part == "..":
            if target == root:
                raise ValueError("Link leaves the project")
            target = target.parent
            continue
        # Windows exists() and Path comparisons may silently accept different case.
        if part not in os.listdir(target):
            raise ValueError(f"Missing or incorrectly cased path component: {part}")
        target /= part
        if not target.resolve(strict=True).is_relative_to(root):
            raise ValueError("Link leaves the project")
    if url.fragment and target.suffix.lower() == ".md":
        if unquote(url.fragment) not in heading_ids(target):
            raise ValueError(f"Missing heading: #{url.fragment}")


class DocumentationTest(unittest.TestCase):
    def test_local_links_and_headings(self):
        for page in pages(ROOT):
            # Match both the image and the surrounding link in a clickable preview.
            for link in re.findall(r"\]\(([^)]+)\)", prose(page)):
                with self.subTest(page=page.relative_to(ROOT).as_posix(), link=link):
                    check_link(ROOT, page, link)

    def test_wrong_case_and_example_comments_do_not_resolve(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work).resolve()
            page = root / "Guide.md"
            page.write_text("# First figure?\n\n~~~bash\n# Example only\n~~~\n", encoding="utf-8")
            check_link(root, page, "Guide.md#first-figure")
            for link in ("guide.md", "#example-only", "../Guide.md"):
                with self.subTest(link=link), self.assertRaises(ValueError):
                    check_link(root, page, link)
