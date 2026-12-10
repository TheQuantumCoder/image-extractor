import io
import math
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from lxml import etree
from PIL import Image, ImageDraw, ImageFont

from extractors.common import ExtractedImage, convert_vector_to_png

EMU_PER_INCH = 914400.0
RENDER_DPI = 150.0
MIN_DIM = 16
MAX_DIM = 4096

NS = {
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "wp": "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "wps": "http://schemas.microsoft.com/office/word/2010/wordprocessingShape",
    "wpg": "http://schemas.microsoft.com/office/word/2010/wordprocessingGroup",
    "mc": "http://schemas.openxmlformats.org/markup-compatibility/2006",
    "v": "urn:schemas-microsoft-com:vml",
    "dgm": "http://schemas.openxmlformats.org/drawingml/2006/diagram",
    "c": "http://schemas.openxmlformats.org/drawingml/2006/chart",
}

SHAPE_TAG_MARKERS = (
    f"{{{NS['wps']}}}wsp",
    f"{{{NS['wpg']}}}wgp",
    f"{{{NS['dgm']}}}relIds",
    f"{{{NS['c']}}}chart",
    f"{{{NS['v']}}}shape",
    f"{{{NS['v']}}}rect",
    f"{{{NS['v']}}}oval",
    f"{{{NS['v']}}}roundrect",
    f"{{{NS['v']}}}line",
    f"{{{NS['v']}}}group",
)

NAMED_COLORS = {
    "black": "#000000",
    "white": "#FFFFFF",
    "red": "#FF0000",
    "green": "#008000",
    "blue": "#0000FF",
    "yellow": "#FFFF00",
    "cyan": "#00FFFF",
    "magenta": "#FF00FF",
    "gray": "#808080",
    "grey": "#808080",
    "silver": "#C0C0C0",
    "navy": "#000080",
    "teal": "#008080",
    "orange": "#FFA500",
    "purple": "#800080",
    "maroon": "#800000",
    "lime": "#00FF00",
}

SCHEME_COLORS = {
    "tx1": "#000000",
    "dk1": "#000000",
    "tx2": "#44546A",
    "dk2": "#44546A",
    "bg1": "#FFFFFF",
    "lt1": "#FFFFFF",
    "bg2": "#E7E6E6",
    "lt2": "#E7E6E6",
    "accent1": "#4472C4",
    "accent2": "#ED7D31",
    "accent3": "#A5A5A5",
    "accent4": "#FFC000",
    "accent5": "#5B9BD5",
    "accent6": "#70AD47",
}


@dataclass
class ShapeSpec:
    kind: str  # prstGeom or vml tag
    x: float
    y: float
    width: float
    height: float
    fill: tuple[int, int, int, int] | None = (68, 114, 196, 255)
    stroke: tuple[int, int, int, int] | None = (47, 82, 143, 255)
    stroke_width: float = 1.5
    text: str = ""
    text_color: tuple[int, int, int, int] = (255, 255, 255, 255)
    font_size_pt: float = 11.0
    align: str = "center"
    children: list["ShapeSpec"] = field(default_factory=list)


def _emu_to_px(emu: float) -> float:
    return (emu / EMU_PER_INCH) * RENDER_DPI


def _css_len_to_px(val: str) -> float:
    val = val.strip().lower()
    m = re.match(r"^(-?\d+(?:\.\d+)?)(pt|px|in|cm|mm)?$", val)
    if not m:
        return 0.0
    num = float(m.group(1))
    unit = m.group(2) or "pt"
    if unit == "pt":
        return num * (RENDER_DPI / 72.0)
    if unit == "in":
        return num * RENDER_DPI
    if unit == "cm":
        return (num / 2.54) * RENDER_DPI
    if unit == "mm":
        return (num / 25.4) * RENDER_DPI
    return num


def _parse_hex_color(
    raw: str | None, alpha: int = 255
) -> tuple[int, int, int, int] | None:
    if not raw:
        return None
    s = raw.strip().lstrip("#").lower()
    if s in NAMED_COLORS:
        s = NAMED_COLORS[s].lstrip("#").lower()
    elif s in SCHEME_COLORS:
        s = SCHEME_COLORS[s].lstrip("#").lower()
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    if len(s) != 6 or not re.fullmatch(r"[0-9a-f]{6}", s):
        return None
    return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16), alpha)


