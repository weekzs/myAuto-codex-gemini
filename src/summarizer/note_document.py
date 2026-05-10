"""
Structured note document model.

Generated notes arrive as loose Markdown-like text. This module turns that text
into a small, predictable block model so Markdown and HTML exports can be
rendered independently instead of one format depending on the other's quirks.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import html
import re
from pathlib import PurePosixPath
from typing import List
from urllib.parse import quote, urlsplit, urlunsplit

from src.summarizer.markdown_sanitizer import repair_markdown


KNOWN_SECTION_TITLES = {
    "内容概述",
    "核心知识点",
    "知识点关系",
    "关键见解",
    "核心收获",
    "操作步骤",
    "关键设置",
    "结果检查",
    "常见问题",
    "实践要点",
    "总结",
    "结语",
}


@dataclass
class NoteBlock:
    kind: str
    text: str = ""
    level: int = 0
    language: str = ""
    ordered: bool = False
    items: List[str] = field(default_factory=list)
    rows: List[List[str]] = field(default_factory=list)
    alt: str = ""
    src: str = ""


@dataclass
class NoteDocument:
    title: str
    blocks: List[NoteBlock] = field(default_factory=list)


def build_note_document(markdown_text: str, title: str = "学习笔记") -> NoteDocument:
    """Parse loose Markdown-like text into a stable note document."""
    repaired = repair_markdown(markdown_text or "")
    fallback_title = (title or "学习笔记").strip() or "学习笔记"
    doc = NoteDocument(title=fallback_title)
    lines = repaired.splitlines()
    i = 0

    while i < len(lines):
        line = lines[i].rstrip()
        stripped = line.strip()
        if not stripped:
            i += 1
            continue

        fence = re.match(r"^(`{3,}|~{3,})(.*)$", stripped)
        if fence:
            marker = fence.group(1)
            language = (fence.group(2) or "").strip()
            code_lines = []
            i += 1
            while i < len(lines):
                current = lines[i].rstrip()
                if current.strip() == marker:
                    i += 1
                    break
                code_lines.append(current)
                i += 1
            doc.blocks.append(
                NoteBlock(
                    kind="code",
                    language=language,
                    text="\n".join(code_lines).rstrip(),
                )
            )
            continue

        heading = re.match(r"^(#{1,6})\s+(.+?)\s*$", stripped)
        if heading:
            level = len(heading.group(1))
            heading_text = _clean_heading_text(heading.group(2))
            if level == 1 and not doc.blocks:
                doc.title = heading_text or doc.title
            elif heading_text:
                doc.blocks.append(
                    NoteBlock(kind="heading", level=level, text=heading_text)
                )
            i += 1
            continue

        plain_heading = _plain_heading_text(stripped)
        if plain_heading:
            level = 2 if plain_heading in {"总结", "结语", "核心收获"} else 3
            doc.blocks.append(
                NoteBlock(kind="heading", level=level, text=plain_heading)
            )
            i += 1
            continue

        image = re.match(r"^!\[([^\]]*)\]\((.+)\)\s*$", stripped)
        if image:
            doc.blocks.append(
                NoteBlock(kind="image", alt=image.group(1), src=image.group(2).strip())
            )
            i += 1
            continue

        if stripped.startswith("!["):
            i += 1
            continue

        if re.match(r"^\s*[-*_]{3,}\s*$", stripped):
            doc.blocks.append(NoteBlock(kind="hr"))
            i += 1
            continue

        if _is_table_start(lines, i):
            table_lines = []
            while i < len(lines) and _looks_like_table_line(lines[i]):
                table_lines.append(lines[i].strip())
                i += 1
            rows = _parse_table_rows(table_lines)
            if rows:
                doc.blocks.append(NoteBlock(kind="table", rows=rows))
            continue

        if re.match(r"^\s*(?:[-*+]\s+|\d+[.、]\s+)", line):
            ordered = bool(re.match(r"^\s*\d+[.、]\s+", line))
            items = []
            while i < len(lines):
                item_line = lines[i].rstrip()
                item_match = re.match(r"^\s*(?:[-*+]\s+|\d+[.、]\s+)(.+)$", item_line)
                if not item_match:
                    break
                items.append(item_match.group(1).strip())
                i += 1
            doc.blocks.append(NoteBlock(kind="list", ordered=ordered, items=items))
            continue

        if stripped.startswith(">"):
            quote_lines = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                quote_lines.append(lines[i].strip().lstrip(">").strip())
                i += 1
            doc.blocks.append(NoteBlock(kind="quote", text=" ".join(quote_lines)))
            continue

        paragraph_lines = [stripped]
        i += 1
        while i < len(lines) and not _is_block_boundary(lines, i):
            next_line = lines[i].strip()
            if next_line:
                paragraph_lines.append(next_line)
            i += 1
        paragraph = _clean_paragraph(" ".join(paragraph_lines))
        if paragraph:
            doc.blocks.append(NoteBlock(kind="paragraph", text=paragraph))

    if not doc.title:
        doc.title = fallback_title
    doc.blocks = _dedupe_neighbor_blocks(doc.blocks)
    return doc


def render_document_markdown(document: NoteDocument) -> str:
    """Render a canonical Markdown document from the block model."""
    lines = [f"# {document.title}", ""]
    for block in document.blocks:
        if block.kind == "heading":
            level = max(2, min(6, block.level or 2))
            heading_text = _escape_markdown_inline(block.text)
            if heading_text:
                lines += [f"{'#' * level} {heading_text}", ""]
        elif block.kind == "paragraph":
            paragraph = (block.text or "").strip()
            if paragraph:
                lines += [paragraph, ""]
        elif block.kind == "quote":
            for line in block.text.splitlines() or [block.text]:
                lines.append(f"> {line.strip()}" if line.strip() else ">")
            lines.append("")
        elif block.kind == "list":
            for idx, item in enumerate(block.items, start=1):
                marker = f"{idx}." if block.ordered else "-"
                item_text = _escape_list_item(item)
                if item_text:
                    lines.append(f"{marker} {item_text}")
            lines.append("")
        elif block.kind == "code":
            fence = _choose_code_fence(block.text or "")
            language = _clean_code_language(block.language)
            lines.append(f"{fence}{language}".rstrip())
            if block.text:
                lines.extend(block.text.splitlines())
            lines += [fence, ""]
        elif block.kind == "table":
            lines.extend(_render_markdown_table(block.rows))
            lines.append("")
        elif block.kind == "image":
            src = _safe_markdown_url(block.src)
            if src:
                lines += [f"![{_escape_markdown_alt(block.alt)}]({src})", ""]
        elif block.kind == "hr":
            lines += ["---", ""]
    return "\n".join(lines).strip() + "\n"


def _is_block_boundary(lines: List[str], index: int) -> bool:
    if index >= len(lines):
        return True
    stripped = lines[index].strip()
    if not stripped:
        return True
    if stripped.startswith(("```", "~~~", ">", "![", "|")):
        return True
    if re.match(r"^(#{1,6})\s+", stripped):
        return True
    if re.match(r"^\s*(?:[-*+]\s+|\d+[.、]\s+)", lines[index]):
        return True
    if re.match(r"^\s*[-*_]{3,}\s*$", stripped):
        return True
    return bool(_plain_heading_text(stripped))


def _plain_heading_text(line: str) -> str:
    original = (line or "").strip()
    text = _clean_heading_text(line)
    text = text.rstrip("：:")
    if text in KNOWN_SECTION_TITLES:
        return text
    if _looks_like_short_standalone_heading(original, text):
        return text
    return ""


def _clean_heading_text(text: str) -> str:
    text = re.sub(r"^[^\w\u4e00-\u9fff]+", "", text or "").strip()
    text = re.sub(r"\s+", " ", text).strip()
    return text.rstrip("：:").strip()


def _looks_like_short_standalone_heading(original: str, text: str) -> bool:
    if not text or len(text) > 32:
        return False
    if original.startswith(("**", "-", "*", "+", "|", ">", "![", "`")):
        return False
    if re.match(r"^\d+[.、]\s+", original):
        return False
    if re.search(r"[。；;!?！？]$", text):
        return False
    if re.search(r"[，,。；;!?！？].{4,}$", text):
        return False
    if re.match(r"^[QA][：:]", text, flags=re.IGNORECASE):
        return False
    if re.search(r"[：:]\s+\S", original):
        return False

    heading_keywords = (
        "总览",
        "概览",
        "主线",
        "背景",
        "过程",
        "流程",
        "设置",
        "验证",
        "排错",
        "原因",
        "影响",
        "比较",
        "评测",
        "测试",
        "结论",
        "建议",
        "清单",
        "复盘",
        "边界",
        "公式",
        "推导",
        "例题",
        "案例",
        "观点",
        "论证",
        "关系",
        "重点",
        "收获",
    )
    if any(keyword in text for keyword in heading_keywords):
        return True
    if re.match(r"^[一二三四五六七八九十]+[、.]\s*\S+", text):
        return True
    return bool(re.search(r"[\u4e00-\u9fff]", text) and len(text) <= 18)


def _clean_paragraph(text: str) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    return text


def _is_table_start(lines: List[str], index: int) -> bool:
    if index + 1 >= len(lines):
        return False
    return _looks_like_table_line(lines[index]) and bool(
        re.match(r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)+\|?\s*$", lines[index + 1])
    )


def _looks_like_table_line(line: str) -> bool:
    stripped = line.strip()
    return stripped.startswith("|") and "|" in stripped[1:]


def _parse_table_rows(table_lines: List[str]) -> List[List[str]]:
    rows = []
    for idx, line in enumerate(table_lines):
        if idx == 1 and re.match(
            r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)+\|?\s*$", line
        ):
            continue
        cells = [cell.strip() for cell in _split_table_cells(line)]
        rows.append(cells)
    if not rows:
        return []
    width = max(len(row) for row in rows)
    return [row + [""] * (width - len(row)) for row in rows]


def _render_markdown_table(rows: List[List[str]]) -> List[str]:
    if not rows:
        return []
    width = max(len(row) for row in rows)
    normalized = [row + [""] * (width - len(row)) for row in rows]
    header = [_escape_markdown_table_cell(cell) for cell in normalized[0]]
    output = [
        "| " + " | ".join(header) + " |",
        "| " + " | ".join("---" for _ in header) + " |",
    ]
    for row in normalized[1:]:
        output.append(
            "| " + " | ".join(_escape_markdown_table_cell(cell) for cell in row) + " |"
        )
    return output


def _split_table_cells(line: str) -> List[str]:
    cells: List[str] = []
    current: list[str] = []
    escaped = False
    for char in line.strip().strip("|"):
        if escaped:
            current.append(char)
            escaped = False
            continue
        if char == "\\":
            current.append(char)
            escaped = True
            continue
        if char == "|":
            cells.append("".join(current))
            current = []
        else:
            current.append(char)
    cells.append("".join(current))
    return cells


def _escape_markdown_inline(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip().replace("#", "\\#")


def _escape_list_item(text: str) -> str:
    item = re.sub(r"\s+", " ", text or "").strip()
    return re.sub(r"^(\d+[.、]|[-*+])\s+", r"\\\1 ", item)


def _escape_markdown_alt(text: str) -> str:
    return (text or "图片").replace("[", "\\[").replace("]", "\\]").strip() or "图片"


def _escape_markdown_table_cell(text: str) -> str:
    cell = re.sub(r"\s+", " ", text or "").strip()
    return cell.replace("|", "\\|")


def _clean_code_language(language: str) -> str:
    language = re.sub(r"[^A-Za-z0-9_.+-]", "", language or "")
    return language[:32]


def _choose_code_fence(code: str) -> str:
    longest = 0
    for match in re.finditer(r"`{3,}", code or ""):
        longest = max(longest, len(match.group(0)))
    return "`" * max(3, longest + 1)


def _safe_markdown_url(url: str) -> str:
    raw = (url or "").strip().replace("\\", "/")
    if not raw:
        return ""
    if re.match(r"(?i)^javascript:", raw):
        return ""
    split = urlsplit(raw)
    if split.scheme in {"http", "https"}:
        path = quote(split.path, safe="/-._~%")
        query = quote(split.query, safe="=&?/-._~%")
        return urlunsplit((split.scheme, split.netloc, path, query, split.fragment))
    return quote(str(PurePosixPath(raw)), safe="/-._~%")


def _dedupe_neighbor_blocks(blocks: List[NoteBlock]) -> List[NoteBlock]:
    deduped = []
    previous_key = None
    for block in blocks:
        key = (block.kind, block.level, block.text)
        if block.kind == "heading" and key == previous_key:
            continue
        deduped.append(block)
        previous_key = key
    return deduped


def render_inline_html(text: str) -> str:
    """Render a safe subset of inline Markdown for direct HTML output."""
    rendered = html.escape(text or "")
    rendered = re.sub(r"`([^`]+)`", lambda m: f"<code>{m.group(1)}</code>", rendered)
    rendered = re.sub(
        r"\*\*([^*\n]+?)\*\*",
        lambda m: f"<strong>{m.group(1).strip()}</strong>",
        rendered,
    )
    rendered = re.sub(
        r"\[([^\]]+)\]\(([^)]+)\)",
        lambda m: _render_safe_link(m.group(1), m.group(2)),
        rendered,
    )
    return rendered


def _render_safe_link(label: str, href: str) -> str:
    href = html.unescape(href).strip()
    if re.match(r"(?i)^\s*javascript:", href):
        return html.escape(label)
    return f'<a href="{html.escape(href, quote=True)}">{label}</a>'
