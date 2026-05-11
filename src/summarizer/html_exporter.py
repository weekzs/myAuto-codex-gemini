"""
Markdown and HTML export helpers for locally saved learning notes.

Both formats are rendered from a structured NoteDocument. HTML no longer relies
on Markdown conversion output, which keeps layout stable even when the AI emits
rough Markdown-like text.
"""

from __future__ import annotations

import html
import re
from pathlib import Path
from typing import Dict, List

from src.summarizer.note_document import (
    NoteBlock,
    NoteDocument,
    build_note_document,
    render_document_markdown,
    render_inline_html,
)


VALID_OUTPUT_FORMATS = {"markdown", "html", "both"}


def normalize_output_format(value: str) -> str:
    """Normalize persisted output format settings."""
    value = (value or "").strip().lower()
    if value in VALID_OUTPUT_FORMATS:
        return value
    return "both"


def render_note_html(markdown_text: str, title: str = "学习笔记") -> str:
    """Render loose Markdown-like note content to standalone local HTML."""
    document = build_note_document(markdown_text or "", title=title)
    return render_note_html_document(document)


def render_note_html_document(document: NoteDocument) -> str:
    """Render a structured note document to standalone local HTML."""
    document = _normalize_document_for_html(document)
    body_html, toc_items = _render_body_html(document)
    toc_html = _render_toc(toc_items)
    knowledge_map = _render_knowledge_map(toc_items)
    stats_html = _render_note_stats(document)
    escaped_title = html.escape(document.title or "学习笔记")

    return f"""<!doctype html>
<html lang="zh-CN" data-theme="light">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{escaped_title}</title>
  <style>
{_NOTE_CSS}
  </style>
</head>
<body id="top">
  <div class="read-progress" aria-hidden="true"><span id="read-progress-fill"></span></div>
  <div class="shell">
    <article class="note">
      <header class="note-cover">
        <p class="note-kicker">学习笔记</p>
        <h1>{escaped_title}</h1>
        {stats_html}
      </header>
      {knowledge_map}
      <main class="note-content">
        {body_html or '<p class="empty-note">暂无笔记内容</p>'}
      </main>
    </article>
    <aside class="toolbar">
      <section class="panel">
        <p class="panel-title">阅读</p>
        <div class="actions">
          <button type="button" id="theme-toggle">暗色</button>
          <a class="top-link" href="#top" id="back-top">顶部</a>
        </div>
      </section>
      <nav class="panel toc" aria-label="目录">
        <p class="panel-title">目录</p>
        {toc_html or '<p class="empty-toc">暂无标题目录</p>'}
      </nav>
    </aside>
  </div>
  <div class="image-lightbox" id="image-lightbox" hidden>
    <div class="image-lightbox-inner">
      <button type="button" id="lightbox-close">关闭</button>
      <img alt="" id="lightbox-image">
    </div>
  </div>
  <script>
{_NOTE_JS}
  </script>
</body>
</html>
"""


def write_note_outputs(
    markdown_text: str,
    markdown_path: Path,
    output_format: str,
    title: str = "",
) -> Dict[str, object]:
    """Write the selected note output format(s) and return saved paths."""
    output_format = normalize_output_format(output_format)
    markdown_path = Path(markdown_path)
    html_path = markdown_path.with_suffix(".html")
    markdown_path.parent.mkdir(parents=True, exist_ok=True)

    document = build_note_document(
        markdown_text or "", title=title or markdown_path.stem
    )
    canonical_markdown = render_document_markdown(document)

    output_paths: List[Path] = []
    if output_format in ("markdown", "both"):
        markdown_path.write_text(canonical_markdown, encoding="utf-8")
        output_paths.append(markdown_path)

    if output_format in ("html", "both"):
        html_path.write_text(render_note_html_document(document), encoding="utf-8")
        output_paths.append(html_path)

    return {
        "primary_path": output_paths[0] if output_paths else None,
        "output_paths": output_paths,
        "markdown_path": markdown_path,
        "html_path": html_path,
    }


