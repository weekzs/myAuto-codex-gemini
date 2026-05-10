"""
Markdown repair helpers for generated learning notes.

The model occasionally emits Markdown that is readable to humans but fragile for
renderers: an unclosed fenced code block, inline list markers inside one long
paragraph, or label-style paragraphs that never become proper structure. These
helpers make the saved Markdown and exported HTML agree with each other.
"""

from __future__ import annotations

import re


SECTION_LABELS = (
    "目标",
    "操作步骤",
    "关键设置",
    "结果检查",
    "常见问题",
    "注意事项",
    "前提条件",
    "适用场景",
    "判断依据",
    "测试维度",
    "核心结论",
    "优势",
    "短板",
    "优缺点",
    "能力边界",
    "选型建议",
    "排错方式",
    "失败原因",
    "解决思路",
    "背景",
    "关键过程",
    "因果关系",
    "论证结构",
    "概念辨析",
    "案例说明",
    "落地建议",
    "核心技巧",
    "核心知识点",
    "知识点关系",
    "关键见解",
    "原因分析",
    "解决方法",
    "结果",
    "总结",
)

_FENCE_RE = re.compile(r"^([ \t]*)(`{3,}|~{3,})(.*)$")
_SECTION_LABEL_RE = re.compile(
    rf"^(\s*)({'|'.join(re.escape(label) for label in SECTION_LABELS)})[：:]\s*(.*)$"
)
_MID_SECTION_LABEL_RE = re.compile(
    rf"(?<![\n#.、\d])\s+({'|'.join(re.escape(label) for label in SECTION_LABELS)})[：:]\s*"
)
_LIST_LINE_RE = re.compile(r"^\s*(?:[-*+]\s+|\d+[.、]\s+)")
_HEADING_RE = re.compile(r"^\s*#{1,6}\s+")
_HEADING_LINE_RE = re.compile(r"^(\s*)(#{1,6})(?:\s+(.*?))?\s*$")
_PLACEHOLDER_RE = re.compile(r"(?<!!)\[[^\[\]\n]{1,80}\](?!\()")
_PURE_PLACEHOLDER_RE = re.compile(r"^\[[^\[\]\n]{1,80}\]$")
_PLACEHOLDER_WORDS = (
    "主题标题",
    "知识点名称",
    "步骤/模块名称",
    "核心问题或观点",
    "事件/主题",
    "框架/案例/主题",
    "填写",
    "替换",
    "图片路径",
    "截图描述",
    "如适用",
)