def _extract_a_color(container) -> tuple[int, int, int, int] | None:
    if container is None:
        return None
    srgb = container.find("a:srgbClr", NS)
    if srgb is not None:
        alpha = 255
        a_el = srgb.find("a:alpha", NS)
        if a_el is not None and a_el.get("val"):
            try:
                alpha = max(0, min(255, int(int(a_el.get("val")) / 100000 * 255)))
            except ValueError:
                pass
        return _parse_hex_color(srgb.get("val"), alpha)
    scheme = container.find("a:schemeClr", NS)
    if scheme is not None:
        return _parse_hex_color(scheme.get("val"))
    return None


def _extract_fill(sp_pr) -> tuple[int, int, int, int] | None:
    if sp_pr is None:
        return (68, 114, 196, 255)
    if sp_pr.find("a:noFill", NS) is not None:
        return None
    solid = sp_pr.find("a:solidFill", NS)
    if solid is not None:
        return _extract_a_color(solid)
    grad = sp_pr.find("a:gradFill", NS)
    if grad is not None:
        gs = grad.find(".//a:gs", NS)
        if gs is not None:
            return _extract_a_color(gs)
    return (68, 114, 196, 255)


def _extract_stroke(sp_pr) -> tuple[tuple[int, int, int, int] | None, float]:
    if sp_pr is None:
        return (47, 82, 143, 255), 1.5
    ln = sp_pr.find("a:ln", NS)
    if ln is None:
        return (47, 82, 143, 255), 1.5
    if ln.find("a:noFill", NS) is not None:
        return None, 0.0
    width = 1.5
    if ln.get("w"):
        try:
            width = max(1.0, _emu_to_px(float(ln.get("w"))))
        except ValueError:
            pass
    solid = ln.find("a:solidFill", NS)
    color = _extract_a_color(solid) if solid is not None else (47, 82, 143, 255)
    return color, width


def _extract_text_info(elem) -> tuple[str, tuple[int, int, int, int], float, str]:
    paragraphs: list[str] = []
    text_color: tuple[int, int, int, int] | None = None
    font_size_pt = 11.0
    align = "center"

    for p in elem.findall(".//w:p", NS):
        runs = [t.text for t in p.findall(".//w:t", NS) if t.text]
        if runs:
            paragraphs.append("".join(runs))
        jc = p.find("./w:pPr/w:jc", NS)
        if jc is not None and jc.get(f"{{{NS['w']}}}val") in ("left", "right", "center"):
            align = jc.get(f"{{{NS['w']}}}val") or align
        if text_color is None:
            clr = p.find(".//w:rPr/w:color", NS)
            if clr is not None:
                text_color = _parse_hex_color(clr.get(f"{{{NS['w']}}}val"))
        sz = p.find(".//w:rPr/w:sz", NS)
        if sz is not None and sz.get(f"{{{NS['w']}}}val"):
            try:
                font_size_pt = max(6.0, float(sz.get(f"{{{NS['w']}}}val")) / 2.0)
            except ValueError:
                pass

    if not paragraphs:
        for p in elem.findall(".//a:p", NS):
            runs = [t.text for t in p.findall(".//a:t", NS) if t.text]
            if runs:
                paragraphs.append("".join(runs))

    return (
        "\n".join(paragraphs),
        text_color or (24, 24, 27, 255),
        font_size_pt,
        align,
    )


def _parse_wsp(wsp, offset_x: float = 0.0, offset_y: float = 0.0) -> ShapeSpec | None:
    sp_pr = wsp.find("wps:spPr", NS)
    if sp_pr is None:
        return None
    xfrm = sp_pr.find("a:xfrm", NS)
    if xfrm is None:
        return None
    ext = xfrm.find("a:ext", NS)
    if ext is None:
        return None

    w = _emu_to_px(float(ext.get("cx", "0")))
    h = _emu_to_px(float(ext.get("cy", "0")))
    if w < 2 and h < 2:
        return None

    off = xfrm.find("a:off", NS)
    x = _emu_to_px(float(off.get("x", "0"))) - offset_x if off is not None else 0.0
    y = _emu_to_px(float(off.get("y", "0"))) - offset_y if off is not None else 0.0

    prst = sp_pr.find("a:prstGeom", NS)
    kind = prst.get("prst", "rect") if prst is not None else "rect"
    fill = _extract_fill(sp_pr)
    stroke, stroke_w = _extract_stroke(sp_pr)
    text, text_color, font_pt, align = _extract_text_info(wsp)
    if fill and fill[3] > 128 and sum(fill[:3]) < 360 and text_color == (24, 24, 27, 255):
        text_color = (255, 255, 255, 255)

    return ShapeSpec(
        kind=kind,
        x=max(0.0, x),
        y=max(0.0, y),
        width=max(MIN_DIM, min(MAX_DIM, w)),
        height=max(MIN_DIM, min(MAX_DIM, h)),
        fill=fill,
        stroke=stroke,
        stroke_width=stroke_w,
        text=text,
        text_color=text_color,
        font_size_pt=font_pt,
        align=align,
    )


