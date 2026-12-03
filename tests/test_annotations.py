"""Unit tests for Cairo annotation rendering, hit-testing, and image export."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from PIL import Image

from pinguin_knips.annotations import (
    Annotation,
    export_annotated_image,
    hit_test_annotation,
    translate_annotation,
)


class TestAnnotations(unittest.TestCase):
    def test_render_all_annotation_types_and_export(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base_png = Path(tmp) / "base.png"
            out_png = Path(tmp) / "annotated.png"
            out_jpg = Path(tmp) / "annotated.jpg"
            Image.new("RGBA", (320, 240), (245, 248, 252, 255)).save(base_png, format="PNG")

            anns = [
                Annotation(kind="pen", color="#e01b24", thickness=4.0, points=[(10, 10), (40, 35), (80, 30)]),
                Annotation(kind="highlighter", color="#f6d32d", thickness=6.0, points=[(20, 60), (140, 60)]),
                Annotation(kind="arrow", color="#3584e4", thickness=4.0, x1=30, y1=100, x2=150, y2=140),
                Annotation(kind="rect", color="#2ec27e", thickness=3.0, x1=160, y1=20, x2=290, y2=95),
                Annotation(kind="ellipse", color="#9141ac", thickness=3.0, x1=170, y1=110, x2=280, y2=180),
                Annotation(kind="text", color="#1e222a", font_size=18.0, x1=20, y1=170, text="Test Label"),
                Annotation(
                    kind="callout",
                    color="#ff7800",
                    thickness=3.0,
                    font_size=16.0,
                    x1=85,
                    y1=115,
                    x2=210,
                    y2=205,
                    text="Important note!",
                ),
            ]

            export_annotated_image(base_png, anns, out_png, file_format="png")
            export_annotated_image(base_png, anns, out_jpg, file_format="jpeg")

            self.assertTrue(out_png.is_file())
            self.assertTrue(out_jpg.is_file())
            with Image.open(out_png) as img:
                self.assertEqual(img.size, (320, 240))
                # Ensure pixels were drawn onto base image
                self.assertNotEqual(img.getpixel((160, 20)), (245, 248, 252, 255))

    def test_hit_test_and_translate(self) -> None:
        callout = Annotation(
            kind="callout",
            x1=50,
            y1=50,
            x2=150,
            y2=120,
            font_size=18.0,
            text="Arrow Note",
        )
        self.assertTrue(hit_test_annotation(callout, 150, 120))
        self.assertTrue(hit_test_annotation(callout, 50, 50))
        self.assertFalse(hit_test_annotation(callout, 300, 300))

        translate_annotation(callout, 20, -10)
        self.assertEqual((callout.x1, callout.y1, callout.x2, callout.y2), (70, 40, 170, 110))


if __name__ == "__main__":
    unittest.main()
