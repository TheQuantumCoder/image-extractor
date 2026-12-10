import io
import tempfile
import unittest
import zipfile
from pathlib import Path

from docx import Document
from docx.shared import Inches
from PIL import Image
from pptx import Presentation
from pptx.util import Inches as PptxInches

from extract_images import extract_document_images
from extractors.docx import extract_docx_images
from extractors.pptx import extract_pptx_images
from extractors.word_shapes import extract_word_shapes


def _make_png_bytes(color: tuple[int, int, int, int], size: tuple[int, int] = (40, 30)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGBA", size, color).save(buf, format="PNG")
    return buf.getvalue()


def _make_jpg_bytes(color: tuple[int, int, int], size: tuple[int, int] = (50, 40)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format="JPEG")
    return buf.getvalue()


class ExtractorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_docx_embedded_images_and_deduplication(self) -> None:
        docx_path = self.root / "sample.docx"
        png_path = self.root / "a.png"
        jpg_path = self.root / "b.jpg"
        png_path.write_bytes(_make_png_bytes((255, 0, 0, 255)))
        jpg_path.write_bytes(_make_jpg_bytes((0, 128, 255)))

        doc = Document()
        doc.add_picture(str(png_path), width=Inches(1.0))
        doc.add_picture(str(jpg_path), width=Inches(1.0))
        # Duplicate of png_path should be deduplicated
        doc.add_picture(str(png_path), width=Inches(1.0))
        doc.save(str(docx_path))

        out_dir = self.root / "out_docx"
        saved = extract_docx_images(docx_path, out_dir, log_fn=lambda _: None)

        self.assertEqual(len(saved), 2)
        self.assertEqual([r.ext for r in saved], ["png", "jpg"])
        self.assertTrue(all(r.path.is_file() for r in saved))

    def test_pptx_embedded_images_by_slide_and_group(self) -> None:
        pptx_path = self.root / "sample.pptx"
        png_path = self.root / "slide_a.png"
        jpg_path = self.root / "slide_b.jpg"
        png_path.write_bytes(_make_png_bytes((10, 200, 50, 255), (60, 40)))
        jpg_path.write_bytes(_make_jpg_bytes((220, 180, 20), (80, 60)))

        prs = Presentation()
        blank = prs.slide_layouts[6]

        slide1 = prs.slides.add_slide(blank)
        slide1.shapes.add_picture(str(png_path), PptxInches(1), PptxInches(1))

        slide2 = prs.slides.add_slide(blank)
        # Shared image on slide 2 should be deduplicated
        slide2.shapes.add_picture(str(png_path), PptxInches(1), PptxInches(1))
        group = slide2.shapes.add_group_shape()
        group.shapes.add_picture(str(jpg_path), PptxInches(2), PptxInches(2))
        prs.save(str(pptx_path))

        out_dir = self.root / "out_pptx"
        saved = extract_pptx_images(pptx_path, out_dir, log_fn=lambda _: None)

        self.assertEqual(len(saved), 2)
        self.assertEqual(saved[0].page, 1)
        self.assertEqual(saved[1].page, 2)
        self.assertTrue(saved[0].path.name.startswith("slide_01_"))
        self.assertTrue(saved[1].path.name.startswith("slide_02_"))

    def test_word_shapes_to_png_with_alternate_content_and_group(self) -> None:
        docx_path = self.root / "shapes.docx"
        doc = Document()
        doc.save(str(docx_path))

        custom_xml = b"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document
  xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"
  xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
  xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"
  xmlns:wps="http://schemas.microsoft.com/office/word/2010/wordprocessingShape"
  xmlns:wpg="http://schemas.microsoft.com/office/word/2010/wordprocessingGroup"
  xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"
  xmlns:v="urn:schemas-microsoft-com:vml">
  <w:body>
    <w:p>
      <w:r>
        <mc:AlternateContent>
          <mc:Choice Requires="wps">
            <w:drawing>
              <wp:inline>
                <a:graphic>
                  <a:graphicData uri="http://schemas.microsoft.com/office/word/2010/wordprocessingShape">
                    <wps:wsp>
                      <wps:spPr>
                        <a:xfrm><a:off x="0" y="0"/><a:ext cx="1828800" cy="914400"/></a:xfrm>
                        <a:prstGeom prst="roundRect"/>
                        <a:solidFill><a:srgbClr val="1D4ED8"/></a:solidFill>
                        <a:ln w="25400"><a:solidFill><a:srgbClr val="1E3A8A"/></a:solidFill></a:ln>
                      </wps:spPr>
                      <wps:txbx>
                        <w:txbxContent>
                          <w:p><w:r><w:t>Hello Shape</w:t></w:r></w:p>
                        </w:txbxContent>
                      </wps:txbx>
                    </wps:wsp>
                  </a:graphicData>
                </a:graphic>
              </wp:inline>
            </w:drawing>
          </mc:Choice>
          <mc:Fallback>
            <w:pict>
              <v:roundrect style="width:144pt;height:72pt" fillcolor="#1D4ED8"/>
            </w:pict>
          </mc:Fallback>
        </mc:AlternateContent>
      </w:r>
    </w:p>
    <w:p>
      <w:r>
        <w:drawing>
          <wp:inline>
            <a:graphic>
              <a:graphicData uri="http://schemas.microsoft.com/office/word/2010/wordprocessingGroup">
                <wpg:wgp>
                  <wpg:grpSpPr>
                    <a:xfrm>
                      <a:off x="0" y="0"/>
                      <a:ext cx="1828800" cy="914400"/>
                      <a:chOff x="0" y="0"/>
                      <a:chExt cx="1828800" cy="914400"/>
                    </a:xfrm>
                  </wpg:grpSpPr>
                  <wps:wsp>
                    <wps:spPr>
                      <a:xfrm><a:off x="0" y="0"/><a:ext cx="914400" cy="914400"/></a:xfrm>
                      <a:prstGeom prst="ellipse"/>
                      <a:solidFill><a:srgbClr val="15803D"/></a:solidFill>
                    </wps:spPr>
                  </wps:wsp>
                  <wps:wsp>
                    <wps:spPr>
                      <a:xfrm><a:off x="914400" y="0"/><a:ext cx="914400" cy="914400"/></a:xfrm>
                      <a:prstGeom prst="rightArrow"/>
                      <a:solidFill><a:srgbClr val="DC2626"/></a:solidFill>
                    </wps:spPr>
                  </wps:wsp>
                </wpg:wgp>
              </a:graphicData>
            </a:graphic>
          </wp:inline>
        </w:drawing>
      </w:r>
    </w:p>
  </w:body>
</w:document>
"""
        patched = self.root / "shapes_patched.docx"
        with zipfile.ZipFile(docx_path, "r") as zin, zipfile.ZipFile(patched, "w") as zout:
            for item in zin.infolist():
                if item.filename == "word/document.xml":
                    zout.writestr(item, custom_xml)
                else:
                    zout.writestr(item, zin.read(item.filename))

        out_dir = self.root / "out_shapes"
        saved = extract_word_shapes(patched, out_dir, log_fn=lambda _: None)

        self.assertEqual(len(saved), 2)
        for rec in saved:
            self.assertEqual(rec.ext, "png")
            self.assertEqual(rec.source_kind, "shape")
            self.assertGreater(rec.width, 0)
            self.assertGreater(rec.height, 0)
            with Image.open(rec.path) as im:
                self.assertEqual(im.mode, "RGBA")

    def test_dispatch_docx_flags(self) -> None:
        docx_path = self.root / "mixed.docx"
        png_path = self.root / "img.png"
        png_path.write_bytes(_make_png_bytes((0, 0, 255, 255)))
        doc = Document()
        doc.add_picture(str(png_path), width=Inches(1.0))
        doc.save(str(docx_path))

        out_no_shapes = self.root / "out_no_shapes"
        saved = extract_document_images(
            docx_path, out_no_shapes, extract_shapes=False, log_fn=lambda _: None
        )
        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0].source_kind, "image")


if __name__ == "__main__":
    unittest.main()