def _render_body_html(document: NoteDocument) -> tuple[str, list[dict]]:
    html_parts: list[str] = []
    toc_items: list[dict] = []
    used_ids: set[str] = set()
    section_open = False

    for block in document.blocks:
        if block.kind == "heading":
            level = max(2, min(6, block.level or 2))
            heading_id = _unique_slug(block.text, used_ids)
            if level == 2:
                if section_open:
                    html_parts.append("</section>")
                classes = ["note-section"]
                if re.search(r"核心|知识", block.text):
                    classes.append("section-core")
                if re.search(r"总结|结语|收尾", block.text):
                    classes.append("section-summary")
                html_parts.append(f'<section class="{" ".join(classes)}">')
                section_open = True
            toc_items.append({"level": level, "title": block.text, "id": heading_id})
            html_parts.append(
                f'<h{level} id="{heading_id}">{html.escape(block.text)}</h{level}>'
            )
            continue

        html_parts.append(_render_block_html(block))

    if section_open:
        html_parts.append("</section>")
    return "\n".join(part for part in html_parts if part), toc_items


def _render_block_html(block: NoteBlock) -> str:
    if block.kind == "paragraph":
        return _render_paragraph(block.text)
    if block.kind == "quote":
        quote = (block.text or "").strip()
        return f"<blockquote>{render_inline_html(quote)}</blockquote>" if quote else ""
    if block.kind == "list":
        items_list = [item for item in block.items if str(item or "").strip()]
        if not items_list:
            return ""
        tag = "ol" if block.ordered else "ul"
        class_attr = (
            ' class="ordered-steps"' if block.ordered and len(items_list) >= 2 else ""
        )
        items = "\n".join(f"<li>{render_inline_html(item)}</li>" for item in items_list)
        return f"<{tag}{class_attr}>\n{items}\n</{tag}>"
    if block.kind == "code":
        language = html.escape(block.language or "text")
        code = html.escape(block.text or "")
        return (
            '<pre class="code-block">'
            f'<code class="language-{language}">{code}</code>'
            "</pre>"
        )
    if block.kind == "table":
        return _render_table(block.rows)
    if block.kind == "image":
        alt = html.escape(block.alt or "图片", quote=True)
        src = _safe_html_url(block.src)
        if not src:
            return ""
        return f'<figure><img src="{src}" alt="{alt}" loading="lazy"><figcaption>{alt}</figcaption></figure>'
    if block.kind == "hr":
        return "<hr>"
    return ""


def _render_paragraph(text: str) -> str:
    text = (text or "").strip()
    if not text:
        return ""
    callout = re.match(r"^\*\*([^*：:]{1,24}[：:])\*\*\s*(.*)$", text or "")
    if not callout:
        return f"<p>{render_inline_html(text)}</p>"

    label = callout.group(1).rstrip("：:")
    body = callout.group(2).strip()
    callout_class = {
        "目标": "callout-goal",
        "前提条件": "callout-goal",
        "操作步骤": "callout-steps",
        "关键设置": "callout-steps",
        "测试维度": "callout-steps",
        "判断依据": "callout-insight",
        "核心结论": "callout-insight",
        "优势": "callout-insight",
        "短板": "callout-check",
        "优缺点": "callout-insight",
        "能力边界": "callout-check",
        "选型建议": "callout-insight",
        "排错方式": "callout-question",
        "失败原因": "callout-question",
        "解决思路": "callout-steps",
        "结果检查": "callout-check",
        "常见问题": "callout-question",
        "注意事项": "callout-check",
        "核心收获": "callout-insight",
        "案例说明": "callout-info",
        "落地建议": "callout-insight",
    }.get(label, "callout-info")
    return (
        f'<div class="field-callout {callout_class}">'
        f"<strong>{html.escape(label)}：</strong>"
        f"<p>{render_inline_html(body)}</p>"
        "</div>"
    )


