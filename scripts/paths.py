import re
from pathlib import Path


def sanitize_component(value):
    cleaned = value.replace("/", "-")
    cleaned = re.sub(r'[:*?"<>|]', "", cleaned)
    cleaned = cleaned.replace("\\", "-")
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    cleaned = re.sub(r"-{2,}", "-", cleaned)
    return cleaned.strip(" .-") or "Untitled"


def unique_path(path, seen_paths):
    candidate = path
    index = 2
    while candidate in seen_paths:
        candidate = path.with_name(f"{path.stem}-{index}{path.suffix}")
        index += 1
    seen_paths.add(candidate)
    return candidate


def build_note_paths(root, note, seen_paths):
    folder_parts = [sanitize_component(note["account"])] + [
        sanitize_component(part) for part in note["folder_path"]
    ]
    folder_dir = Path(root, *folder_parts)
    note_name = sanitize_component(note["title"])
    md_path = unique_path(folder_dir / f"{note_name}.md", seen_paths)
    assets_dir = md_path.with_suffix("")
    assets_dir = assets_dir.with_name(f"{assets_dir.name}.assets")
    return md_path, assets_dir


def build_sidecar_paths(md_path):
    return {
        "metadata": md_path.with_suffix(".meta.json"),
        "raw_html": md_path.with_suffix(".source.html"),
    }
