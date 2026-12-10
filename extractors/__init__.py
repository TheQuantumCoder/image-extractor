from extractors.common import ExtractedImage
from extractors.docx import extract_docx_images
from extractors.pdf import extract_pdf_images
from extractors.pptx import extract_pptx_images
from extractors.word_shapes import extract_word_shapes

__all__ = [
    "ExtractedImage",
    "extract_pdf_images",
    "extract_docx_images",
    "extract_pptx_images",
    "extract_word_shapes",
]