def _parse_wgp(wgp) -> ShapeSpec | None:
    grp_pr = wgp.find("wpg:grpSpPr", NS)
    xfrm = grp_pr.find("a:xfrm", NS) if grp_pr is not None else None
    ext = xfrm.find("a:ext", NS) if xfrm is not None else None
    ch_off = xfrm.find("a:chOff", NS) if xfrm is not None else None

    base_x = _emu_to_px(float(ch_off.get("x", "0"))) if ch_off is not None else 0.0
    base_y = _emu_to_px(float(ch_off.get("y", "0"))) if ch_off is not None else 0.0

    children: list[ShapeSpec] = []
    for child in wgp.findall("wps:wsp", NS):
        spec = _parse_wsp(child, offset_x=base_x, offset_y=base_y)
        if spec:
            children.append(spec)
    if not children:
        return None

    w = _emu_to_px(float(ext.get("cx", "0"))) if ext is not None else 0.0
    h = _emu_to_px(float(ext.get("cy", "0"))) if ext is not None else 0.0
    if w < 2 or h < 2:
        w = max(c.x + c.width for c in children)
        h = max(c.y + c.height for c in children)

    return ShapeSpec(
        kind="group",
        x=0.0,
        y=0.0,
        width=max(MIN_DIM, min(MAX_DIM, w)),
        height=max(MIN_DIM, min(MAX_DIM, h)),
        fill=None,
        stroke=None,
        stroke_width=0.0,
        children=children,
    )


def _parse_vml_style(style: str) -> dict[str, str]:
    props: dict[str, str] = {}
    for part in style.split(";"):
        if ":" in part:
            k, v = part.split(":", 1)
            props[k.strip().lower()] = v.strip()
    return props


def _parse_vml_shape(elem) -> ShapeSpec | None:
    tag = etree.QName(elem).localname
    if tag == "group":
        children = [
            c
            for sub in elem
            if etree.QName(sub).namespace == NS["v"]
            and (c := _parse_vml_shape(sub)) is not None
        ]
        if not children:
            return None
        style = _parse_vml_style(elem.get("style", ""))
        w = _css_len_to_px(style.get("width", "")) or max(
            c.x + c.width for c in children
        )
        h = _css_len_to_px(style.get("height", "")) or max(
            c.y + c.height for c in children
        )
        return ShapeSpec(
            kind="group",
            x=0.0,
            y=0.0,
            width=max(MIN_DIM, min(MAX_DIM, w)),
            height=max(MIN_DIM, min(MAX_DIM, h)),
            fill=None,
            stroke=None,
            stroke_width=0.0,
            children=children,
        )

    style = _parse_vml_style(elem.get("style", ""))
    w = _css_len_to_px(style.get("width", "120pt"))
    h = _css_len_to_px(style.get("height", "60pt"))
    x = _css_len_to_px(style.get("left", "0pt"))
    y = _css_len_to_px(style.get("top", "0pt"))
    if w < 2 and h < 2:
        return None

    kind_map = {
        "rect": "rect",
        "roundrect": "roundRect",
        "oval": "ellipse",
        "line": "line",
        "shape": "rect",
    }
    kind = kind_map.get(tag, "rect")

    filled = elem.get("filled", "t").lower() not in ("f", "false")
    fill = _parse_hex_color(elem.get("fillcolor", "#FFFFFF")) if filled else None
    stroked = elem.get("stroked", "t").lower() not in ("f", "false")
    stroke = (
        _parse_hex_color(elem.get("strokecolor", "#000000")) if stroked else None
    )
    sw = _css_len_to_px(elem.get("strokeweight", "1pt")) or 1.5
    text, text_color, font_pt, align = _extract_text_info(elem)

    return ShapeSpec(
        kind=kind,
        x=max(0.0, x),
        y=max(0.0, y),
        width=max(MIN_DIM, min(MAX_DIM, w)),
        height=max(MIN_DIM, min(MAX_DIM, h)),
        fill=fill,
        stroke=stroke,
        stroke_width=sw,
        text=text,
        text_color=text_color,
        font_size_pt=font_pt,
        align=align,
    )


