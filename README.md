# Document Image Extractor

A lightweight desktop application and CLI tool for extracting embedded images from **PDF**, **DOCX**, and **PPTX** files, plus rendering **Word shapes** to PNG images, built with [PyMuPDF](https://pymupdf.readthedocs.io/), [python-docx](https://python-docx.readthedocs.io/), [python-pptx](https://python-pptx.readthedocs.io/), and [pywebview](https://pywebview.flowrl.com/).

## Features

- **PDF extraction** — Lossless embedded image extraction with automatic soft-mask (`smask`) transparency compositing and `xref` deduplication.
- **DOCX extraction** — Extracts all unique embedded media images (`word/media/`) in document order, deduplicated by content hash.
- **PPTX extraction** — Extracts all unique embedded images (`ppt/media/`) ordered by slide (`slide_01_img_01.<ext>`), including images inside grouped shapes and slide masters.
- **Word shape-to-image extractor** — Renders DrawingML/VML shapes, text boxes, and grouped shapes in `.docx` files to transparent PNGs (`shape_01.png`, etc.) using Microsoft Word COM automation when installed, with a pure-Python Pillow renderer fallback.
- **EMF/WMF conversion** — Automatically converts embedded `.emf` and `.wmf` vector graphics to `.png` when supported.
- **Desktop GUI (`gui.py`)**:
  - Drag-and-drop or pick one or multiple `.pdf`, `.docx`, or `.pptx` files
  - Toggle Word shape-to-image rendering on/off
  - Optional custom output directory (defaults to a folder named after each file next to the source)
  - Live progress indicator, extraction log, and thumbnail gallery (click any card to open the file)
- **Command-line interface (`extract_images.py`)** — Batch-extract images from `.pdf`, `.docx`, and `.pptx` files from the terminal.

## Requirements

- Python 3.10+
- Dependencies listed in `requirements.txt`:
  - `pymupdf>=1.24.0`
  - `pywebview>=5.0.0`
  - `pillow>=10.0.0`
  - `python-docx>=1.1.0`
  - `python-pptx>=1.0.0`
  - `lxml>=5.0.0`

## Installation

```bash
git clone https://github.com/TheQuantumCoder/image-extractor.git
cd image-extractor
pip install -r requirements.txt
```

## Usage

### Desktop GUI

Run the GUI directly with Python:

```bash
python gui.py
```

On Windows, you can also double-click `run.bat` to launch the app without a console window (`pythonw gui.py`).

### Command Line

Pass one or more `.pdf`, `.docx`, or `.pptx` paths to `extract_images.py`:

```bash
python extract_images.py "path/to/document.pdf" "path/to/report.docx" "path/to/slides.pptx"
```

Optional flags for `.docx` files:
- `--no-shapes` — Skip rendering Word shapes to PNG.
- `--shapes-only` — Only render Word shapes to PNG.

## Project Structure

```text
├── extract_images.py       # Unified dispatcher & CLI entry point
├── gui.py                  # pywebview desktop app & JS-Python bridge
├── extractors/
│   ├── common.py           # Shared ExtractedImage model, hashing & EMF/WMF conversion
│   ├── pdf.py              # PDF image & smask extraction (PyMuPDF)
│   ├── docx.py             # DOCX embedded media extraction
│   ├── pptx.py             # PPTX slide & group image extraction
│   └── word_shapes.py      # Hybrid MS Word COM + pure-Python shape-to-PNG renderer
├── tests/
│   └── test_extractors.py  # Automated unit tests
├── run.bat                 # Windows launcher (pythonw gui.py)
├── requirements.txt        # Python dependencies
└── ui/
    ├── index.html          # App layout
    ├── styles.css          # Styling
    └── app.js              # Frontend event & UI handling
```

## Running Tests

```bash
python -m unittest discover -s tests -v
```

## License

Released under the [MIT License](LICENSE).
