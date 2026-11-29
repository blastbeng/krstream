from __future__ import annotations

from krstream.htmltree import parse_html

PAGE = """
<html><body>
<div class="card galleryVideo"><a videos_id="a1" href="#">One</a>
  <img data-src="/thumbs/1.jpg" alt="one">
  <script>var x = 1;</script>
  <span class="duration">오늘</span>
</div>
<div class="card"><a videos_id="a2" href="#">Two</a></div>
<div class="broken"><p>unclosed <b>bold
</body></html>
"""


def test_find_by_tag_and_class() -> None:
    root = parse_html(PAGE)
    cards = root.find_all("div", cls="galleryVideo")
    assert len(cards) == 1
    assert cards[0].find("a").attr("videos_id") == "a1"


def test_multiple_classes_and_attributes() -> None:
    root = parse_html(PAGE)
    anchors = root.find_all("a", videos_id="a2")
    assert [node.clean_text() for node in anchors] == ["Two"]


def test_text_ignores_scripts_and_collapses_whitespace() -> None:
    root = parse_html(PAGE)
    card = root.find("div", cls="galleryVideo")
    assert card is not None
    assert "var x" not in card.text()
    assert card.find("span").clean_text() == "오늘"


def test_malformed_markup_does_not_crash() -> None:
    root = parse_html(PAGE)
    assert root.find("b") is not None
    assert root.find("p").clean_text() == "unclosed bold"


def test_attr_defaults_and_nearest() -> None:
    root = parse_html(PAGE)
    image = root.find("img")
    assert image is not None
    assert image.attr("data-src") == "/thumbs/1.jpg"
    assert image.attr("missing") == ""
    assert image.nearest("div") is root.find("div", cls="galleryVideo")