def _collect_shapes_from_xml(root) -> list[ShapeSpec]:
    specs: list[ShapeSpec] = []

    def walk(node) -> None:
        if not isinstance(node.tag, str):
            return
        qname = etree.QName(node)
        if qname.text == f"{{{NS['mc']}}}AlternateContent":
            choice = node.find("mc:Choice", NS)
            if choice is not None:
                before = len(specs)
                walk(choice)
                if len(specs) > before:
                    return
            fallback = node.find("mc:Fallback", NS)
            if fallback is not None:
                walk(fallback)
            return

        if qname.text == f"{{{NS['wpg']}}}wgp":
            spec = _parse_wgp(node)
            if spec:
                specs.append(spec)
            return

        if qname.text == f"{{{NS['wps']}}}wsp":
            spec = _parse_wsp(node)
            if spec:
                specs.append(spec)
            return

        if qname.namespace == NS["v"] and qname.localname in (
            "shape",
            "rect",
            "oval",
            "roundrect",
            "line",
            "group",
        ):
            spec = _parse_vml_shape(node)
            if spec:
                specs.append(spec)
            return

        for child in node:
            walk(child)

    walk(root)
    return specs


def _load_font(size_px: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for candidate in ("segoeui.ttf", "arial.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(candidate, size=max(10, size_px))
        except Exception:
            continue
    return ImageFont.load_default()


def _draw_shape_on_canvas(draw: ImageDraw.ImageDraw, spec: ShapeSpec, ox: float, oy: float) -> None:
    if spec.kind == "group":
        for child in spec.children:
            _draw_shape_on_canvas(draw, child, ox + spec.x, oy + spec.y)
        return

    pad = max(1.0, spec.stroke_width / 2.0)
    x0 = ox + spec.x + pad
    y0 = oy + spec.y + pad
    x1 = ox + spec.x + spec.width - pad
    y1 = oy + spec.y + spec.height - pad
    if x1 <= x0:
        x1 = x0 + 1
    if y1 <= y0:
        y1 = y0 + 1

    sw = max(1, int(round(spec.stroke_width))) if spec.stroke else 0
    w = x1 - x0
    h = y1 - y0
    cx = (x0 + x1) / 2.0
    cy = (y0 + y1) / 2.0

    if spec.kind == "line":
        draw.line([(x0, cy), (x1, cy)], fill=spec.stroke or (0, 0, 0, 255), width=max(2, sw))
    elif spec.kind == "ellipse":
        draw.ellipse([x0, y0, x1, y1], fill=spec.fill, outline=spec.stroke, width=sw)
    elif spec.kind == "roundRect":
        radius = max(4, int(min(w, h) * 0.16))
        draw.rounded_rectangle(
            [x0, y0, x1, y1], radius=radius, fill=spec.fill, outline=spec.stroke, width=sw
        )
    elif spec.kind == "triangle":
        pts = [(cx, y0), (x1, y1), (x0, y1)]
        draw.polygon(pts, fill=spec.fill, outline=spec.stroke, width=sw)
    elif spec.kind == "rtTriangle":
        pts = [(x0, y0), (x1, y1), (x0, y1)]
        draw.polygon(pts, fill=spec.fill, outline=spec.stroke, width=sw)
    elif spec.kind == "diamond":
        pts = [(cx, y0), (x1, cy), (cx, y1), (x0, cy)]
        draw.polygon(pts, fill=spec.fill, outline=spec.stroke, width=sw)
    elif spec.kind == "rightArrow":
        head_x = x0 + w * 0.65
        shaft_top = y0 + h * 0.25
        shaft_bot = y0 + h * 0.75
        pts = [
            (x0, shaft_top),
            (head_x, shaft_top),
            (head_x, y0),
            (x1, cy),
            (head_x, y1),
            (head_x, shaft_bot),
            (x0, shaft_bot),
        ]
        draw.polygon(pts, fill=spec.fill, outline=spec.stroke, width=sw)
    elif spec.kind == "leftArrow":
        head_x = x0 + w * 0.35
        shaft_top = y0 + h * 0.25
        shaft_bot = y0 + h * 0.75
        pts = [
            (x0, cy),
            (head_x, y0),
            (head_x, shaft_top),
            (x1, shaft_top),
            (x1, shaft_bot),
            (head_x, shaft_bot),
            (head_x, y1),
        ]
        draw.polygon(pts, fill=spec.fill, outline=spec.stroke, width=sw)
    elif spec.kind == "star5":
        pts = []
        r_out = min(w, h) / 2.0
        r_in = r_out * 0.4
        for i in range(10):
            angle = -math.pi / 2 + i * math.pi / 5
            r = r_out if i % 2 == 0 else r_in
            pts.append((cx + r * math.cos(angle), cy + r * math.sin(angle)))
        draw.polygon(pts, fill=spec.fill, outline=spec.stroke, width=sw)
    else:
        draw.rectangle([x0, y0, x1, y1], fill=spec.fill, outline=spec.stroke, width=sw)

    if spec.text:
        font = _load_font(int(spec.font_size_pt * (RENDER_DPI / 72.0)))
        bbox = draw.multiline_textbbox((0, 0), spec.text, font=font, align=spec.align)
        tw = bbox[2] - bbox[0]
        th = bbox[3] - bbox[1]
        tx = cx - tw / 2.0 if spec.align == "center" else (x0 + 8 if spec.align == "left" else x1 - tw - 8)
        ty = cy - th / 2.0
        draw.multiline_text((tx, ty), spec.text, fill=spec.text_color, font=font, align=spec.align)


def _render_shape_spec(spec: ShapeSpec) -> bytes:
    pad = 4
    canvas_w = max(MIN_DIM, int(math.ceil(spec.width)) + pad * 2)
    canvas_h = max(MIN_DIM, int(math.ceil(spec.height)) + pad * 2)
    img = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    _draw_shape_on_canvas(draw, spec, pad, pad)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _is_word_com_available() -> bool:
    if os.name != "nt":
        return False
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, "Word.Application"):
            return True
    except OSError:
        return False


def _extract_shapes_via_word_com(
    docx_path: Path, output_dir: Path, log_fn: Callable[[str], None]
) -> list[Path] | None:
    """Use MS Word COM via PowerShell to export shapes/SmartArt/Charts to EMF."""
    if not _is_word_com_available():
        return None

    temp_dir = Path(tempfile.mkdtemp(prefix="word_shapes_"))
    temp_docx = temp_dir / docx_path.name
    shutil.copy2(docx_path, temp_docx)

    ps_script = r"""
param([string]$DocPath, [string]$OutDir)
$ErrorActionPreference = 'Stop'
$word = $null
$doc = $null
try {
    $word = New-Object -ComObject Word.Application
    $word.Visible = $false
    $word.DisplayAlerts = 0
    $doc = $word.Documents.Open($DocPath, $false, $true)
    $idx = 0

    foreach ($shape in $doc.Shapes) {
        try {
            $idx++
            $bits = $shape.Anchor.EnhMetaFileBits
            if ($bits) {
                $outFile = Join-Path $OutDir ("com_shape_{0:D3}.emf" -f $idx)
                [System.IO.File]::WriteAllBytes($outFile, [byte[]]$bits)
            }
        } catch {}
    }

    foreach ($ishape in $doc.InlineShapes) {
        # Skip plain pictures (3 = wdInlineShapePicture, 4 = wdInlineShapeLinkedPicture)
        if ($ishape.Type -eq 3 -or $ishape.Type -eq 4) { continue }
        try {
            $idx++
            $bits = $ishape.Range.EnhMetaFileBits
            if ($bits) {
                $outFile = Join-Path $OutDir ("com_shape_{0:D3}.emf" -f $idx)
                [System.IO.File]::WriteAllBytes($outFile, [byte[]]$bits)
            }
        } catch {}
    }
} finally {
    if ($doc -ne $null) { try { $doc.Close($false) } catch {} }
    if ($word -ne $null) { try { $word.Quit() } catch {} }
}
"""
    script_path = temp_dir / "export_shapes.ps1"
    script_path.write_text(ps_script, encoding="utf-8")

    try:
        res = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-NonInteractive",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(script_path),
                "-DocPath",
                str(temp_docx),
                "-OutDir",
                str(temp_dir),
            ],
            capture_output=True,
            text=True,
            timeout=45,
        )
        if res.returncode != 0:
            log_fn("MS Word COM export failed; falling back to pure-Python shape renderer.")
            return None

        emf_files = sorted(temp_dir.glob("com_shape_*.emf"))
        if not emf_files:
            return None

        saved_pngs: list[Path] = []
        for idx, emf_path in enumerate(emf_files, start=1):
            converted = convert_vector_to_png(emf_path.read_bytes(), "emf")
            if converted is None:
                continue
            png_bytes, _, _ = converted
            out_file = output_dir / f"shape_{idx:02d}.png"
            out_file.write_bytes(png_bytes)
            saved_pngs.append(out_file)
        return saved_pngs if saved_pngs else None
    except Exception:
        log_fn("MS Word COM unavailable; falling back to pure-Python shape renderer.")
        return None
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def _has_word_shapes(docx_path: Path) -> bool:
    with zipfile.ZipFile(docx_path, "r") as zf:
        for name in zf.namelist():
            if not (
                name == "word/document.xml"
                or name.startswith("word/header")
                or name.startswith("word/footer")
            ):
                continue
            try:
                root = etree.fromstring(zf.read(name))
            except Exception:
                continue
            for elem in root.iter():
                if elem.tag in SHAPE_TAG_MARKERS:
                    return True
    return False