def repair_markdown(markdown_text: str) -> str:
    """Return renderer-friendly Markdown without changing the note's meaning."""
    text = (markdown_text or "").replace("\r\n", "\n").replace("\r", "\n")
    text = _normalize_inline_fence_positions(text)
    text = _repair_unclosed_fenced_code_blocks(text)
    text = _normalize_markdown_spacing(text)
    text = _repair_markdown_tables(text)
    text = _repair_markdown_headings_and_placeholders(text)
    text = _repair_unclosed_fenced_code_blocks(text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _normalize_inline_fence_positions(text: str) -> str:
    """Move inline triple-backtick fences onto their own lines."""
    normalized: list[str] = []
    fence_with_prefix = re.compile(r"(`{3,}|~{3,})([A-Za-z0-9_.+-]*)[ \t]*(.*)$")
    fence_at_start = re.compile(r"^(\s*)(`{3,}|~{3,})([A-Za-z0-9_.+-]*)[ \t]+(.+)$")

    for line in text.split("\n"):
        stripped = line.lstrip()
        if stripped.startswith(("```", "~~~")):
            start_match = fence_at_start.match(line)
            if start_match:
                indent, marker, language, rest = start_match.groups()
                normalized.append(f"{indent}{marker}{language}")
                normalized.append(rest.rstrip())
            else:
                normalized.append(line)
            continue

        inline_match = fence_with_prefix.search(line)
        if not inline_match:
            normalized.append(line)
            continue

        prefix = line[: inline_match.start()].rstrip()
        marker, language, rest = inline_match.groups()
        if prefix:
            normalized.append(prefix)
        normalized.append(f"{marker}{language}")
        if rest.strip():
            normalized.append(rest.strip())

    return "\n".join(normalized)


def _repair_unclosed_fenced_code_blocks(text: str) -> str:
    lines = text.split("\n")
    output = []
    in_fence = False
    fence_char = "`"
    fence_len = 3
    language = ""
    block_nonblank = 0
    prev_nonblank = ""

    for index, line in enumerate(lines):
        if not in_fence:
            match = _FENCE_RE.match(line)
            if match:
                marker = match.group(2)
                in_fence = True
                fence_char = marker[0]
                fence_len = len(marker)
                language = (match.group(3) or "").strip().lower()
                block_nonblank = 0
                prev_nonblank = ""
            output.append(line)
            continue

        if _is_closing_fence(line, fence_char, fence_len):
            output.append(line)
            in_fence = False
            continue

        if _should_close_fence_before_line(
            line=line,
            prev_nonblank=prev_nonblank,
            language=language,
            block_nonblank=block_nonblank,
            all_lines=lines,
            index=index,
        ):
            output.append(fence_char * fence_len)
            output.append("")
            in_fence = False
            output.append(line)
            continue

        output.append(line)
        if line.strip():
            block_nonblank += 1
            prev_nonblank = line.strip()

    if in_fence:
        if output and output[-1].strip():
            output.append("")
        output.append(fence_char * fence_len)

    return "\n".join(output)


def _is_closing_fence(line: str, fence_char: str, fence_len: int) -> bool:
    stripped = line.strip()
    if not stripped.startswith(fence_char * fence_len):
        return False
    return all(ch == fence_char for ch in stripped)


def _should_close_fence_before_line(
    line: str,
    prev_nonblank: str,
    language: str,
    block_nonblank: int,
    all_lines: list[str],
    index: int,
) -> bool:
    stripped = line.strip()
    if not stripped:
        return False
    if not _looks_like_markdown_boundary(stripped):
        return False
    if _block_looks_complete(prev_nonblank, language):
        return True
    return block_nonblank >= 3 and _next_lines_look_like_prose(all_lines, index)


def _looks_like_markdown_boundary(stripped: str) -> bool:
    if _HEADING_RE.match(stripped):
        return True
    if _SECTION_LABEL_RE.match(stripped):
        return True
    if re.match(r"^\*\*[^*：:]{1,24}[：:]\*\*", stripped):
        return True
    if re.match(
        r"^(?:\d+[.、]\s+|[-*+]\s+)(?:[✅❌⚡]?\s*)?[\u4e00-\u9fffQA]", stripped
    ):
        return True
    if re.match(r"^[QA][：:]\s+", stripped, flags=re.IGNORECASE):
        return True
    return False


def _block_looks_complete(prev_nonblank: str, language: str) -> bool:
    if not prev_nonblank:
        return False
    lowered = prev_nonblank.lower()
    if lowered.endswith(("</script>", "</style>", "</html>")):
        return True
    if prev_nonblank.endswith((";", "}", ")", "});", "})();")):
        return True
    if language in {"javascript", "js", "typescript", "ts", "html"}:
        return not prev_nonblank.endswith((",", "\\", "(", "{", "[", "="))
    return False


def _next_lines_look_like_prose(all_lines: list[str], index: int) -> bool:
    window = [line.strip() for line in all_lines[index : index + 4] if line.strip()]
    if not window:
        return False
    prose_hits = sum(
        1
        for line in window
        if _looks_like_markdown_boundary(line)
        or re.search(r"[\u4e00-\u9fff].*[。；：:]", line)
    )
    return prose_hits >= 1


def _normalize_markdown_spacing(text: str) -> str:
    lines = text.split("\n")
    output: list[str] = []
    chunk: list[str] = []
    in_fence = False
    fence_char = "`"
    fence_len = 3

    def flush_chunk() -> None:
        if not chunk:
            return
        normalized = _normalize_markdown_text_chunk("\n".join(chunk))
        output.extend(normalized.split("\n"))
        chunk.clear()

    for line in lines:
        if not in_fence:
            match = _FENCE_RE.match(line)
            if match:
                flush_chunk()
                marker = match.group(2)
                in_fence = True
                fence_char = marker[0]
                fence_len = len(marker)
                output.append(line)
            else:
                chunk.append(line)
            continue

        output.append(line)
        if _is_closing_fence(line, fence_char, fence_len):
            in_fence = False

    flush_chunk()
    return "\n".join(output)


def _normalize_markdown_text_chunk(chunk: str) -> str:
    chunk = re.sub(r"[ \t]+$", "", chunk, flags=re.MULTILINE)
    chunk = _normalize_spaced_bold_markers(chunk)
    chunk = _MID_SECTION_LABEL_RE.sub(lambda m: f"\n\n{m.group(1)}： ", chunk)
    chunk = re.sub(
        r"(?<!\n)\s+(\d+[.、]\s+(?=[\u4e00-\u9fffA-Za-z]))",
        r"\n\1",
        chunk,
    )
    chunk = re.sub(
        r"(?<!\n)\s+([-*+]\s+(?=(?:[✅❌⚡•]|Q[：:]|A[：:]|[\u4e00-\u9fff])))",
        r"\n\1",
        chunk,
    )

    expanded_lines: list[str] = []
    for line in chunk.split("\n"):
        line = _bold_section_label(line)
        line = _split_label_line_before_list(line)
        for expanded in line.split("\n"):
            expanded_lines.append(_bold_list_item_label(expanded))

    spaced_lines: list[str] = []
    for line in expanded_lines:
        stripped = line.strip()
        previous = _previous_nonblank(spaced_lines)
        if stripped and previous and _needs_blank_before(stripped, previous):
            if spaced_lines and spaced_lines[-1].strip():
                spaced_lines.append("")
        spaced_lines.append(line.rstrip())

    return "\n".join(spaced_lines)


def _normalize_spaced_bold_markers(text: str) -> str:
    """Fix model output like '** 前端能力： **' so Markdown renders bold."""
    text = re.sub(
        r"\*\*[ \t]+([^*\n]+?)[ \t]+\*\*",
        lambda m: f"**{m.group(1).strip()}**",
        text,
    )
    text = re.sub(
        r"\*\*[ \t]+([^*\n]+?)\*\*",
        lambda m: f"**{m.group(1).strip()}**",
        text,
    )
    text = re.sub(
        r"\*\*([^*\n]+?)[ \t]+\*\*",
        lambda m: f"**{m.group(1).strip()}**",
        text,
    )
    return text


def _repair_markdown_headings_and_placeholders(text: str) -> str:
    output: list[str] = []
    heading_counters: dict[int, int] = {}
    previous_heading = ""
    in_fence = False
    fence_char = "`"
    fence_len = 3

    for line in text.split("\n"):
        if not in_fence:
            fence_match = _FENCE_RE.match(line)
            if fence_match:
                marker = fence_match.group(2)
                in_fence = True
                fence_char = marker[0]
                fence_len = len(marker)
                output.append(line.rstrip())
                continue
        else:
            output.append(line.rstrip())
            if _is_closing_fence(line, fence_char, fence_len):
                in_fence = False
            continue

        repaired_heading = _repair_heading_line(line, heading_counters)
        if repaired_heading is None:
            continue
        if repaired_heading != line:
            line = repaired_heading

        if _line_is_only_placeholder(line):
            continue
        line = _strip_inline_placeholders(line)

        stripped = line.strip()
        if _HEADING_RE.match(stripped):
            if previous_heading == stripped:
                continue
            previous_heading = stripped
        elif stripped:
            previous_heading = ""

        output.append(line.rstrip())

    return "\n".join(output)


def _repair_markdown_tables(text: str) -> str:
    output: list[str] = []
    in_fence = False
    fence_char = "`"
    fence_len = 3
    lines = text.split("\n")
    index = 0

    while index < len(lines):
        line = lines[index]
        if not in_fence:
            fence_match = _FENCE_RE.match(line)
            if fence_match:
                marker = fence_match.group(2)
                in_fence = True
                fence_char = marker[0]
                fence_len = len(marker)
                output.append(line.rstrip())
                index += 1
                continue
        else:
            output.append(line.rstrip())
            if _is_closing_fence(line, fence_char, fence_len):
                in_fence = False
            index += 1
            continue

        if _looks_like_table_line(line):
            table_lines: list[str] = []
            while index < len(lines) and _looks_like_table_line(lines[index]):
                table_lines.append(lines[index])
                index += 1
            output.extend(_normalize_table_lines(table_lines))
            continue

        output.append(line.rstrip())
        index += 1

    return "\n".join(output)


def _looks_like_table_line(line: str) -> bool:
    stripped = line.strip()
    return stripped.startswith("|") and stripped.count("|") >= 2


def _is_table_separator_line(line: str) -> bool:
    return bool(re.match(r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)+\|?\s*$", line))


def _split_table_cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def _normalize_table_cell(cell: str) -> str:
    cell = re.sub(r"\s+", " ", cell or "").strip()
    return cell.replace("|", "\\|")


def _normalize_table_lines(table_lines: list[str]) -> list[str]:
    if not table_lines:
        return []
    rows = [_split_table_cells(line) for line in table_lines]
    has_separator = len(table_lines) > 1 and _is_table_separator_line(table_lines[1])
    if has_separator:
        data_rows = [rows[0]] + rows[2:]
    else:
        data_rows = rows
    if not data_rows:
        return []
    width = max(1, max(len(row) for row in data_rows))
    normalized_rows = [
        [_normalize_table_cell(cell) for cell in row] + [""] * (width - len(row))
        for row in data_rows
    ]
    rendered = [
        "| " + " | ".join(normalized_rows[0]) + " |",
        "| " + " | ".join("---" for _ in range(width)) + " |",
    ]
    for row in normalized_rows[1:]:
        rendered.append("| " + " | ".join(row) + " |")
    return rendered


def _repair_heading_line(line: str, heading_counters: dict[int, int]) -> str | None:
    match = _HEADING_LINE_RE.match(line)
    if not match:
        return line

    indent, hashes, raw_title = match.groups()
    title = (raw_title or "").strip()
    if not title:
        return None

    title = re.sub(r"^[\s#]+", "", title).strip()
    title = re.sub(r"^[\-–—:：.。·、]+", "", title).strip()
    title = re.sub(r"\s+", " ", title)

    placeholder_only = _looks_like_placeholder_text(title)
    title_without_placeholders = _strip_inline_placeholders(title).strip()
    title_without_placeholders = re.sub(
        r"^[\d一二三四五六七八九十]+[.、\s-]*$", "", title_without_placeholders
    )

    if placeholder_only or not title_without_placeholders:
        level = len(hashes)
        heading_counters[level] = heading_counters.get(level, 0) + 1
        if level == 1:
            fallback = "学习笔记"
        elif level == 2:
            fallback = _fallback_section_heading(heading_counters[level])
        else:
            fallback = f"知识点 {heading_counters[level]}"
        return f"{indent}{hashes} {fallback}"

    cleaned_title = title_without_placeholders
    cleaned_title = re.sub(r"\s{2,}", " ", cleaned_title).strip()
    return f"{indent}{hashes} {cleaned_title}"


def _looks_like_placeholder_text(text: str) -> bool:
    stripped = (text or "").strip()
    if not stripped:
        return True
    if _PURE_PLACEHOLDER_RE.fullmatch(stripped):
        return True
    placeholders = _PLACEHOLDER_RE.findall(stripped)
    if placeholders and not _PLACEHOLDER_RE.sub("", stripped).strip(
        " .。:：-—、0123456789"
    ):
        return True
    if "[" in stripped and "]" in stripped:
        return any(word in stripped for word in _PLACEHOLDER_WORDS)
    return bool(re.fullmatch(r"(?:待补充|待填写|填写.*|替换.*|如适用)", stripped))


def _fallback_section_heading(index: int) -> str:
    fallbacks = {
        1: "内容概述",
        2: "核心知识点",
        3: "知识点关系",
        4: "实践要点",
        5: "总结",
    }
    return fallbacks.get(index, f"补充说明 {index}")


def _line_is_only_placeholder(line: str) -> bool:
    stripped = line.strip()
    if not stripped:
        return False
    if _PURE_PLACEHOLDER_RE.fullmatch(stripped):
        return True
    if re.fullmatch(r"\(?\[.+?\]\)?", stripped):
        return _looks_like_placeholder_text(stripped)
    return False


def _strip_inline_placeholders(line: str) -> str:
    def replace(match: re.Match[str]) -> str:
        value = match.group(0)
        return "" if _looks_like_placeholder_text(value) else value

    cleaned = _PLACEHOLDER_RE.sub(replace, line)
    cleaned = re.sub(r"\s+([，。；：,.])", r"\1", cleaned)
    cleaned = re.sub(r"([：:])\s*$", r"\1", cleaned)
    return cleaned.rstrip()


def _bold_section_label(line: str) -> str:
    match = _SECTION_LABEL_RE.match(line)
    if not match:
        return line
    indent, label, rest = match.groups()
    label_text = f"{indent}**{label}：**"
    return f"{label_text} {rest.strip()}".rstrip()


def _split_label_line_before_list(line: str) -> str:
    return re.sub(
        r"^(\s*\*\*[^*]+[：:]\*\*)\s+((?:\d+[.、]|[-*+])\s+)",
        r"\1\n\2",
        line,
    )


def _bold_list_item_label(line: str) -> str:
    match = re.match(
        r"^(\s*(?:\d+[.、]\s+|[-*+]\s+)(?:[✅❌⚡]\s*)?)(?!\*\*)([^：:\n]{1,28}[：:])\s*(.*)$",
        line,
    )
    if not match:
        return line
    prefix, label, rest = match.groups()
    label_body = label.rstrip("：:")
    if not re.search(r"[\u4e00-\u9fff]|^[QA]$", label_body, flags=re.IGNORECASE):
        return line
    return f"{prefix}**{label_body}：** {rest.strip()}".rstrip()


def _previous_nonblank(lines: list[str]) -> str:
    for line in reversed(lines):
        if line.strip():
            return line.strip()
    return ""


def _needs_blank_before(stripped: str, previous: str) -> bool:
    if _HEADING_RE.match(stripped):
        return not _HEADING_RE.match(previous)
    if re.match(r"^\*\*[^*]+[：:]\*\*", stripped):
        return not _HEADING_RE.match(previous)
    if _LIST_LINE_RE.match(stripped):
        return not _LIST_LINE_RE.match(previous)
    if stripped.startswith("|") and "|" in stripped[1:]:
        return not previous.startswith("|")
    return False
