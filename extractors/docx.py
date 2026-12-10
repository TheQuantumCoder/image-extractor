import posixpath
import zipfile
from pathlib import Path
from typing import Callable

from lxml import etree

from extractors.common import ExtractedImage, save_media_bytes, sha256_bytes

R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
REL_ATTRS = (f"{{{R_NS}}}embed", f"{{{R_NS}}}link", f"{{{R_NS}}}id")

IMAGE_EXTENSIONS = {
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".bmp",
    ".tif",
    ".tiff",
    ".webp",
    ".emf",
    ".wmf",
    ".svg",
}


def _rels_path_for(xml_member: str) -> str:
    parent, name = posixpath.split(xml_member)
    return posixpath.join(parent, "_rels", f"{name}.rels")


def _resolve_target(xml_member: str, target: str) -> str:
    parent = posixpath.dirname(xml_member)
    return posixpath.normpath(posixpath.join(parent, target)).lstrip("/")


def _load_rels(zf: zipfile.ZipFile, xml_member: str) -> dict[str, str]:
    rels_member = _rels_path_for(xml_member)
    if rels_member not in zf.namelist():
        return {}
    try:
        root = etree.fromstring(zf.read(rels_member))
    except Exception:
        return {}
    mapping: dict[str, str] = {}
    for rel in root:
        if rel.get("TargetMode") == "External":
            continue
        rid = rel.get("Id")
        target = rel.get("Target")
        if rid and target:
            mapping[rid] = _resolve_target(xml_member, target)
    return mapping


def _ordered_xml_parts(namelist: list[str]) -> list[str]:
    parts: list[str] = []
    if "word/document.xml" in namelist:
        parts.append("word/document.xml")
    for prefix in ("word/header", "word/footer"):
        parts.extend(
            sorted(
                name
                for name in namelist
                if name.startswith(prefix) and name.endswith(".xml")
            )
        )
    for extra in ("word/footnotes.xml", "word/endnotes.xml"):
        if extra in namelist:
            parts.append(extra)
    return parts


def extract_docx_images(
    docx_path: Path,
    output_dir: Path,
    log_fn: Callable[[str], None] = print,
    progress_fn: Callable[[int, int], None] | None = None,
    on_image_fn: Callable[[ExtractedImage], None] | None = None,
) -> list[ExtractedImage]:
    """Extract all unique embedded media images from a DOCX file."""
    output_dir.mkdir(parents=True, exist_ok=True)
    saved_files: list[ExtractedImage] = []
    seen_hashes: set[str] = set()
    ordered_targets: list[str] = []
    seen_targets: set[str] = set()

    with zipfile.ZipFile(docx_path, "r") as zf:
        namelist = zf.namelist()
        name_set = set(namelist)
        xml_parts = _ordered_xml_parts(namelist)

        for xml_member in xml_parts:
            rels = _load_rels(zf, xml_member)
            if not rels:
                continue
            try:
                root = etree.fromstring(zf.read(xml_member))
            except Exception:
                continue
            for elem in root.iter():
                for attr in REL_ATTRS:
                    rid = elem.get(attr)
                    if not rid:
                        continue
                    target = rels.get(rid)
                    if (
                        target
                        and target.startswith("word/media/")
                        and target in name_set
                        and target not in seen_targets
                    ):
                        seen_targets.add(target)
                        ordered_targets.append(target)

        # Catch-all for any unreferenced media files in word/media/
        for member in sorted(namelist):
            if (
                member.startswith("word/media/")
                and member not in seen_targets
                and Path(member).suffix.lower() in IMAGE_EXTENSIONS
            ):
                seen_targets.add(member)
                ordered_targets.append(member)

        total = len(ordered_targets)
        img_index = 0
        for idx, member in enumerate(ordered_targets, start=1):
            if progress_fn:
                progress_fn(idx, total)

            raw_bytes = zf.read(member)
            digest = sha256_bytes(raw_bytes)
            if digest in seen_hashes:
                continue
            seen_hashes.add(digest)

            img_index += 1
            raw_ext = Path(member).suffix.lstrip(".") or "bin"
            out_base = output_dir / f"doc_img_{img_index:02d}"
            record = save_media_bytes(
                raw_bytes, raw_ext, out_base, page=1, log_fn=log_fn
            )
            if record is not None:
                saved_files.append(record)
                if on_image_fn:
                    on_image_fn(record)

    return saved_files
