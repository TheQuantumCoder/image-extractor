import argparse
import sys
from pathlib import Path
from typing import Callable

from extractors import (
    ExtractedImage,
    extract_docx_images,
    extract_pdf_images,
    extract_pptx_images,
    extract_word_shapes,
)

DEFAULT_PDF = "Mountain Passes Practice Sheet by Sudarshan Gurjar .pdf"
SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".pptx"}


def extract_images(
    pdf_path: Path,
    output_dir: Path,
    log_fn: Callable[[str], None] = print,
    progress_fn: Callable[[int, int], None] | None = None,
    on_image_fn: Callable[[ExtractedImage], None] | None = None,
) -> list[ExtractedImage]:
    """Extract all unique embedded images from a PDF into output_dir."""
    return extract_pdf_images(
        pdf_path,
        output_dir,
        log_fn=log_fn,
        progress_fn=progress_fn,
        on_image_fn=on_image_fn,
    )


def extract_document_images(
    file_path: Path,
    output_dir: Path,
    *,
    extract_shapes: bool = True,
    shapes_only: bool = False,
    log_fn: Callable[[str], None] = print,
    progress_fn: Callable[[int, int], None] | None = None,
    on_image_fn: Callable[[ExtractedImage], None] | None = None,
) -> list[ExtractedImage]:
    """Extract images (and Word shapes when enabled) from PDF, DOCX, or PPTX."""
    suffix = file_path.suffix.lower()
    if suffix == ".pdf":
        return extract_pdf_images(
            file_path,
            output_dir,
            log_fn=log_fn,
            progress_fn=progress_fn,
            on_image_fn=on_image_fn,
        )
    if suffix == ".pptx":
        return extract_pptx_images(
            file_path,
            output_dir,
            log_fn=log_fn,
            progress_fn=progress_fn,
            on_image_fn=on_image_fn,
        )
    if suffix == ".docx":
        results: list[ExtractedImage] = []
        if not shapes_only:
            results.extend(
                extract_docx_images(
                    file_path,
                    output_dir,
                    log_fn=log_fn,
                    progress_fn=progress_fn,
                    on_image_fn=on_image_fn,
                )
            )
        if extract_shapes or shapes_only:
            results.extend(
                extract_word_shapes(
                    file_path,
                    output_dir,
                    log_fn=log_fn,
                    progress_fn=progress_fn,
                    on_image_fn=on_image_fn,
                )
            )
        return results

    raise ValueError(f"Unsupported file format: {file_path.suffix}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Extract embedded images from PDF, DOCX, and PPTX files, plus Word shapes to PNG."
    )
    parser.add_argument(
        "files",
        nargs="*",
        help="Paths to .pdf, .docx, or .pptx files (defaults to sample PDF).",
    )
    parser.add_argument(
        "--no-shapes",
        action="store_true",
        help="Skip rendering Word shapes to PNG for .docx files.",
    )
    parser.add_argument(
        "--shapes-only",
        action="store_true",
        help="Only render Word shapes to PNG for .docx files.",
    )
    args = parser.parse_args()

    doc_args = args.files if args.files else [DEFAULT_PDF]
    exit_code = 0

    for doc_arg in doc_args:
        doc_path = Path(doc_arg)
        if not doc_path.is_file():
            print(f"Error: File not found: {doc_path}", file=sys.stderr)
            exit_code = 1
            continue
        if doc_path.suffix.lower() not in SUPPORTED_EXTENSIONS:
            print(
                f"Error: Unsupported format '{doc_path.suffix}' for {doc_path}",
                file=sys.stderr,
            )
            exit_code = 1
            continue

        output_dir = doc_path.parent / doc_path.stem.strip()
        saved = extract_document_images(
            doc_path,
            output_dir,
            extract_shapes=not args.no_shapes,
            shapes_only=args.shapes_only,
        )
        print(f"\nDone. Extracted {len(saved)} image(s) to '{output_dir}/'.")

    sys.exit(exit_code)


if __name__ == "__main__":
    main()