def _render_table(rows: list[list[str]]) -> str:
    if not rows:
        return ""
    width = max(1, max(len(row) for row in rows))
    normalized_rows = [row + [""] * (width - len(row)) for row in rows]
    header = normalized_rows[0]
    body_rows = normalized_rows[1:]
    if not any(str(cell or "").strip() for row in normalized_rows for cell in row):
        return ""
    header_html = "".join(f"<th>{render_inline_html(cell)}</th>" for cell in header)
    body_html = "\n".join(
        "<tr>"
        + "".join(f"<td>{render_inline_html(cell)}</td>" for cell in row)
        + "</tr>"
        for row in body_rows
    )
    return (
        '<div class="table-wrap"><table>'
        f"<thead><tr>{header_html}</tr></thead>"
        f"<tbody>{body_html}</tbody>"
        "</table></div>"
    )


def _normalize_document_for_html(document: NoteDocument) -> NoteDocument:
    title = (document.title or "学习笔记").strip() or "学习笔记"
    blocks: list[NoteBlock] = []
    for block in document.blocks or []:
        if (
            block.kind in {"paragraph", "quote", "heading"}
            and not (block.text or "").strip()
        ):
            continue
        if block.kind == "list":
            items = [
                str(item or "").strip()
                for item in block.items
                if str(item or "").strip()
            ]
            if not items:
                continue
            blocks.append(NoteBlock(kind="list", ordered=block.ordered, items=items))
            continue
        if block.kind == "table":
            rows = _normalize_table_rows(block.rows)
            if rows:
                blocks.append(NoteBlock(kind="table", rows=rows))
            continue
        if block.kind == "image":
            src = _safe_html_url(block.src)
            if src:
                blocks.append(NoteBlock(kind="image", alt=block.alt or "图片", src=src))
            continue
        blocks.append(block)
    return NoteDocument(title=title, blocks=blocks)


def _normalize_table_rows(rows: list[list[str]]) -> list[list[str]]:
    if not rows:
        return []
    width = max(1, max(len(row) for row in rows))
    normalized = [
        [str(cell or "").strip() for cell in row] + [""] * (width - len(row))
        for row in rows
    ]
    return normalized if any(cell for row in normalized for cell in row) else []


def _safe_html_url(url: str) -> str:
    raw = (url or "").strip().replace("\\", "/")
    if not raw or re.match(r"(?i)^javascript:", raw):
        return ""
    raw = re.sub(r"[\x00-\x1f\x7f]", "", raw)
    return html.escape(raw, quote=True)


def _render_toc(toc_items: list[dict]) -> str:
    if not toc_items:
        return ""
    items = []
    for item in toc_items:
        indent = max(0, int(item["level"]) - 2)
        items.append(
            f'<li class="toc-level-{indent}"><a href="#{item["id"]}">'
            f"{html.escape(item['title'])}</a></li>"
        )
    return '<ul class="toc-list">\n' + "\n".join(items) + "\n</ul>"


def _render_knowledge_map(toc_items: list[dict]) -> str:
    headings = [item for item in toc_items if int(item["level"]) <= 3][:8]
    if len(headings) < 2:
        return '<section class="note-visual" id="knowledge-map" aria-label="知识路径" hidden></section>'
    cards = []
    for index, item in enumerate(headings):
        next_item = headings[index + 1] if index + 1 < len(headings) else None
        relation = f"接下来：{next_item['title'][:18]}" if next_item else "收束本节要点"
        cards.append(
            '<article class="flow-node">'
            f"<h3>{html.escape(item['title'])}</h3>"
            f"<p>{html.escape(relation)}</p>"
            "</article>"
        )
    return (
        '<section class="note-visual" id="knowledge-map" aria-label="知识路径">'
        '<div class="visual-header"><strong>知识路径</strong>'
        "<span>按阅读顺序串联核心内容</span></div>"
        '<div class="knowledge-flow">' + "".join(cards) + "</div></section>"
    )


