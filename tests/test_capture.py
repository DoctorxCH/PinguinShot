"""Unit tests for multi-monitor cropping and region cropping."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from PIL import Image

from pinguin_knips.capture import (
    MonitorInfo,
    compute_monitor_crop_box,
    crop_for_monitor,
    crop_region,
)


class TestCapture(unittest.TestCase):
    def test_monitor_crop_box_two_monitors(self) -> None:
        mons = [
            MonitorInfo(0, "DP-1", "Dell", x=0, y=0, width=1920, height=1080, scale=1.0, is_primary=True),
            MonitorInfo(1, "HDMI-1", "LG", x=1920, y=0, width=1920, height=1080, scale=1.0, is_primary=False),
        ]
        self.assertIsNone(compute_monitor_crop_box((3840, 1080), "all", mons))
        self.assertEqual(compute_monitor_crop_box((3840, 1080), "primary", mons), (0, 0, 1920, 1080))
        self.assertEqual(compute_monitor_crop_box((3840, 1080), "current", mons, active_monitor_index=1), (1920, 0, 3840, 1080))
        self.assertEqual(compute_monitor_crop_box((3840, 1080), "monitor:1", mons), (1920, 0, 3840, 1080))

    def test_crop_for_monitor_and_region(self) -> None:
        mons = [
            MonitorInfo(0, "DP-1", "Dell", x=0, y=0, width=200, height=100, scale=1.0, is_primary=True),
            MonitorInfo(1, "HDMI-1", "LG", x=200, y=0, width=200, height=100, scale=1.0, is_primary=False),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "full.png"
            Image.new("RGB", (400, 100), (10, 20, 30)).save(src, format="PNG")

            cropped_mon = crop_for_monitor(src, "primary", monitors=mons)
            try:
                with Image.open(cropped_mon) as im:
                    self.assertEqual(im.size, (200, 100))
            finally:
                if cropped_mon != src:
                    cropped_mon.unlink(missing_ok=True)

            cropped_rect = crop_region(src, 50, 20, 120, 60)
            try:
                with Image.open(cropped_rect) as im:
                    self.assertEqual(im.size, (120, 60))
            finally:
                cropped_rect.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
