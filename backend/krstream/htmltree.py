"""A very small read-only HTML tree on top of :mod:`html.parser`.

Third-party pages are messy, but the parts we need are regular enough for three primitives:
find elements by tag/class, walk descendants, read their text. Keeping this in-house avoids a
parser dependency in the backend and keeps the behaviour identical to what the Kodi add-on could
do with the standard library.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from html.parser import HTMLParser

VOID_ELEMENTS = frozenset(
    {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    }
)

# Elements whose text is not content and must never leak into ``text()``.
_IGNORED_TEXT_TAGS = frozenset({"script", "style"})


@dataclass
class Node:
    """One element (or the synthetic document root) of a parsed page."""

    tag: str
    attrs: dict[str, str] = field(default_factory=dict)
    children: list[Node | str] = field(default_factory=list)
    parent: Node | None = field(default=None, repr=False)

    @property
    def classes(self) -> set[str]:
        return set((self.attrs.get("class") or "").split())

    def attr(self, name: str, default: str = "") -> str:
        return self.attrs.get(name, default)

    def iter(self) -> Iterator[Node]:
        """Depth-first walk over descendant elements, excluding ``self``."""
        for child in self.children:
            if isinstance(child, Node):
                yield child
                yield from child.iter()

    def find_all(
        self,
        tag: str | None = None,
        cls: str | None = None,
        **attrs: str,
    ) -> list[Node]:
        found = []
        for node in self.iter():
            if tag is not None and node.tag != tag:
                continue
            if cls is not None and cls not in node.classes:
                continue
            if any(node.attrs.get(name) != value for name, value in attrs.items()):
                continue
            found.append(node)
        return found

    def find(self, tag: str | None = None, cls: str | None = None, **attrs: str) -> Node | None:
        for node in self.iter():
            if tag is not None and node.tag != tag:
                continue
            if cls is not None and cls not in node.classes:
                continue
            if any(node.attrs.get(name) != value for name, value in attrs.items()):
                continue
            return node
        return None

    def nearest(self, tag: str | None = None, cls: str | None = None) -> Node | None:
        """Closest ancestor (or ``self``) matching the filter."""
        node: Node | None = self
        while node is not None:
            if (tag is None or node.tag == tag) and (cls is None or cls in node.classes):
                return node
            node = node.parent
        return None

    def text(self, skip_tags: frozenset[str] = _IGNORED_TEXT_TAGS) -> str:
        """Concatenated text of all descendants, ignoring script and style content."""
        parts: list[str] = []
        for child in self.children:
            if isinstance(child, str):
                parts.append(child)
            elif child.tag not in skip_tags:
                parts.append(child.text(skip_tags))
        return "".join(parts)

    def clean_text(self) -> str:
        """Text with runs of whitespace collapsed, as a page would render it."""
        return " ".join(self.text().split())


class _TreeBuilder(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = Node("#document")
        self._stack: list[Node] = [self.root]

    def _append(self, tag: str, attrs: list[tuple[str, str | None]], push: bool) -> None:
        node = Node(
            tag,
            {name: value if value is not None else "" for name, value in attrs},
            parent=self._stack[-1],
        )
        self._stack[-1].children.append(node)
        if push and tag not in VOID_ELEMENTS:
            self._stack.append(node)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._append(tag, attrs, push=True)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._append(tag, attrs, push=False)

    def handle_endtag(self, tag: str) -> None:
        # Close the nearest matching open element and drop anything left unclosed inside it,
        # which is how a browser recovers from a page that nests things badly.
        for index in range(len(self._stack) - 1, 0, -1):
            if self._stack[index].tag == tag:
                del self._stack[index:]
                return

    def handle_data(self, data: str) -> None:
        if data:
            self._stack[-1].children.append(data)


def parse_html(text: str) -> Node:
    """Return the document root of a parsed HTML page."""
    builder = _TreeBuilder()
    builder.feed(text)
    builder.close()
    return builder.root