def extract_word_shapes(
    docx_path: Path,
    output_dir: Path,
    log_fn: Callable[[str], None] = print,
    progress_fn: Callable[[int, int], None] | None = None,
    on_image_fn: Callable[[ExtractedImage], None] | None = None,
) -> list[ExtractedImage]:
    """Render Word DrawingML/VML shapes from a DOCX file to PNG images."""
    if not _has_word_shapes(docx_path):
        return []

    output_dir.mkdir(parents=True, exist_ok=True)
    saved: list[ExtractedImage] = []

    # 1. Try MS Word COM automation if Word is installed on Windows
    com_pngs = _extract_shapes_via_word_com(docx_path, output_dir, log_fn)
    if com_pngs:
        total = len(com_pngs)
        for idx, out_file in enumerate(com_pngs, start=1):
            if progress_fn:
                progress_fn(idx, total)
            data = out_file.read_bytes()
            with Image.open(io.BytesIO(data)) as im:
                width, height = im.size
            record = ExtractedImage(
                path=out_file,
                page=1,
                width=width,
                height=height,
                ext="png",
                size_bytes=len(data),
                has_alpha=True,
                source_kind="shape",
            )
            saved.append(record)
            if on_image_fn:
                on_image_fn(record)
            log_fn(f"Rendered shape {out_file.name} ({width}x{height}, png via Word COM)")
        return saved

    # 2. Pure-Python DrawingML / VML fallback renderer
    specs: list[ShapeSpec] = []
    with zipfile.ZipFile(docx_path, "r") as zf:
        parts = [
            n
            for n in sorted(zf.namelist())
            if n == "word/document.xml"
            or n.startswith("word/header")
            or n.startswith("word/footer")
        ]
        for part in parts:
            try:
                root = etree.fromstring(zf.read(part))
                specs.extend(_collect_shapes_from_xml(root))
            except Exception:
                continue

    total = len(specs)
    for idx, spec in enumerate(specs, start=1):
        if progress_fn:
            progress_fn(idx, total)
        try:
            png_bytes = _render_shape_spec(spec)
            out_file = output_dir / f"shape_{idx:02d}.png"
            out_file.write_bytes(png_bytes)
            with Image.open(io.BytesIO(png_bytes)) as im:
                width, height = im.size
            record = ExtractedImage(
                path=out_file,
                page=1,
                width=width,
                height=height,
                ext="png",
                size_bytes=len(png_bytes),
                has_alpha=True,
                source_kind="shape",
            )
            saved.append(record)
            if on_image_fn:
                on_image_fn(record)
            log_fn(f"Rendered shape {out_file.name} ({width}x{height}, png)")
        except Exception as exc:
            log_fn(f"Skipped shape #{idx}: {exc}")

    return saved
