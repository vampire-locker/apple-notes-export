import base64
import html
import re

from scripts.paths import unique_path

INLINE_IMAGE_RE = re.compile(
    r"<img[^>]*src=['\"]data:image/([a-zA-Z0-9.+-]+);base64,([^'\"]+)['\"][^>]*>",
    re.IGNORECASE,
)
TABLE_BLOCK_RE = re.compile(r"<table\b.*?</table>", re.IGNORECASE | re.DOTALL)
TABLE_ROW_RE = re.compile(r"<tr\b.*?</tr>", re.IGNORECASE | re.DOTALL)
TABLE_CELL_RE = re.compile(r"<(t[hd])\b.*?>(.*?)</\1>", re.IGNORECASE | re.DOTALL)


def html_to_markdown(body_html):
    body = body_html or ""
    preserved_tables = []

    def preserve_table(match):
        preserved_tables.append(convert_table_html_to_markdown(match.group(0)))
        return f"__NOTES_EXPORT_TABLE_{len(preserved_tables) - 1}__"

    body = TABLE_BLOCK_RE.sub(preserve_table, body)
    replacements = [
        ("<b>", "**"),
        ("</b>", "**"),
        ("<strong>", "**"),
        ("</strong>", "**"),
        ("<br>", "\n"),
        ("<br/>", "\n"),
        ("<br />", "\n"),
        ("<ul>", ""),
        ("</ul>", ""),
        ("<ol>", ""),
        ("</ol>", ""),
        ("<li>", "- "),
        ("</li>", "\n"),
        ("<div>", ""),
        ("</div>", "\n"),
        ("<p>", ""),
        ("</p>", "\n\n"),
    ]
    for old, new in replacements:
        body = body.replace(old, new)
    body = re.sub(r"<[^>]+>", "", body)
    for index, table_html in enumerate(preserved_tables):
        body = body.replace(f"__NOTES_EXPORT_TABLE_{index}__", table_html)
    body = html.unescape(body)
    body = re.sub(r"\n{3,}", "\n\n", body)
    return body.strip()


def html_fragment_to_text(fragment):
    body = fragment or ""
    replacements = [
        ("<b>", "**"),
        ("</b>", "**"),
        ("<strong>", "**"),
        ("</strong>", "**"),
        ("<br>", " "),
        ("<br/>", " "),
        ("<br />", " "),
        ("<div>", " "),
        ("</div>", " "),
        ("<p>", " "),
        ("</p>", " "),
    ]
    for old, new in replacements:
        body = body.replace(old, new)
    body = re.sub(r"<[^>]+>", "", body)
    body = html.unescape(body)
    body = re.sub(r"\s+", " ", body)
    return body.strip()


def convert_table_html_to_markdown(table_html):
    rows = []
    row_matches = TABLE_ROW_RE.findall(table_html or "")
    for row_html in row_matches:
        cells = []
        cell_kinds = []
        for cell_match in TABLE_CELL_RE.finditer(row_html):
            cell_kinds.append(cell_match.group(1).lower())
            cell_text = html_fragment_to_text(cell_match.group(2)).replace("|", r"\|")
            cells.append(cell_text)
        if cells:
            rows.append((cells, cell_kinds))

    if not rows:
        return table_html

    column_count = max(len(cells) for cells, _ in rows)
    normalized_rows = []
    for cells, cell_kinds in rows:
        padded_cells = cells + [""] * (column_count - len(cells))
        padded_kinds = cell_kinds + ["td"] * (column_count - len(cell_kinds))
        normalized_rows.append((padded_cells, padded_kinds))

    header_cells, header_kinds = normalized_rows[0]
    body_rows = normalized_rows[1:]
    if not any(kind == "th" for kind in header_kinds) and not body_rows:
        return table_html

    separator = ["---"] * column_count
    lines = [
        f"| {' | '.join(header_cells)} |",
        f"| {' | '.join(separator)} |",
    ]
    for cells, _ in body_rows:
        lines.append(f"| {' | '.join(cells)} |")
    return "\n".join(lines)


def render_note_markdown(note):
    parts = [html_to_markdown(note.get("body_html", ""))]
    for attachment in note.get("attachments", []):
        if attachment.get("is_image"):
            parts.append(f"![{attachment['filename']}]({attachment['relative_path']})")
        else:
            parts.append(f"[{attachment['filename']}]({attachment['relative_path']})")
    return "\n\n".join(part for part in parts if part).strip() + "\n"


def extract_inline_images(body_html, assets_dir, assets_dir_name, seen_paths):
    body = body_html or ""
    inline_index = 0
    extracted = 0

    def replace(match):
        nonlocal inline_index, extracted
        inline_index += 1
        image_type = match.group(1).lower().split("+", 1)[0]
        extension = "jpg" if image_type == "jpeg" else image_type
        filename = f"inline-image-{inline_index}.{extension}"
        assets_dir.mkdir(parents=True, exist_ok=True)
        asset_path = unique_path(assets_dir / filename, seen_paths)
        asset_path.write_bytes(base64.b64decode(match.group(2)))
        extracted += 1
        return f"![{asset_path.name}]({assets_dir_name}/{asset_path.name})"

    return INLINE_IMAGE_RE.sub(replace, body), extracted
