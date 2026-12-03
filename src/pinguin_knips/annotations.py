"""Vector annotation model and shared Cairo renderer for PinguinKnips."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Tuple

import cairo
from PIL import Image

RGBA = Tuple[float, float, float, float]

DEFAULT_PALETTE: Tuple[Tuple[str, str], ...] = (
    ("red", "#e01b24"),
    ("orange", "#ff7800"),
    ("yellow", "#f6d32d"),
    ("green", "#2ec27e"),
    ("blue", "#3584e4"),
    ("purple", "#9141ac"),
    ("white", "#ffffff"),
    ("black", "#1e222a"),
)


def hex_to_rgba(hex_color: str, alpha: float = 1.0) -> RGBA:
    """Convert `#RRGGBB` or `#RRGGBBAA` to normalized Cairo `(r, g, b, a)`."""
    raw = hex_color.strip().lstrip("#")
    if len(raw) == 6:
        r = int(raw[0:2], 16) / 255.0
        g = int(raw[2:4], 16) / 255.0
        b = int(raw[4:6], 16) / 255.0
        return (r, g, b, alpha)
    if len(raw) == 8:
        r = int(raw[0:2], 16) / 255.0
        g = int(raw[2:4], 16) / 255.0
        b = int(raw[4:6], 16) / 255.0
        a = int(raw[6:8], 16) / 255.0
        return (r, g, b, a * alpha)
    return (0.88, 0.11, 0.14, alpha)


@dataclass
class Annotation:
    """Represents a single vector annotation on top of a screenshot."""

    kind: str  # "pen", "highlighter", "arrow", "rect", "ellipse", "text", "callout"
    color: str = "#e01b24"
    thickness: float = 4.0
    font_size: float = 20.0
    points: List[Tuple[float, float]] = field(default_factory=list)
    x1: float = 0.0
    y1: float = 0.0
    x2: float = 0.0
    y2: float = 0.0
    text: str = ""

    def clone(self) -> "Annotation":
        return Annotation(
            kind=self.kind,
            color=self.color,
            thickness=self.thickness,
            font_size=self.font_size,
            points=list(self.points),
            x1=self.x1,
            y1=self.y1,
            x2=self.x2,
            y2=self.y2,
            text=self.text,
        )


def _rounded_rect(ctx: cairo.Context, x: float, y: float, w: float, h: float, r: float) -> None:
    r = max(0.0, min(r, w / 2.0, h / 2.0))
    ctx.new_sub_path()
    ctx.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    ctx.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    ctx.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    ctx.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    ctx.close_path()


def _draw_arrowhead(
    ctx: cairo.Context,
    start_x: float,
    start_y: float,
    tip_x: float,
    tip_y: float,
    thickness: float,
    rgba: RGBA,
) -> None:
    dx = tip_x - start_x
    dy = tip_y - start_y
    length = math.hypot(dx, dy)
    if length < 2.0:
        return

    ux = dx / length
    uy = dy / length
    head_len = max(12.0, min(length * 0.45, thickness * 4.2 + 8.0))
    head_half_w = head_len * 0.44

    # Draw shaft stopping inside arrowhead base so tip stays sharp
    shaft_end_x = tip_x - ux * (head_len * 0.72)
    shaft_end_y = tip_y - uy * (head_len * 0.72)

    ctx.save()
    ctx.set_source_rgba(*rgba)
    ctx.set_line_width(thickness)
    ctx.set_line_cap(cairo.LINE_CAP_ROUND)
    ctx.move_to(start_x, start_y)
    ctx.line_to(shaft_end_x, shaft_end_y)
    ctx.stroke()

    # Filled triangular arrowhead
    base_x = tip_x - ux * head_len
    base_y = tip_y - uy * head_len
    perp_x = -uy * head_half_w
    perp_y = ux * head_half_w

    ctx.move_to(tip_x, tip_y)
    ctx.line_to(base_x + perp_x, base_y + perp_y)
    ctx.line_to(base_x - perp_x, base_y - perp_y)
    ctx.close_path()
    ctx.fill()
    ctx.restore()


def _measure_text_block(
    ctx: cairo.Context,
    text: str,
    font_size: float,
) -> Tuple[List[str], float, float, float]:
    lines = (text or " ").splitlines() or [" "]
    ctx.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
    ctx.set_font_size(font_size)
    line_height = font_size * 1.28
    max_w = 0.0
    for line in lines:
        ext = ctx.text_extents(line or " ")
        max_w = max(max_w, ext.x_advance, ext.width)
    total_h = line_height * len(lines)
    return lines, max_w, total_h, line_height


def _draw_text_lines(
    ctx: cairo.Context,
    lines: List[str],
    x: float,
    y: float,
    font_size: float,
    line_height: float,
    rgba: RGBA,
    shadow: bool = True,
) -> None:
    ctx.save()
    ctx.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
    ctx.set_font_size(font_size)
    for idx, line in enumerate(lines):
        baseline_y = y + font_size + idx * line_height
        if shadow:
            lum = 0.299 * rgba[0] + 0.587 * rgba[1] + 0.114 * rgba[2]
            if lum > 0.5:
                ctx.set_source_rgba(0.05, 0.06, 0.09, 0.65 * rgba[3])
            else:
                ctx.set_source_rgba(1.0, 1.0, 1.0, 0.75 * rgba[3])
            ctx.move_to(x + 1.2, baseline_y + 1.2)
            ctx.show_text(line)
        ctx.set_source_rgba(*rgba)
        ctx.move_to(x, baseline_y)
        ctx.show_text(line)
    ctx.restore()


def _callout_box_geometry(
    ctx: cairo.Context,
    ann: Annotation,
) -> Tuple[float, float, float, float, List[str], float]:
    lines, text_w, text_h, line_h = _measure_text_block(ctx, ann.text or "...", ann.font_size)
    pad_x = max(12.0, ann.font_size * 0.65)
    pad_y = max(8.0, ann.font_size * 0.45)
    box_w = max(48.0, text_w + 2 * pad_x)
    box_h = max(32.0, text_h + 2 * pad_y)
    # x2, y2 represent the callout box center
    bx = ann.x2 - box_w / 2.0
    by = ann.y2 - box_h / 2.0
    return bx, by, box_w, box_h, lines, line_h


def _nearest_point_on_rect(
    px: float,
    py: float,
    rx: float,
    ry: float,
    rw: float,
    rh: float,
) -> Tuple[float, float]:
    return (max(rx, min(px, rx + rw)), max(ry, min(py, ry + rh)))


def render_annotation(ctx: cairo.Context, ann: Annotation) -> None:
    """Render a single annotation onto `ctx` in image pixel coordinates."""
    if ann.kind in ("pen", "highlighter"):
        if len(ann.points) < 2:
            if len(ann.points) == 1:
                px, py = ann.points[0]
                alpha = 0.38 if ann.kind == "highlighter" else 1.0
                width = ann.thickness * (2.6 if ann.kind == "highlighter" else 1.0)
                ctx.save()
                ctx.set_source_rgba(*hex_to_rgba(ann.color, alpha))
                ctx.arc(px, py, width / 2.0, 0, 2 * math.pi)
                ctx.fill()
                ctx.restore()
            return

        alpha = 0.38 if ann.kind == "highlighter" else 1.0
        width = ann.thickness * (2.6 if ann.kind == "highlighter" else 1.0)
        ctx.save()
        ctx.set_source_rgba(*hex_to_rgba(ann.color, alpha))
        ctx.set_line_width(width)
        ctx.set_line_cap(cairo.LINE_CAP_ROUND)
        ctx.set_line_join(cairo.LINE_JOIN_ROUND)
        ctx.move_to(ann.points[0][0], ann.points[0][1])
        for i in range(1, len(ann.points) - 1):
            mx = (ann.points[i][0] + ann.points[i + 1][0]) / 2.0
            my = (ann.points[i][1] + ann.points[i + 1][1]) / 2.0
            ctx.curve_to(ann.points[i][0], ann.points[i][1], ann.points[i][0], ann.points[i][1], mx, my)
        ctx.line_to(ann.points[-1][0], ann.points[-1][1])
        ctx.stroke()
        ctx.restore()
        return

    rgba = hex_to_rgba(ann.color, 1.0)

    if ann.kind == "arrow":
        _draw_arrowhead(ctx, ann.x1, ann.y1, ann.x2, ann.y2, ann.thickness, rgba)
        return

    if ann.kind == "rect":
        left = min(ann.x1, ann.x2)
        top = min(ann.y1, ann.y2)
        w = abs(ann.x2 - ann.x1)
        h = abs(ann.y2 - ann.y1)
        if w < 1 or h < 1:
            return
        ctx.save()
        ctx.set_source_rgba(*rgba)
        ctx.set_line_width(ann.thickness)
        ctx.set_line_join(cairo.LINE_JOIN_ROUND)
        ctx.rectangle(left, top, w, h)
        ctx.stroke()
        ctx.restore()
        return

    if ann.kind == "ellipse":
        cx = (ann.x1 + ann.x2) / 2.0
        cy = (ann.y1 + ann.y2) / 2.0
        rx = abs(ann.x2 - ann.x1) / 2.0
        ry = abs(ann.y2 - ann.y1) / 2.0
        if rx < 1 or ry < 1:
            return
        ctx.save()
        ctx.translate(cx, cy)
        ctx.scale(rx, ry)
        ctx.arc(0.0, 0.0, 1.0, 0.0, 2.0 * math.pi)
        ctx.restore()
        ctx.save()
        ctx.set_source_rgba(*rgba)
        ctx.set_line_width(ann.thickness)
        ctx.stroke()
        ctx.restore()
        return

    if ann.kind == "text":
        if not ann.text:
            return
        lines, _w, _h, line_h = _measure_text_block(ctx, ann.text, ann.font_size)
        _draw_text_lines(ctx, lines, ann.x1, ann.y1, ann.font_size, line_h, rgba, shadow=True)
        return

    if ann.kind == "callout":
        bx, by, bw, bh, lines, line_h = _callout_box_geometry(ctx, ann)
        # Leader arrow from nearest border point on callout box to target (x1, y1)
        sx, sy = _nearest_point_on_rect(ann.x1, ann.y1, bx, by, bw, bh)
        _draw_arrowhead(ctx, sx, sy, ann.x1, ann.y1, max(2.5, ann.thickness * 0.85), rgba)

        # Callout box background & colored border
        ctx.save()
        _rounded_rect(ctx, bx, by, bw, bh, 10.0)
        lum = 0.299 * rgba[0] + 0.587 * rgba[1] + 0.114 * rgba[2]
        if lum > 0.72:
            ctx.set_source_rgba(0.10, 0.12, 0.16, 0.92)
        else:
            ctx.set_source_rgba(1.0, 1.0, 1.0, 0.94)
        ctx.fill_preserve()
        ctx.set_source_rgba(*rgba)
        ctx.set_line_width(max(2.0, ann.thickness * 0.8))
        ctx.stroke()
        ctx.restore()

        pad_x = max(12.0, ann.font_size * 0.65)
        pad_y = max(8.0, ann.font_size * 0.45)
        text_rgba = (0.97, 0.98, 1.0, 1.0) if lum > 0.72 else (0.10, 0.12, 0.16, 1.0)
        _draw_text_lines(ctx, lines, bx + pad_x, by + pad_y, ann.font_size, line_h, text_rgba, shadow=False)


def render_annotations(ctx: cairo.Context, annotations: List[Annotation]) -> None:
    """Render all annotations in order."""
    for ann in annotations:
        render_annotation(ctx, ann)


def hit_test_annotation(ann: Annotation, x: float, y: float, tolerance: float = 12.0) -> bool:
    """Return True if `(x, y)` hits an annotation (for Select/Move tool)."""
    if ann.kind in ("pen", "highlighter"):
        return any(math.hypot(px - x, py - y) <= tolerance + ann.thickness for px, py in ann.points)
    if ann.kind == "text":
        lines = (ann.text or " ").splitlines() or [" "]
        w = max(40.0, max(len(l) for l in lines) * ann.font_size * 0.62)
        h = len(lines) * ann.font_size * 1.3
        return (ann.x1 - tolerance <= x <= ann.x1 + w + tolerance) and (
            ann.y1 - tolerance <= y <= ann.y1 + h + tolerance
        )
    if ann.kind == "callout":
        # Hit either the callout box around (x2, y2) or the anchor point (x1, y1)
        lines = (ann.text or "...").splitlines() or ["..."]
        w = max(56.0, max(len(l) for l in lines) * ann.font_size * 0.65 + 24.0)
        h = max(34.0, len(lines) * ann.font_size * 1.3 + 16.0)
        in_box = (ann.x2 - w / 2 - tolerance <= x <= ann.x2 + w / 2 + tolerance) and (
            ann.y2 - h / 2 - tolerance <= y <= ann.y2 + h / 2 + tolerance
        )
        near_anchor = math.hypot(ann.x1 - x, ann.y1 - y) <= tolerance * 1.5
        return in_box or near_anchor
    left = min(ann.x1, ann.x2) - tolerance
    right = max(ann.x1, ann.x2) + tolerance
    top = min(ann.y1, ann.y2) - tolerance
    bottom = max(ann.y1, ann.y2) + tolerance
    return left <= x <= right and top <= y <= bottom


def translate_annotation(ann: Annotation, dx: float, dy: float) -> None:
    """Move an annotation by `(dx, dy)` pixels."""
    if ann.points:
        ann.points = [(px + dx, py + dy) for px, py in ann.points]
    ann.x1 += dx
    ann.y1 += dy
    ann.x2 += dx
    ann.y2 += dy


def load_cairo_surface(image_path: Path) -> cairo.ImageSurface:
    """Load any Pillow-readable image into an owned ARGB32 Cairo ImageSurface."""
    with Image.open(image_path) as img:
        rgba = img.convert("RGBA")
        w, h = rgba.size
        # Pillow RGBA -> Cairo premultiplied/ARGB32 (little-endian BGRA)
        r, g, b, a = rgba.split()
        bgra = Image.merge("RGBA", (b, g, r, a))
        buf = bytearray(bgra.tobytes())
    src = cairo.ImageSurface.create_for_data(buf, cairo.FORMAT_ARGB32, w, h)
    owned = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    ctx = cairo.Context(owned)
    ctx.set_source_surface(src, 0, 0)
    ctx.paint()
    return owned


def export_annotated_image(
    base_image_path: Path,
    annotations: List[Annotation],
    output_path: Path,
    file_format: str = "png",
) -> Path:
    """Composite `annotations` onto `base_image_path` at full resolution and save."""
    surface = load_cairo_surface(base_image_path)
    ctx = cairo.Context(surface)
    render_annotations(ctx, annotations)
    surface.flush()

    output_path.parent.mkdir(parents=True, exist_ok=True)
    if file_format == "jpeg":
        w, h = surface.get_width(), surface.get_height()
        raw = bytes(surface.get_data())
        pil_bgra = Image.frombytes("RGBA", (w, h), raw)
        b, g, r, a = pil_bgra.split()
        pil_rgb = Image.merge("RGB", (r, g, b))
        pil_rgb.save(output_path, format="JPEG", quality=93)
    else:
        surface.write_to_png(str(output_path))
    return output_path
