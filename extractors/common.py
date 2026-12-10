import hashlib
import io
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from PIL import Image


@dataclass(frozen=True)
class ExtractedImage:
    path: Path
    page: int
    width: int
    height: int
    ext: str
    size_bytes: int
    has_alpha: bool = False
    source_kind: str = "image"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def probe_image_dimensions(image_bytes: bytes) -> tuple[int, int, bool]:
    """Return (width, height, has_alpha) for raster image bytes."""
    try:
        with Image.open(io.BytesIO(image_bytes)) as img:
            has_alpha = img.mode in ("RGBA", "LA", "PA") or (
                img.mode == "P" and "transparency" in img.info
            )
            return img.width, img.height, has_alpha
    except Exception:
        return 0, 0, False


def convert_vector_to_png(
    image_bytes: bytes, ext: str
) -> tuple[bytes, int, int] | None:
    """Attempt to rasterize EMF/WMF vector bytes to RGBA PNG bytes."""
    if ext.lower().lstrip(".") not in ("emf", "wmf"):
        return None
    try:
        with Image.open(io.BytesIO(image_bytes)) as img:
            try:
                img.load(dpi=200)
            except TypeError:
                img.load()
            rgba = img.convert("RGBA")
            buf = io.BytesIO()
            rgba.save(buf, format="PNG")
            return buf.getvalue(), rgba.width, rgba.height
    except Exception:
        return None


def save_media_bytes(
    image_bytes: bytes,
    raw_ext: str,
    out_base: Path,
    page: int,
    log_fn: Callable[[str], None] = print,
) -> ExtractedImage | None:
    """Save raw media bytes (converting EMF/WMF to PNG when possible)."""
    ext = raw_ext.lower().lstrip(".") or "bin"
    source_kind = "image"

    if ext in ("emf", "wmf"):
        converted = convert_vector_to_png(image_bytes, ext)
        if converted is not None:
            png_bytes, width, height = converted
            out_file = out_base.with_suffix(".png")
            out_file.write_bytes(png_bytes)
            log_fn(
                f"Saved {out_file.name} ({width}x{height}, png, converted from {ext})"
            )
            return ExtractedImage(
                path=out_file,
                page=page,
                width=width,
                height=height,
                ext="png",
                size_bytes=len(png_bytes),
                has_alpha=True,
                source_kind="vector_converted",
            )
        log_fn(
            f"Vector {ext.upper()} conversion unavailable; saving raw {out_base.name}.{ext}"
        )

    out_file = out_base.with_suffix(f".{ext}")
    out_file.write_bytes(image_bytes)
    width, height, has_alpha = probe_image_dimensions(image_bytes)
    log_fn(f"Saved {out_file.name} ({width}x{height}, {ext})")
    return ExtractedImage(
        path=out_file,
        page=page,
        width=width,
        height=height,
        ext=ext,
        size_bytes=len(image_bytes),
        has_alpha=has_alpha,
        source_kind=source_kind,
    )
