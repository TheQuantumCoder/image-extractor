# PDF Image Extractor

A lightweight desktop application and CLI tool for extracting all unique embedded images from PDF files, built with [PyMuPDF](https://pymupdf.readthedocs.io/) and [pywebview](https://pywebview.flowrl.com/).

## Features

- **Lossless embedded image extraction** — Extracts original embedded image streams directly from PDFs without re-encoding.
- **Transparency (`smask`) compositing** — Automatically detects soft-mask transparency layers and composites them into RGBA PNGs.
- **Deduplication** — Skips duplicate `xref` references and standalone mask objects so each unique image is saved once.
- **Desktop GUI (`gui.py`)**:
  - Drag-and-drop one or multiple PDFs, or pick files via the file dialog
  - Optional custom output directory (defaults to a folder named after each PDF next to the source file)
  - Live progress indicator, extraction log, and thumbnail gallery (click any thumbnail to open the image)
- **Command-line interface (`extract_images.py`)** — Batch-extract images from one or more PDFs directly from the terminal.

## Requirements

- Python 3.10+
- Dependencies listed in `requirements.txt`:
  - `pymupdf>=1.24.0`
  - `pywebview>=5.0.0`
  - `pillow>=10.0.0`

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

Pass one or more PDF paths to `extract_images.py`:

```bash
python extract_images.py "path/to/document.pdf"
```

Extracted images are saved as `page_01_img_01.<ext>`, `page_01_img_02.<ext>`, etc., inside a folder named after the PDF file.

## Project Structure

```text
├── extract_images.py   # Core extraction logic & CLI entry point
├── gui.py              # pywebview desktop app & JS-Python bridge
├── run.bat             # Windows launcher (pythonw gui.py)
├── requirements.txt    # Python dependencies
└── ui/
    ├── index.html      # App layout
    ├── styles.css      # Styling
    └── app.js          # Frontend event & UI handling
```
