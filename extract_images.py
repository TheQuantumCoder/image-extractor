import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import pymupdf


DEFAULT_PDF = "Mountain Passes Practice Sheet by Sudarshan Gurjar .pdf"


@dataclass(frozen=True)
class ExtractedImage:
    path: Path
    page: int
    width: int
    height: int
    ext: str
    size_bytes: int
    has_alpha: bool = False


def _save_with_smask(
    doc: pymupdf.Document, xref: int, smask: int, out_base: Path
) -> tuple[Path, int, int, str, int]:
    """Composite an image xref with its transparency smask and save as PNG."""
    base_pix = pymupdf.Pixmap(doc, xref)
    mask_pix = pymupdf.Pixmap(doc, smask)
    try:
        if base_pix.colorspace and base_pix.colorspace.n > 3:
            rgb_pix = pymupdf.Pixmap(pymupdf.csRGB, base_pix)
            base_pix = None
            base_pix = rgb_pix
        if base_pix.alpha:
            base_pix = pymupdf.Pixmap(base_pix, 0)
        combined = pymupdf.Pixmap(base_pix, mask_pix)
        try:
            out_file = out_base.with_suffix(".png")
            out_file.write_bytes(combined.tobytes("png"))
            return (
                out_file,
                combined.width,
                combined.height,
                "png",
                out_file.stat().st_size,
            )
        finally:
            combined = None
    finally:
        base_pix = None
        mask_pix = None


def extract_images(
    pdf_path: Path,
    output_dir: Path,
    log_fn: Callable[[str], None] = print,
    progress_fn: Callable[[int, int], None] | None = None,
    on_image_fn: Callable[[ExtractedImage], None] | None = None,
) -> list[ExtractedImage]:
    """Extract all unique embedded images from a PDF into output_dir."""
    output_dir.mkdir(parents=True, exist_ok=True)
    seen_xrefs: set[int] = set()
    smask_xrefs: set[int] = set()
    saved_files: list[ExtractedImage] = []

    with pymupdf.open(pdf_path) as doc:
        total_pages = len(doc)

        for page in doc:
            for img_info in page.get_images(full=True):
                if img_info[1] > 0:
                    smask_xrefs.add(img_info[1])

        for page_index, page in enumerate(doc, start=1):
            if progress_fn:
                progress_fn(page_index, total_pages)

            images = page.get_images(full=True)
            for img_index, img_info in enumerate(images, start=1):
                xref = img_info[0]
                smask = img_info[1]

                if xref in seen_xrefs or xref in smask_xrefs:
                    continue
                seen_xrefs.add(xref)

                out_base = output_dir / f"page_{page_index:02d}_img_{img_index:02d}"

                try:
                    if smask > 0:
                        out_file, width, height, ext, size_bytes = _save_with_smask(
                            doc, xref, smask, out_base
                        )
                        has_alpha = True
                    else:
                        base_image = doc.extract_image(xref)
                        if not base_image:
                            log_fn(
                                f"Skipped unreadable image xref={xref} on page {page_index}"
                            )
                            continue
                        ext = base_image["ext"]
                        image_bytes = base_image["image"]
                        width = int(base_image.get("width", 0))
                        height = int(base_image.get("height", 0))
                        out_file = out_base.with_suffix(f".{ext}")
                        out_file.write_bytes(image_bytes)
                        size_bytes = len(image_bytes)
                        has_alpha = False
                except Exception as exc:
                    log_fn(
                        f"Skipped image xref={xref} on page {page_index}: {exc}"
                    )
                    continue

                record = ExtractedImage(
                    path=out_file,
                    page=page_index,
                    width=width,
                    height=height,
                    ext=ext,
                    size_bytes=size_bytes,
                    has_alpha=has_alpha,
                )
                saved_files.append(record)
                if on_image_fn:
                    on_image_fn(record)
                alpha_note = " +alpha" if has_alpha else ""
                log_fn(
                    f"Saved {out_file.name} ({width}x{height}, {ext}{alpha_note})"
                )

    return saved_files


def main() -> None:
    pdf_args = sys.argv[1:] if len(sys.argv) > 1 else [DEFAULT_PDF]
    exit_code = 0

    for pdf_arg in pdf_args:
        pdf_path = Path(pdf_arg)
        if not pdf_path.is_file():
            print(f"Error: PDF not found: {pdf_path}", file=sys.stderr)
            exit_code = 1
            continue

        output_dir = pdf_path.parent / pdf_path.stem.strip()
        saved = extract_images(pdf_path, output_dir)
        print(f"\nDone. Extracted {len(saved)} image(s) to '{output_dir}/'.")

    sys.exit(exit_code)


if __name__ == "__main__":
    main()