def _render_note_stats(document: NoteDocument) -> str:
    section_count = sum(
        1 for block in document.blocks if block.kind == "heading" and block.level == 2
    )
    point_count = sum(
        1 for block in document.blocks if block.kind == "heading" and block.level >= 3
    )
    code_count = sum(1 for block in document.blocks if block.kind == "code")
    image_count = sum(1 for block in document.blocks if block.kind == "image")
    table_count = sum(1 for block in document.blocks if block.kind == "table")

    items = [("章节", section_count), ("知识点", point_count)]
    if code_count:
        items.append(("代码块", code_count))
    if image_count:
        items.append(("图片", image_count))
    if table_count:
        items.append(("表格", table_count))

    rendered = "".join(
        f"<span><strong>{count}</strong>{html.escape(label)}</span>"
        for label, count in items
    )
    return f'<div class="note-stats" aria-label="知识概览">{rendered}</div>'


def _unique_slug(text: str, used_ids: set[str]) -> str:
    base = re.sub(r"[`*~\[\](){}<>]", "", (text or "").strip().lower())
    base = re.sub(r"\s+", "-", base)
    base = re.sub(r"[^\w\-\u4e00-\u9fff]", "", base)
    base = base.strip("-") or "section"
    slug = base
    counter = 2
    while slug in used_ids:
        slug = f"{base}-{counter}"
        counter += 1
    used_ids.add(slug)
    return slug


