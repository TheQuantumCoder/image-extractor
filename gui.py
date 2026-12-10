import base64
import io
import json
import os
import threading
from pathlib import Path

import webview
from PIL import Image
from webview.dom import DOMEventHandler

from extract_images import (
    ExtractedImage,
    SUPPORTED_EXTENSIONS,
    extract_document_images,
)


UI_HTML = Path(__file__).resolve().parent / "ui" / "index.html"
THUMB_MAX_SIZE = (280, 210)


def _make_thumbnail_data_uri(image_path: Path) -> str | None:
    """Create a compact base64 thumbnail data URI for WebView display."""
    try:
        with Image.open(image_path) as img:
            img.thumbnail(THUMB_MAX_SIZE, Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            if img.mode in ("RGBA", "LA", "PA") or (
                img.mode == "P" and "transparency" in img.info
            ):
                img.save(buf, format="PNG")
                mime = "image/png"
            else:
                if img.mode != "RGB":
                    img = img.convert("RGB")
                img.save(buf, format="JPEG", quality=82)
                mime = "image/jpeg"
        encoded = base64.b64encode(buf.getvalue()).decode("ascii")
        return f"data:{mime};base64,{encoded}"
    except Exception:
        return None


def _unit_label_for(path: Path) -> str:
    ext = path.suffix.lower()
    if ext == ".pptx":
        return "Slide"
    if ext == ".docx":
        return "Item"
    return "Page"


class ExtractorApi:
    def __init__(self) -> None:
        self._window: webview.Window | None = None
        self._lock = threading.Lock()
        self._is_running = False

    def attach_window(self, window: webview.Window) -> None:
        self._window = window

    def _emit(self, fn_name: str, *args: object) -> None:
        if not self._window:
            return
        payload = ", ".join(json.dumps(arg) for arg in args)
        try:
            self._window.evaluate_js(f"window.appEvents.{fn_name}({payload})")
        except Exception:
            pass

    def select_files(self) -> list[str]:
        if not self._window:
            return []
        result = self._window.create_file_dialog(
            webview.FileDialog.OPEN,
            allow_multiple=True,
            file_types=(
                "Supported Documents (*.pdf;*.docx;*.pptx)",
                "PDF Files (*.pdf)",
                "Word Documents (*.docx)",
                "PowerPoint Presentations (*.pptx)",
            ),
        )
        return list(result) if result else []

    def select_pdfs(self) -> list[str]:
        return self.select_files()

    def select_output_dir(self, initial_dir: str | None = None) -> str | None:
        if not self._window:
            return None
        kwargs: dict[str, object] = {}
        if initial_dir and Path(initial_dir).is_dir():
            kwargs["directory"] = initial_dir
        result = self._window.create_file_dialog(
            webview.FileDialog.FOLDER, **kwargs
        )
        if result and len(result) > 0:
            return str(result[0])
        return None

    def open_file(self, target_path: str) -> None:
        path = Path(target_path)
        if path.exists():
            os.startfile(path)

    def start_extraction(
        self,
        file_paths: list[str],
        custom_output_dir: str | None = None,
        extract_shapes: bool = True,
    ) -> bool:
        valid_paths = [
            Path(p)
            for p in file_paths
            if Path(p).is_file()
            and Path(p).suffix.lower() in SUPPORTED_EXTENSIONS
        ]
        if not valid_paths:
            self._emit(
                "onError",
                "No valid PDF, DOCX, or PPTX files were provided.",
            )
            return False

        with self._lock:
            if self._is_running:
                return False
            self._is_running = True

        threading.Thread(
            target=self._run_batch,
            args=(
                valid_paths,
                Path(custom_output_dir) if custom_output_dir else None,
                bool(extract_shapes),
            ),
            daemon=True,
        ).start()
        return True

    def _run_batch(
        self,
        file_paths: list[Path],
        custom_output_dir: Path | None,
        extract_shapes: bool,
    ) -> None:
        total_extracted = 0
        last_output_dir: Path | None = None
        total_files = len(file_paths)

        try:
            for file_idx, doc_path in enumerate(file_paths, start=1):
                if custom_output_dir:
                    output_dir = (
                        custom_output_dir / doc_path.stem.strip()
                        if total_files > 1
                        else custom_output_dir
                    )
                else:
                    output_dir = doc_path.parent / doc_path.stem.strip()

                last_output_dir = output_dir
                unit_label = _unit_label_for(doc_path)
                self._emit("onLog", f"--- {doc_path.name} -> {output_dir}")

                def on_progress(
                    current: int,
                    total: int,
                    idx: int = file_idx,
                    label: str = unit_label,
                ) -> None:
                    self._emit(
                        "onProgress", current, total, idx, total_files, label
                    )

                def on_image(record: ExtractedImage) -> None:
                    thumb = _make_thumbnail_data_uri(record.path)
                    self._emit(
                        "onImage",
                        {
                            "name": record.path.name,
                            "path": str(record.path),
                            "page": record.page,
                            "width": record.width,
                            "height": record.height,
                            "ext": record.ext,
                            "size_bytes": record.size_bytes,
                            "source_kind": record.source_kind,
                            "thumb": thumb,
                        },
                    )

                saved = extract_document_images(
                    doc_path,
                    output_dir,
                    extract_shapes=extract_shapes,
                    log_fn=lambda msg: self._emit("onLog", msg),
                    progress_fn=on_progress,
                    on_image_fn=on_image,
                )
                total_extracted += len(saved)
                self._emit(
                    "onLog",
                    f"Completed {doc_path.name}: {len(saved)} image(s).\n",
                )

            self._emit(
                "onComplete",
                total_extracted,
                str(last_output_dir) if last_output_dir else "",
            )
        except Exception as exc:
            self._emit("onError", str(exc))
        finally:
            with self._lock:
                self._is_running = False


def _bind_drop_handler(window: webview.Window, api: ExtractorApi) -> None:
    def on_drop(event: dict) -> None:
        api._emit("onDropState", False)
        files = (event.get("dataTransfer") or {}).get("files") or []
        doc_paths = [
            f["pywebviewFullPath"]
            for f in files
            if f.get("pywebviewFullPath")
            and Path(f["pywebviewFullPath"]).suffix.lower() in SUPPORTED_EXTENSIONS
        ]
        if doc_paths:
            window.evaluate_js(f"startExtraction({json.dumps(doc_paths)})")
        elif files:
            api._emit("onLog", "Ignored unsupported dropped item(s).")

    window.dom.document.events.drop += DOMEventHandler(
        on_drop, prevent_default=True, stop_propagation=True
    )


def main() -> None:
    api = ExtractorApi()
    window = webview.create_window(
        "Document Image Extractor",
        str(UI_HTML),
        js_api=api,
        width=860,
        height=660,
        min_size=(620, 480),
    )
    api.attach_window(window)
    webview.start(_bind_drop_handler, (window, api))


if __name__ == "__main__":
    main()
