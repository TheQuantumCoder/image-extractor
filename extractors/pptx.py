import zipfile
from pathlib import Path
from typing import Callable

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from extractors.common import ExtractedImage, save_media_bytes, sha256_bytes

R_EMBED = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed"
A_BLIP = "{http://schemas.openxmlformats.org/drawingml/2006/main}blip"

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


def _iter_shapes_recursive(shapes):
    for shape in shapes:
        yield shape
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from _iter_shapes_recursive(shape.shapes)


def _extract_shape_blobs(shape, slide_part) -> list[tuple[bytes, str]]:
    blobs: list[tuple[bytes, str]] = []
    if shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
        try:
            img = shape.image
            blobs.append((img.blob, img.ext))
            return blobs
        except Exception:
            pass

    # Catch-all for picture fills / blips inside other shapes
    for blip in shape._element.iter(A_BLIP):
        rid = blip.get(R_EMBED)
        if not rid:
            continue
        try:
            part = slide_part.related_part(rid)
            ext = Path(str(part.partname)).suffix.lstrip(".") or getattr(
                part, "ext", "bin"
            )
            blobs.append((part.blob, ext))
        except Exception:
            continue
    return blobs


def extract_pptx_images(
    pptx_path: Path,
    output_dir: Path,
    log_fn: Callable[[str], None] = print,
    progress_fn: Callable[[int, int], None] | None = None,
    on_image_fn: Callable[[ExtractedImage], None] | None = None,
) -> list[ExtractedImage]:
    """Extract all unique embedded images from a PPTX presentation by slide."""
    output_dir.mkdir(parents=True, exist_ok=True)
    saved_files: list[ExtractedImage] = []
    seen_hashes: set[str] = set()

    prs = Presentation(str(pptx_path))
    total_slides = len(prs.slides)

    for slide_idx, slide in enumerate(prs.slides, start=1):
        if progress_fn:
            progress_fn(slide_idx, max(total_slides, 1))

        slide_img_idx = 0
        for shape in _iter_shapes_recursive(slide.shapes):
            for blob, raw_ext in _extract_shape_blobs(shape, slide.part):
                digest = sha256_bytes(blob)
                if digest in seen_hashes:
                    continue
                seen_hashes.add(digest)

                slide_img_idx += 1
                out_base = output_dir / f"slide_{slide_idx:02d}_img_{slide_img_idx:02d}"
                record = save_media_bytes(
                    blob, raw_ext, out_base, page=slide_idx, log_fn=log_fn
                )
                if record is not None:
                    saved_files.append(record)
                    if on_image_fn:
                        on_image_fn(record)

    # Catch-all for slide master / layout / unreferenced media in ppt/media/
    master_idx = 0
    with zipfile.ZipFile(pptx_path, "r") as zf:
        for member in sorted(zf.namelist()):
            if (
                not member.startswith("ppt/media/")
                or Path(member).suffix.lower() not in IMAGE_EXTENSIONS
            ):
                continue
            raw_bytes = zf.read(member)
            digest = sha256_bytes(raw_bytes)
            if digest in seen_hashes:
                continue
            seen_hashes.add(digest)

            master_idx += 1
            raw_ext = Path(member).suffix.lstrip(".") or "bin"
            out_base = output_dir / f"master_img_{master_idx:02d}"
            record = save_media_bytes(
                raw_bytes, raw_ext, out_base, page=0, log_fn=log_fn
            )
            if record is not None:
                saved_files.append(record)
                if on_image_fn:
                    on_image_fn(record)

    return saved_files