_NOTE_CSS = """
    :root {
      color-scheme: light;
      --bg: #f3f5f8;
      --paper: #ffffff;
      --paper-soft: #f8fafc;
      --text: #1f2933;
      --muted: #64748b;
      --border: #d7dee8;
      --accent: #2563eb;
      --accent-soft: #e9f1ff;
      --green: #0f8f67;
      --green-soft: #e7f7f0;
      --amber: #b7791f;
      --amber-soft: #fff5db;
      --rose: #c2415d;
      --rose-soft: #fff0f3;
      --code-bg: #111827;
      --code-text: #eef2ff;
      --shadow: 0 18px 48px rgba(31, 41, 51, 0.08);
    }
    html[data-theme="dark"] {
      color-scheme: dark;
      --bg: #11161d;
      --paper: #18202a;
      --paper-soft: #202a36;
      --text: #eef2f7;
      --muted: #aeb8c6;
      --border: #314052;
      --accent: #8db3ff;
      --accent-soft: #1e2d46;
      --green: #74d6ac;
      --green-soft: #153526;
      --amber: #f2c56b;
      --amber-soft: #3b2b12;
      --rose: #ff9db0;
      --rose-soft: #3a1f28;
      --code-bg: #0b1017;
      --code-text: #eef2ff;
      --shadow: 0 18px 48px rgba(0, 0, 0, 0.3);
    }
    * { box-sizing: border-box; }
    html { scroll-behavior: smooth; }
    body {
      margin: 0;
      background: var(--bg);
      color: var(--text);
      font: 16px/1.85 "Microsoft YaHei UI", "PingFang SC", "Segoe UI", Arial, sans-serif;
      transition: background-color 160ms ease, color 160ms ease;
    }
    .read-progress {
      position: fixed;
      top: 0;
      left: 0;
      right: 0;
      height: 4px;
      z-index: 20;
      background: transparent;
    }
    .read-progress span {
      display: block;
      width: 0;
      height: 100%;
      background: linear-gradient(90deg, var(--green), var(--accent), var(--amber));
      transition: width 80ms linear;
    }
    .shell {
      display: grid;
      grid-template-columns: minmax(0, 1fr) 292px;
      gap: 24px;
      max-width: 1280px;
      margin: 0 auto;
      padding: 28px 22px 56px;
    }
    .note {
      min-width: 0;
      background: var(--paper);
      border: 1px solid var(--border);
      border-radius: 8px;
      box-shadow: var(--shadow);
      overflow: hidden;
    }
    .note-cover {
      padding: 34px 38px 26px;
      border-bottom: 1px solid var(--border);
      background:
        linear-gradient(135deg, rgba(37, 99, 235, 0.10), transparent 44%),
        linear-gradient(315deg, rgba(15, 143, 103, 0.10), transparent 42%),
        var(--paper);
    }
    .note-kicker {
      margin: 0 0 8px;
      color: var(--accent);
      font-size: 13px;
      font-weight: 700;
      letter-spacing: 0;
    }
    .note-cover h1 {
      margin: 0;
      font-size: 2.15rem;
      line-height: 1.28;
      letter-spacing: 0;
    }
    .note-stats {
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      margin-top: 18px;
    }
    .note-stats span {
      border: 1px solid var(--border);
      border-radius: 999px;
      background: rgba(255, 255, 255, 0.58);
      color: var(--muted);
      font-size: 13px;
      padding: 5px 10px;
    }
    html[data-theme="dark"] .note-stats span {
      background: rgba(255, 255, 255, 0.05);
    }
    .note-stats strong {
      color: var(--text);
      margin-right: 4px;
    }
    .note-visual {
      margin: 0;
      padding: 22px 38px;
      border-bottom: 1px solid var(--border);
      background: var(--paper-soft);
    }
    .note-visual[hidden] { display: none; }
    .visual-header {
      display: flex;
      justify-content: space-between;
      gap: 12px;
      align-items: center;
      margin-bottom: 14px;
      color: var(--muted);
      font-size: 13px;
    }
    .visual-header strong {
      color: var(--text);
      font-size: 15px;
    }
    .knowledge-flow {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
      gap: 10px;
      counter-reset: flow;
    }
    .flow-node {
      min-height: 92px;
      border: 1px solid var(--border);
      border-radius: 8px;
      background: var(--paper);
      padding: 13px 13px 12px;
      box-shadow: 0 10px 24px rgba(31, 41, 51, 0.06);
    }
    .flow-node::before {
      counter-increment: flow;
      content: counter(flow);
      display: inline-flex;
      align-items: center;
      justify-content: center;
      width: 24px;
      height: 24px;
      border-radius: 999px;
      background: var(--accent-soft);
      color: var(--accent);
      font-size: 12px;
      font-weight: 700;
      margin-bottom: 8px;
    }
    .flow-node h3 {
      margin: 0;
      padding: 0;
      border: 0;
      background: transparent;
      font-size: 0.98rem;
      line-height: 1.45;
    }
    .flow-node p {
      margin: 6px 0 0;
      color: var(--muted);
      font-size: 13px;
      line-height: 1.5;
    }
    .note-content {
      padding: 34px 42px 44px;
    }
    .toolbar {
      position: sticky;
      top: 22px;
      align-self: start;
      display: grid;
      gap: 12px;
      max-height: calc(100vh - 44px);
      overflow: auto;
      scrollbar-width: thin;
    }
    .panel {
      background: var(--paper);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 15px;
      box-shadow: var(--shadow);
      transition: border-color 140ms ease, background-color 140ms ease, box-shadow 140ms ease;
    }
    .panel-title {
      margin: 0 0 10px;
      color: var(--muted);
      font-size: 13px;
      font-weight: 700;
      letter-spacing: 0;
    }
    .actions {
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 8px;
    }
    button, .top-link {
      border: 1px solid var(--border);
      border-radius: 6px;
      background: var(--paper);
      color: var(--text);
      cursor: pointer;
      font: inherit;
      font-size: 13px;
      padding: 8px 10px;
      text-align: center;
      text-decoration: none;
      transition: border-color 120ms ease, background-color 120ms ease, color 120ms ease;
    }
    button:hover, .top-link:hover {
      border-color: var(--accent);
      color: var(--accent);
      background: var(--accent-soft);
    }
    .toc-list {
      list-style: none;
      margin: 0;
      padding-left: 0;
    }
    .toc-list li { margin: 6px 0; }
    .toc-level-1 { padding-left: 14px; }
    .toc-level-2, .toc-level-3, .toc-level-4 { padding-left: 26px; }
    .toc a {
      color: var(--muted);
      text-decoration: none;
      font-size: 13px;
    }
    .toc a:hover, .toc a.active {
      color: var(--accent);
      font-weight: 700;
    }
    .empty-toc, .empty-note {
      color: var(--muted);
      font-size: 13px;
      margin: 0;
    }
    .note-content h2, .note-content h3, .note-content h4, .note-content h5 {
      line-height: 1.42;
      letter-spacing: 0;
      scroll-margin-top: 24px;
    }
    .note-content h2 {
      margin: 32px 0 16px;
      font-size: 1.45rem;
      display: flex;
      align-items: center;
      gap: 10px;
    }
    .note-content h2:first-child { margin-top: 0; }
    .note-content h2::before {
      content: "";
      width: 5px;
      height: 1.25em;
      border-radius: 99px;
      background: var(--accent);
      flex: 0 0 auto;
    }
    .note-content h3 {
      margin: 26px 0 12px;
      font-size: 1.14rem;
      padding: 12px 16px;
      border: 1px solid var(--border);
      border-left: 4px solid var(--green);
      border-radius: 8px;
      background: var(--paper-soft);
    }
    .note-content h4 {
      margin: 22px 0 10px;
      font-size: 1.02rem;
      color: var(--muted);
      font-weight: 600;
    }
    .note-content h5 {
      margin: 16px 0 8px;
      font-size: 0.95rem;
      color: var(--muted);
      font-weight: 600;
    }
    .note-section {
      border-top: 1px solid var(--border);
      padding-top: 28px;
      margin-top: 32px;
    }
    .note-section:first-child {
      border-top: 0;
      padding-top: 0;
      margin-top: 0;
    }
    .section-core h2::before { background: var(--green); }
    .section-summary h2::before { background: var(--amber); }
    p { margin: 1.15em 0; line-height: 1.9; }
    a { color: var(--accent); }
    ul, ol {
      padding-left: 1.6em;
      margin: 1.15em 0 1.3em;
    }
    li { margin: 0.55em 0; line-height: 1.85; }
    li > strong:first-child {
      color: var(--text);
    }
    ol.ordered-steps {
      list-style: none;
      padding-left: 0;
      counter-reset: step;
    }
    ol.ordered-steps > li {
      position: relative;
      margin: 12px 0;
      padding: 12px 14px 12px 48px;
      border: 1px solid var(--border);
      border-radius: 8px;
      background: var(--paper-soft);
    }
    ol.ordered-steps > li::before {
      counter-increment: step;
      content: counter(step);
      position: absolute;
      left: 14px;
      top: 14px;
      width: 22px;
      height: 22px;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      border-radius: 999px;
      background: var(--accent);
      color: #fff;
      font-size: 12px;
      font-weight: 700;
    }
    .field-callout {
      border: 1px solid var(--border);
      border-left: 4px solid var(--accent);
      border-radius: 8px;
      background: var(--paper-soft);
      margin: 16px 0;
      padding: 14px 16px;
    }
    .field-callout > strong:first-child {
      display: block;
      margin-bottom: 6px;
      font-size: 0.95em;
    }
    .field-callout p {
      margin: 0;
      line-height: 1.8;
    }
    .callout-goal { border-left-color: var(--green); background: var(--green-soft); }
    .callout-steps { border-left-color: var(--accent); background: var(--accent-soft); }
    .callout-check { border-left-color: var(--amber); background: var(--amber-soft); }
    .callout-question { border-left-color: var(--rose); background: var(--rose-soft); }
    .callout-insight { border-left-color: var(--green); background: var(--green-soft); }
    blockquote {
      margin: 1.2em 0;
      padding: 0.85em 1.1em;
      border-left: 4px solid var(--accent);
      background: var(--accent-soft);
      color: var(--text);
      border-radius: 0 8px 8px 0;
      font-size: 0.97em;
    }
    blockquote p { margin: 0.5em 0; }
    blockquote p:first-child { margin-top: 0; }
    blockquote p:last-child { margin-bottom: 0; }
    .table-wrap {
      overflow-x: auto;
      margin: 1.2em 0;
      border: 1px solid var(--border);
      border-radius: 8px;
    }
    table {
      width: 100%;
      border-collapse: collapse;
      font-size: 0.95em;
    }
    th, td {
      border-bottom: 1px solid var(--border);
      border-right: 1px solid var(--border);
      padding: 10px 13px;
      vertical-align: top;
      line-height: 1.7;
    }
    tr:last-child td { border-bottom: 0; }
    th:last-child, td:last-child { border-right: 0; }
    th { background: var(--accent-soft); text-align: left; }
    code {
      background: var(--paper-soft);
      border: 1px solid var(--border);
      border-radius: 4px;
      padding: 0.15em 0.4em;
      font-family: Consolas, "Cascadia Mono", "Fira Code", monospace;
      font-size: 0.9em;
      word-break: break-word;
    }
    pre {
      position: relative;
      overflow: auto;
      background: var(--code-bg);
      color: var(--code-text);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 20px 18px;
      margin: 1.2em 0;
      line-height: 1.7;
      font-size: 0.92em;
    }
    pre code {
      background: transparent;
      border: 0;
      color: inherit;
      padding: 0;
      word-break: normal;
    }
    .copy-code {
      position: absolute;
      top: 8px;
      right: 8px;
      opacity: 0;
      transition: opacity 120ms ease;
      background: rgba(255, 255, 255, 0.10);
      color: var(--code-text);
      border-color: rgba(255, 255, 255, 0.22);
    }
    pre:hover .copy-code { opacity: 1; }
    figure {
      margin: 16px 0;
    }
    img {
      max-width: 100%;
      height: auto;
      border-radius: 8px;
      border: 1px solid var(--border);
      box-shadow: 0 10px 26px rgba(31, 41, 51, 0.08);
      cursor: zoom-in;
      transition: transform 160ms ease, box-shadow 160ms ease;
    }
    img:hover {
      transform: translateY(-1px);
      box-shadow: 0 14px 32px rgba(31, 41, 51, 0.12);
    }
    figcaption {
      margin-top: 6px;
      color: var(--muted);
      font-size: 13px;
    }
    .image-lightbox {
      position: fixed;
      inset: 0;
      z-index: 30;
      display: grid;
      place-items: center;
      padding: 24px;
      background: rgba(7, 12, 18, 0.78);
    }
    .image-lightbox[hidden] { display: none; }
    .image-lightbox-inner {
      max-width: min(1100px, 96vw);
      max-height: 92vh;
      display: grid;
      gap: 10px;
    }
    .image-lightbox img {
      max-height: 82vh;
      width: auto;
      cursor: zoom-out;
      background: var(--paper);
      transform: none;
    }
    .image-lightbox button {
      justify-self: end;
      background: var(--paper);
    }
    hr {
      border: 0;
      border-top: 1px solid var(--border);
      margin: 28px 0;
    }
    @media (max-width: 980px) {
      .shell {
        grid-template-columns: 1fr;
        padding: 14px 10px 34px;
      }
      .toolbar {
        position: static;
        order: -1;
      }
      .note-cover {
        padding: 26px 18px 20px;
      }
      .note-cover h1 {
        font-size: 1.65rem;
      }
      .note-content {
        padding: 22px 16px 30px;
      }
      .note-content h3 {
        padding: 10px 12px;
      }
      .note-visual {
        padding: 18px 16px;
      }
      .actions { grid-template-columns: 1fr 1fr; }
      pre {
        padding: 14px 12px;
        font-size: 0.88em;
      }
      .field-callout {
        padding: 12px 12px;
      }
      .table-wrap {
        font-size: 0.93em;
      }
    }
    @media print {
      body { background: #fff; }
      .toolbar, .read-progress { display: none; }
      .shell { display: block; padding: 0; }
      .note { border: 0; box-shadow: none; }
      .note-cover { background: #fff; }
    }
"""


_NOTE_JS = """
    (function () {
      const root = document.documentElement;
      const themeButton = document.getElementById('theme-toggle');
      const savedTheme = localStorage.getItem('lingyi-note-theme') || 'light';
      function applyTheme(theme) {
        root.setAttribute('data-theme', theme);
        if (themeButton) themeButton.textContent = theme === 'dark' ? '亮色' : '暗色';
        localStorage.setItem('lingyi-note-theme', theme);
      }
      applyTheme(savedTheme);
      if (themeButton) {
        themeButton.addEventListener('click', function () {
          applyTheme(root.getAttribute('data-theme') === 'dark' ? 'light' : 'dark');
        });
      }

      const progressFill = document.getElementById('read-progress-fill');
      function updateProgress() {
        if (!progressFill) return;
        const max = Math.max(1, document.documentElement.scrollHeight - window.innerHeight);
        const ratio = Math.min(1, Math.max(0, window.scrollY / max));
        progressFill.style.width = (ratio * 100).toFixed(2) + '%';
      }
      window.addEventListener('scroll', updateProgress, { passive: true });
      window.addEventListener('resize', updateProgress);
      updateProgress();

      document.querySelectorAll('pre').forEach(function (pre) {
        const code = pre.querySelector('code');
        if (!code) return;
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'copy-code';
        button.textContent = '复制';
        button.addEventListener('click', async function () {
          try {
            if (navigator.clipboard && window.isSecureContext) {
              await navigator.clipboard.writeText(code.innerText);
            } else {
              const textarea = document.createElement('textarea');
              textarea.value = code.innerText;
              textarea.setAttribute('readonly', '');
              textarea.style.position = 'fixed';
              textarea.style.left = '-9999px';
              document.body.appendChild(textarea);
              textarea.select();
              document.execCommand('copy');
              document.body.removeChild(textarea);
            }
            button.textContent = '已复制';
            setTimeout(function () { button.textContent = '复制'; }, 1200);
          } catch (err) {
            button.textContent = '复制失败';
          }
        });
        pre.appendChild(button);
      });

      const lightbox = document.getElementById('image-lightbox');
      const lightboxImage = document.getElementById('lightbox-image');
      const lightboxClose = document.getElementById('lightbox-close');
      function closeLightbox() {
        if (!lightbox || !lightboxImage) return;
        lightbox.hidden = true;
        lightboxImage.removeAttribute('src');
        lightboxImage.alt = '';
      }
      document.querySelectorAll('.note-content img').forEach(function (image) {
        image.addEventListener('click', function () {
          if (!lightbox || !lightboxImage) return;
          lightboxImage.src = image.currentSrc || image.src;
          lightboxImage.alt = image.alt || '';
          lightbox.hidden = false;
        });
      });
      if (lightbox) {
        lightbox.addEventListener('click', function (event) {
          if (event.target === lightbox || event.target === lightboxImage) closeLightbox();
        });
      }
      if (lightboxClose) lightboxClose.addEventListener('click', closeLightbox);

      const tocLinks = Array.from(document.querySelectorAll('.toc a[href^="#"]'));
      if ('IntersectionObserver' in window && tocLinks.length) {
        const linkById = new Map(tocLinks.map(function (link) {
          return [decodeURIComponent(link.getAttribute('href').slice(1)), link];
        }));
        const observer = new IntersectionObserver(function (entries) {
          entries.forEach(function (entry) {
            if (!entry.isIntersecting) return;
            tocLinks.forEach(function (link) { link.classList.remove('active'); });
            const active = linkById.get(entry.target.id);
            if (active) active.classList.add('active');
          });
        }, { rootMargin: '-20% 0px -70% 0px', threshold: 0.01 });
        document.querySelectorAll('.note-content h2[id], .note-content h3[id]').forEach(function (heading) {
          observer.observe(heading);
        });
      }
    })();
"""
