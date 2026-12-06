"""EPUB cover generation (raster PNG and SVG) with WCAG contrast and title-page support."""

from __future__ import annotations

import base64
import html
import io
import os
import re
from pathlib import Path
from typing import Any

from doxtr_theme_core import (
    collect_theme_fonts,
    get_default_icon_path,
    get_highest_contrast_color,
)

_SVG_WIDTH = 600
_SVG_HEIGHT = 900

_IMAGE_COVER_WIDTH = 1240
_IMAGE_COVER_HEIGHT = 1754
_FALLBACK_COVER_WIDTH = 1200
_FALLBACK_COVER_HEIGHT = 1800

_SYSTEM_FONT_CANDIDATES: dict[tuple[bool, bool, bool], tuple[str, ...]] = {
    # (bold, italic, mono)
    (False, False, False): (
        "/usr/share/fonts/fonts-go/Go-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    ),
    (True, False, False): (
        "/usr/share/fonts/fonts-go/Go-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ),
    (False, True, False): (
        "/usr/share/fonts/fonts-go/Go-Italic.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Oblique.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Italic.ttf",
    ),
    (True, True, False): (
        "/usr/share/fonts/fonts-go/Go-Bold-Italic.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-BoldOblique.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-BoldItalic.ttf",
    ),
    (False, False, True): (
        "/usr/share/fonts/fonts-go/Go-Mono.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf",
    ),
    (True, False, True): (
        "/usr/share/fonts/fonts-go/Go-Mono-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationMono-Bold.ttf",
    ),
}


def _wrap_text(text: str, max_chars: int = 22, max_lines: int = 4) -> list[str]:
    words = text.strip().split()
    if not words:
        return ["Documentation"]
    lines: list[str] = []
    cur = ""
    for word in words:
        cand = f"{cur} {word}".strip() if cur else word
        if len(cand) <= max_chars or not cur:
            cur = cand
        else:
            lines.append(cur)
            cur = word
            if len(lines) >= max_lines - 1:
                break
    if len(lines) < max_lines and cur:
        lines.append(cur)
    return lines[:max_lines]


def _encode_png_data_uri(icon_path: Path | None) -> str:
    if icon_path is None or not icon_path.is_file():
        return ""
    suffix = icon_path.suffix.lower()
    mime = (
        "image/png"
        if suffix == ".png"
        else (
            "image/jpeg"
            if suffix in {".jpg", ".jpeg"}
            else ("image/svg+xml" if suffix == ".svg" else "")
        )
    )
    if not mime:
        return ""
    payload = base64.b64encode(icon_path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{payload}"


def generate_epub_cover_svg(
    *,
    title: str,
    subtitle: str = "",
    author: str = "",
    version: str = "",
    background_color: str = "#183060",
    surface_color: str = "#243B6B",
    accent_color: str = "#78D8F0",
    title_color: str = "#FFFFFF",
    muted_color: str = "#CBD5E1",
    heading_font: str = "sans-serif",
    body_font: str = "sans-serif",
    mono_font: str = "monospace",
    icon_path: Path | None = None,
    wcag_level: float = 4.5,
) -> str:
    """Render a valid 600x900 SVG EPUB cover with WCAG AA verified text colors."""
    safe_title_color = (
        get_highest_contrast_color(title_color, background_color, target="foreground", wcag_level=wcag_level)
        or "#FFFFFF"
    )
    safe_sub_color = (
        get_highest_contrast_color(accent_color, background_color, target="foreground", wcag_level=wcag_level)
        or safe_title_color
    )
    safe_muted_color = (
        get_highest_contrast_color(muted_color, background_color, target="foreground", wcag_level=wcag_level)
        or safe_title_color
    )

    resolved_icon = icon_path
    if resolved_icon is None:
        try:
            resolved_icon = get_default_icon_path()
        except FileNotFoundError:
            resolved_icon = None
    icon_uri = _encode_png_data_uri(resolved_icon)
    heading_attr = html.escape(heading_font or "sans-serif", quote=True)
    body_attr = html.escape(body_font or "sans-serif", quote=True)
    mono_attr = html.escape(mono_font or "monospace", quote=True)

    title_lines = _wrap_text(title or "Documentation", max_chars=22, max_lines=4)
    title_start_y = 320
    line_step = 54
    title_tspans = "\n".join(
        f'    <text x="56" y="{title_start_y + idx * line_step}" '
        f'font-family="{heading_attr}" font-size="42" font-weight="700" '
        f'fill="{safe_title_color}">{html.escape(line, quote=True)}</text>'
        for idx, line in enumerate(title_lines)
    )

    sub_y = title_start_y + len(title_lines) * line_step + 24
    sub_el = (
        f'  <text x="56" y="{sub_y}" font-family="{heading_attr}" font-size="22" font-weight="500" '
        f'fill="{safe_sub_color}">{html.escape(subtitle, quote=True)}</text>'
        if subtitle.strip()
        else ""
    )
    icon_el = (
        f'  <image x="56" y="72" width="84" height="84" '
        f'href="{icon_uri}" xlink:href="{icon_uri}" preserveAspectRatio="xMidYMid meet" />'
        if icon_uri
        else ""
    )
    author_el = (
        f'  <text x="56" y="796" font-family="{body_attr}" font-size="20" font-weight="600" '
        f'fill="{safe_title_color}">{html.escape(author, quote=True)}</text>'
        if author.strip()
        else ""
    )
    ver_el = (
        f'  <text x="56" y="832" font-family="{mono_attr}" font-size="16" '
        f'fill="{safe_muted_color}">{html.escape(version, quote=True)}</text>'
        if version.strip()
        else ""
    )

    return f"""<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg"
     xmlns:xlink="http://www.w3.org/1999/xlink"
     width="{_SVG_WIDTH}" height="{_SVG_HEIGHT}" viewBox="0 0 {_SVG_WIDTH} {_SVG_HEIGHT}">
  <rect x="0" y="0" width="{_SVG_WIDTH}" height="{_SVG_HEIGHT}" fill="{background_color}" />
  <rect x="0" y="0" width="18" height="{_SVG_HEIGHT}" fill="{accent_color}" />
  <rect x="40" y="44" width="520" height="812" rx="14" fill="{surface_color}" opacity="0.32" />
  <rect x="56" y="218" width="120" height="6" rx="3" fill="{accent_color}" />
{icon_el}
{title_tspans}
{sub_el}
{author_el}
{ver_el}
</svg>
"""


def build_cover_svg_from_config(
    config: Any,
    light_palette: dict[str, str],
    dark_palette: dict[str, str],
    *,
    scheme: str = "auto",
    icon_path: Path | None = None,
    wcag_level: float = 4.5,
    spec: Any = None,
) -> str:
    """Create SVG cover markup from Sphinx config + resolved brand palettes."""
    if spec is None:
        from doxtr_theme_core import get_active_theme

        spec = get_active_theme(config)

    custom_style = dict(getattr(config, "doxtr_epub_cover_style", None) or {})
    use_dark = scheme == "dark"
    base = dark_palette if use_dark else light_palette
    is_non_core = spec is not None and getattr(spec, "name", "core") != "core"

    default_bg = base.get("page", "#1A1721") if use_dark else (base.get("primary", "#141A29") if is_non_core else "#141A29")
    bg = str(custom_style.get("background_color") or default_bg)
    surface = str(custom_style.get("surface_color") or base.get("surface", "#24304A"))
    accent = str(custom_style.get("accent_color") or base.get("accent") or base.get("primary") or "#78D8F0")
    title_col = str(custom_style.get("title_color") or (base.get("text") if (use_dark or is_non_core) else "#FFFFFF") or "#FFFFFF")
    muted_col = str(custom_style.get("muted_color") or base.get("text_muted") or "#CBD5E1")

    project = str(getattr(config, "project", "") or "Documentation")
    author = str(getattr(config, "author", "") or "")
    rel = str(getattr(config, "release", "") or getattr(config, "version", "") or "")
    version_label = f"Release {rel}" if rel else ""
    brand_tagline = str(getattr(getattr(spec, "branding", None), "tagline", "") or "")
    subtitle = str(custom_style.get("subtitle") or brand_tagline or "")

    fonts = getattr(spec, "fonts", None)
    heading_font = str(getattr(fonts, "css_heading_stack", None) or getattr(fonts, "sans_font", None) or "sans-serif")
    body_font = str(getattr(fonts, "css_body_stack", None) or getattr(fonts, "main_font", None) or "sans-serif")
    mono_font = str(getattr(fonts, "css_mono_stack", None) or getattr(fonts, "mono_font", None) or "monospace")

    return generate_epub_cover_svg(
        title=project,
        subtitle=subtitle,
        author=author,
        version=version_label,
        background_color=bg,
        surface_color=surface,
        accent_color=accent,
        title_color=title_col,
        muted_color=muted_col,
        heading_font=heading_font,
        body_font=body_font,
        mono_font=mono_font,
        icon_path=icon_path,
        wcag_level=wcag_level,
    )


def _normalize_hex(raw: str | None) -> str | None:
    if not raw or not isinstance(raw, str):
        return None
    s = raw.strip()
    if re.fullmatch(r"#[0-9a-fA-F]{6}", s):
        return s.upper()
    if re.fullmatch(r"#[0-9a-fA-F]{3}", s):
        return f"#{s[1]*2}{s[2]*2}{s[3]*2}".upper()
    return None


def _hex_to_rgb_tuple(hex_color: str) -> tuple[int, int, int]:
    clean = (_normalize_hex(hex_color) or "#183060").lstrip("#")
    return int(clean[0:2], 16), int(clean[2:4], 16), int(clean[4:6], 16)


def sample_png_corner_hex(png_bytes: bytes, fallback: str = "#111015") -> str:
    """Return #RRGGBB color of pixel (0, 0) from encoded PNG bytes."""
    if not png_bytes:
        return fallback
    try:
        from PIL import Image

        with Image.open(io.BytesIO(png_bytes)) as im:
            r, g, b = im.convert("RGB").getpixel((0, 0))
            return f"#{r:02X}{g:02X}{b:02X}"
    except Exception:
        return fallback


def resolve_title_page_entry(
    config: Any,
    *,
    use_dark: bool = False,
) -> dict[str, Any]:
    """Return the active light/dark ``doxtr_title_page`` dictionary if configured."""
    raw = getattr(config, "doxtr_title_page", None)
    if not isinstance(raw, dict) or not raw:
        return {}
    if "light" in raw or "dark" in raw:
        primary_key = "dark" if use_dark else "light"
        fallback_key = "light" if use_dark else "dark"
        primary = raw.get(primary_key)
        fallback = raw.get(fallback_key)
        merged: dict[str, Any] = {}
        if isinstance(fallback, dict):
            merged.update(fallback)
        if isinstance(primary, dict):
            merged.update(primary)
        return merged
    return dict(raw)


def has_distinct_dark_title_page(
    config: Any,
    *,
    confdir: Path | str | None = None,
) -> bool:
    """Return True when ``doxtr_title_page`` configures a distinct dark variant."""
    raw = getattr(config, "doxtr_title_page", None)
    if not isinstance(raw, dict):
        return False
    dark_entry = raw.get("dark")
    light_entry = raw.get("light")
    if not isinstance(dark_entry, dict) or not dark_entry:
        return False
    if not isinstance(light_entry, dict):
        return bool(dark_entry.get("background_image") or dark_entry.get("page_color"))
    for key in ("background_image", "page_color", "color_opacity", "subtitle"):
        if dark_entry.get(key) != light_entry.get(key):
            if key == "background_image" and dark_entry.get(key):
                resolved = resolve_asset_path(dark_entry.get(key), confdir=confdir)
                if resolved is not None:
                    return True
            elif dark_entry.get(key) is not None:
                return True
    return False


def resolve_asset_path(raw_path: Any, *, confdir: Path | str | None = None) -> Path | None:
    """Resolve an asset file path relative to ``confdir`` or directly if absolute."""
    if not raw_path or not isinstance(raw_path, str):
        return None
    cand = Path(raw_path.strip())
    if cand.is_file():
        return cand
    if confdir:
        base = Path(str(confdir))
        rel = base / cand
        if rel.is_file():
            return rel
        src_rel = base / "source" / cand
        if src_rel.is_file():
            return src_rel
    return None


def resolve_dd_color(
    raw: Any,
    palette: dict[str, str],
    *,
    spec: Any = None,
    use_dark: bool = False,
) -> str | None:
    """Resolve literal hex or ``dd:<key>`` palette/swatch references."""
    if not raw or not isinstance(raw, str):
        return None
    direct = _normalize_hex(raw)
    if direct:
        return direct
    token = raw.strip()
    if token.lower().startswith("dd:"):
        token = token[3:].strip()
    norm_key = token.lower().replace("-", "_")
    for candidate_key in (token, norm_key):
        val = palette.get(candidate_key)
        if isinstance(val, str):
            norm_hex = _normalize_hex(val)
            if norm_hex:
                return norm_hex
    if spec is not None:
        pal_obj = getattr(spec, "dark" if use_dark else "light", None)
        extra = getattr(pal_obj, "extra", None) or {}
        if isinstance(extra, dict):
            for candidate_key in (token, norm_key):
                val = extra.get(candidate_key)
                norm_hex = _normalize_hex(val) if isinstance(val, str) else None
                if norm_hex:
                    return norm_hex
    return None


def load_pillow_font(
    config: Any = None,
    confdir: Path | str | None = None,
    spec: Any = None,
    *,
    bold: bool = False,
    italic: bool = False,
    mono: bool = False,
    size: int = 48,
) -> Any:
    """Load the best matching bundled TTF/OTF font for Pillow cover rendering."""
    from PIL import ImageFont

    font_size = max(10, int(size))
    registered = []
    if config is not None or spec is not None:
        try:
            registered = collect_theme_fonts(config, confdir=confdir, spec=spec)
        except Exception:
            registered = []

    if mono:
        desired_keys = (
            ("bold_italic", "bold", "italic", "upright")
            if (bold and italic)
            else (("bold", "upright") if bold else (("italic", "upright") if italic else ("upright",)))
        )
    elif bold and italic:
        desired_keys = ("bold_italic", "bold", "italic", "upright")
    elif bold:
        desired_keys = ("bold", "upright")
    elif italic:
        desired_keys = ("italic", "upright")
    else:
        desired_keys = ("upright", "bold")

    # Prefer mono family when mono=True, else sans/non-mono family first
    ordered_entries = sorted(
        registered,
        key=lambda e: (0 if (mono == ("mono" in str(e.get("name", "")).lower())) else 1),
    )
    for entry in ordered_entries:
        fdir = entry.get("fonts_dir")
        if not fdir:
            continue
        base_dir = Path(str(fdir))
        for key in desired_keys:
            fname = entry.get(key)
            if not fname:
                continue
            fpath = base_dir / str(fname)
            if fpath.is_file() and fpath.suffix.lower() in {".ttf", ".otf"}:
                try:
                    return ImageFont.truetype(str(fpath), size=font_size)
                except OSError:
                    continue
        # Fallback to extra_faces if present
        for extra in entry.get("extra_faces") or ():
            fname = extra.get("file") if isinstance(extra, dict) else None
            if not fname:
                continue
            fpath = base_dir / str(fname)
            if fpath.is_file() and fpath.suffix.lower() in {".ttf", ".otf"}:
                try:
                    return ImageFont.truetype(str(fpath), size=font_size)
                except OSError:
                    continue

    sys_key = (bool(bold), bool(italic), bool(mono))
    for sys_path in _SYSTEM_FONT_CANDIDATES.get(sys_key, ()) + _SYSTEM_FONT_CANDIDATES[(False, False, False)]:
        if os.path.isfile(sys_path):
            try:
                return ImageFont.truetype(sys_path, size=font_size)
            except OSError:
                continue

    return ImageFont.load_default()


def average_image_region_hex(img: Any, box: tuple[int, int, int, int]) -> str:
    """Return average #RRGGBB color inside ``box`` on a Pillow Image."""
    w, h = img.size
    x0 = max(0, min(w - 1, int(box[0])))
    y0 = max(0, min(h - 1, int(box[1])))
    x1 = max(x0 + 1, min(w, int(box[2])))
    y1 = max(y0 + 1, min(h, int(box[3])))
    crop = img.crop((x0, y0, x1, y1)).convert("RGB")
    small = crop.resize((16, 16))
    raw = small.tobytes()
    n = max(1, len(raw) // 3)
    r = sum(raw[0::3]) // n
    g = sum(raw[1::3]) // n
    b = sum(raw[2::3]) // n
    return f"#{r:02X}{g:02X}{b:02X}"


def _wrap_pixel_lines(
    draw: Any,
    text: str,
    font: Any,
    max_width: int,
    *,
    max_lines: int = 3,
    fallback_text: str = "Documentation",
) -> list[str]:
    words = (text or "").strip().split()
    if not words:
        return [fallback_text] if fallback_text else []
    lines: list[str] = []
    cur = ""
    for word in words:
        cand = f"{cur} {word}".strip() if cur else word
        if draw.textlength(cand, font=font) <= max_width or not cur:
            cur = cand
        else:
            lines.append(cur)
            cur = word
            if len(lines) >= max_lines - 1:
                break
    if len(lines) < max_lines and cur:
        lines.append(cur)
    return lines[:max_lines]


def _draw_aligned_lines(
    draw: Any,
    lines: list[str],
    *,
    anchor_x: int,
    start_y: int,
    line_step: int,
    font: Any,
    fill: tuple[int, int, int],
    align: str = "right",
) -> int:
    y = start_y
    for line in lines:
        line_w = draw.textlength(line, font=font)
        if align == "right":
            x = anchor_x - line_w
        elif align == "center":
            x = anchor_x - line_w / 2.0
        else:
            x = float(anchor_x)
        draw.text((x, y), line, font=font, fill=fill)
        y += line_step
    return y


def _render_background_image_cover_png(
    *,
    background_image_path: Path,
    title: str,
    subtitle: str,
    author: str,
    version: str,
    tint_color: str | None,
    tint_opacity: float,
    title_color: str,
    accent_color: str,
    muted_color: str,
    config: Any,
    confdir: Path | str | None,
    spec: Any,
    wcag_level: float,
) -> tuple[bytes, int, int]:
    from PIL import Image, ImageDraw, ImageOps

    width, height = _IMAGE_COVER_WIDTH, _IMAGE_COVER_HEIGHT
    with Image.open(background_image_path) as src:
        canvas = ImageOps.fit(src.convert("RGBA"), (width, height), method=Image.Resampling.LANCZOS)

    alpha_clamped = max(0.0, min(1.0, float(tint_opacity or 0.0)))
    if tint_color and alpha_clamped > 0.0:
        tr, tg, tb = _hex_to_rgb_tuple(tint_color)
        overlay = Image.new("RGBA", (width, height), (tr, tg, tb, round(alpha_clamped * 255)))
        canvas = Image.alpha_composite(canvas, overlay)

    canvas_rgb = canvas.convert("RGB")
    draw = ImageDraw.Draw(canvas_rgb)

    backdrop_hex = average_image_region_hex(canvas_rgb, (220, 120, width - 80, 560))
    safe_title_hex = (
        get_highest_contrast_color(title_color, backdrop_hex, target="foreground", wcag_level=wcag_level)
        or title_color
    )
    safe_sub_hex = (
        get_highest_contrast_color(accent_color, backdrop_hex, target="foreground", wcag_level=wcag_level)
        or safe_title_hex
    )
    safe_muted_hex = (
        get_highest_contrast_color(muted_color, backdrop_hex, target="foreground", wcag_level=wcag_level)
        or safe_title_hex
    )

    title_font = load_pillow_font(config, confdir, spec, bold=True, size=74)
    sub_font = load_pillow_font(config, confdir, spec, bold=False, size=34)
    rel_font = load_pillow_font(config, confdir, spec, italic=True, size=28)
    author_font = load_pillow_font(config, confdir, spec, bold=True, size=34)

    right_x = width - 92
    max_w = width - 220

    title_lines = _wrap_pixel_lines(draw, title or "Documentation", title_font, max_w, max_lines=3)
    y = _draw_aligned_lines(
        draw,
        title_lines,
        anchor_x=right_x,
        start_y=154,
        line_step=88,
        font=title_font,
        fill=_hex_to_rgb_tuple(safe_title_hex),
        align="right",
    )

    if subtitle.strip():
        y += 8
        sub_lines = _wrap_pixel_lines(draw, subtitle, sub_font, max_w, max_lines=2, fallback_text="")
        y = _draw_aligned_lines(
            draw,
            sub_lines,
            anchor_x=right_x,
            start_y=y,
            line_step=44,
            font=sub_font,
            fill=_hex_to_rgb_tuple(safe_sub_hex),
            align="right",
        )

    y += 14
    rule_w = 220
    draw.rounded_rectangle(
        [right_x - rule_w, y, right_x, y + 5],
        radius=2,
        fill=_hex_to_rgb_tuple(safe_sub_hex),
    )
    y += 28

    if version.strip():
        y = _draw_aligned_lines(
            draw,
            [version],
            anchor_x=right_x,
            start_y=y,
            line_step=38,
            font=rel_font,
            fill=_hex_to_rgb_tuple(safe_muted_hex),
            align="right",
        )
        y += 4

    if author.strip():
        _draw_aligned_lines(
            draw,
            [author],
            anchor_x=right_x,
            start_y=y,
            line_step=42,
            font=author_font,
            fill=_hex_to_rgb_tuple(safe_title_hex),
            align="right",
        )

    buf = io.BytesIO()
    canvas_rgb.save(buf, format="PNG", optimize=True)
    return buf.getvalue(), width, height


def generate_epub_cover_png(
    *,
    title: str,
    subtitle: str = "",
    author: str = "",
    version: str = "",
    background_color: str = "#183060",
    surface_color: str = "#243B6B",
    accent_color: str = "#78D8F0",
    title_color: str = "#FFFFFF",
    muted_color: str = "#CBD5E1",
    icon_path: Path | None = None,
    wcag_level: float = 4.5,
    config: Any = None,
    confdir: Path | str | None = None,
    spec: Any = None,
) -> tuple[bytes, int, int]:
    """Render a crisp 1200x1800 branded PNG EPUB cover with WCAG contrast."""
    from PIL import Image, ImageDraw

    width, height = _FALLBACK_COVER_WIDTH, _FALLBACK_COVER_HEIGHT
    safe_bg = _normalize_hex(background_color) or "#183060"
    safe_surface = _normalize_hex(surface_color) or "#243B6B"
    safe_accent = _normalize_hex(accent_color) or "#78D8F0"

    safe_title_hex = (
        get_highest_contrast_color(title_color, safe_bg, target="foreground", wcag_level=wcag_level)
        or "#FFFFFF"
    )
    safe_sub_hex = (
        get_highest_contrast_color(safe_accent, safe_bg, target="foreground", wcag_level=wcag_level)
        or safe_title_hex
    )
    safe_muted_hex = (
        get_highest_contrast_color(muted_color, safe_bg, target="foreground", wcag_level=wcag_level)
        or safe_title_hex
    )

    canvas = Image.new("RGBA", (width, height), _hex_to_rgb_tuple(safe_bg) + (255,))
    sr, sg, sb = _hex_to_rgb_tuple(safe_surface)
    panel = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    panel_draw = ImageDraw.Draw(panel)
    panel_draw.rounded_rectangle(
        [80, 88, width - 80, height - 88],
        radius=28,
        fill=(sr, sg, sb, 82),
    )
    canvas = Image.alpha_composite(canvas, panel)

    resolved_icon = icon_path
    if resolved_icon is None:
        try:
            resolved_icon = get_default_icon_path()
        except FileNotFoundError:
            resolved_icon = None
    if resolved_icon is not None and resolved_icon.is_file() and resolved_icon.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}:
        try:
            with Image.open(resolved_icon) as icon_img:
                icon_rgba = icon_img.convert("RGBA")
                icon_rgba.thumbnail((168, 168), Image.Resampling.LANCZOS)
                canvas.alpha_composite(icon_rgba, (112, 144))
        except Exception:
            pass

    canvas_rgb = canvas.convert("RGB")
    draw = ImageDraw.Draw(canvas_rgb)

    # Left vertical brand stripe + horizontal accent bar
    draw.rectangle([0, 0, 36, height], fill=_hex_to_rgb_tuple(safe_accent))
    draw.rounded_rectangle([112, 436, 352, 448], radius=6, fill=_hex_to_rgb_tuple(safe_accent))

    title_font = load_pillow_font(config, confdir, spec, bold=True, size=84)
    sub_font = load_pillow_font(config, confdir, spec, bold=False, size=42)
    author_font = load_pillow_font(config, confdir, spec, bold=True, size=38)
    ver_font = load_pillow_font(config, confdir, spec, mono=True, size=32)

    title_lines = _wrap_pixel_lines(draw, title or "Documentation", title_font, width - 224, max_lines=4)
    y = _draw_aligned_lines(
        draw,
        title_lines,
        anchor_x=112,
        start_y=640,
        line_step=104,
        font=title_font,
        fill=_hex_to_rgb_tuple(safe_title_hex),
        align="left",
    )

    if subtitle.strip():
        sub_lines = _wrap_pixel_lines(draw, subtitle, sub_font, width - 224, max_lines=3, fallback_text="")
        _draw_aligned_lines(
            draw,
            sub_lines,
            anchor_x=112,
            start_y=y + 24,
            line_step=54,
            font=sub_font,
            fill=_hex_to_rgb_tuple(safe_sub_hex),
            align="left",
        )

    if author.strip():
        _draw_aligned_lines(
            draw,
            [author],
            anchor_x=112,
            start_y=height - 220,
            line_step=46,
            font=author_font,
            fill=_hex_to_rgb_tuple(safe_title_hex),
            align="left",
        )
    if version.strip():
        _draw_aligned_lines(
            draw,
            [version],
            anchor_x=112,
            start_y=height - 152,
            line_step=40,
            font=ver_font,
            fill=_hex_to_rgb_tuple(safe_muted_hex),
            align="left",
        )

    buf = io.BytesIO()
    canvas_rgb.save(buf, format="PNG", optimize=True)
    return buf.getvalue(), width, height


def build_cover_png_from_config(
    config: Any,
    light_palette: dict[str, str],
    dark_palette: dict[str, str],
    *,
    scheme: str = "auto",
    confdir: Path | str | None = None,
    icon_path: Path | None = None,
    wcag_level: float = 4.5,
    spec: Any = None,
    force_dark: bool | None = None,
) -> tuple[bytes, int, int]:
    """Render raster PNG EPUB cover from ``doxtr_title_page`` or brand palette."""
    if spec is None:
        from doxtr_theme_core import get_active_theme

        spec = get_active_theme(config)

    use_dark = (scheme == "dark") if force_dark is None else bool(force_dark)
    base = dark_palette if use_dark else light_palette
    title_entry = resolve_title_page_entry(config, use_dark=use_dark)
    custom_style = dict(getattr(config, "doxtr_epub_cover_style", None) or {})

    project = str(getattr(config, "project", "") or "Documentation")
    author = str(getattr(config, "author", "") or "")
    rel = str(getattr(config, "release", "") or getattr(config, "version", "") or "")
    version_label = f"Release {rel}" if rel else ""
    brand_tagline = str(getattr(getattr(spec, "branding", None), "tagline", "") or "")
    subtitle = str(
        title_entry.get("subtitle")
        or custom_style.get("subtitle")
        or brand_tagline
        or ""
    )

    bg_img_path = resolve_asset_path(title_entry.get("background_image"), confdir=confdir)
    if bg_img_path is not None:
        tint_hex = resolve_dd_color(title_entry.get("page_color"), base, spec=spec, use_dark=use_dark)
        try:
            tint_opacity = float(title_entry.get("color_opacity") or 0.0)
        except (TypeError, ValueError):
            tint_opacity = 0.0
        title_col = str(custom_style.get("title_color") or base.get("primary") or base.get("text") or "#111318")
        accent_col = str(custom_style.get("accent_color") or base.get("accent") or base.get("secondary") or title_col)
        muted_col = str(custom_style.get("muted_color") or base.get("text_muted") or base.get("text") or title_col)
        return _render_background_image_cover_png(
            background_image_path=bg_img_path,
            title=project,
            subtitle=subtitle,
            author=author,
            version=version_label,
            tint_color=tint_hex,
            tint_opacity=tint_opacity,
            title_color=title_col,
            accent_color=accent_col,
            muted_color=muted_col,
            config=config,
            confdir=confdir,
            spec=spec,
            wcag_level=wcag_level,
        )

    is_non_core = spec is not None and getattr(spec, "name", "core") != "core"
    default_bg = (
        base.get("page", "#1A1721")
        if use_dark
        else (base.get("primary", "#141A29") if is_non_core else "#141A29")
    )
    bg = str(custom_style.get("background_color") or default_bg)
    surface = str(custom_style.get("surface_color") or base.get("surface", "#24304A"))
    accent = str(custom_style.get("accent_color") or base.get("accent") or base.get("primary") or "#78D8F0")
    title_col = str(
        custom_style.get("title_color")
        or (base.get("text") if (use_dark or is_non_core) else "#FFFFFF")
        or "#FFFFFF"
    )
    muted_col = str(custom_style.get("muted_color") or base.get("text_muted") or "#CBD5E1")

    return generate_epub_cover_png(
        title=project,
        subtitle=subtitle,
        author=author,
        version=version_label,
        background_color=bg,
        surface_color=surface,
        accent_color=accent,
        title_color=title_col,
        muted_color=muted_col,
        icon_path=icon_path,
        wcag_level=wcag_level,
        config=config,
        confdir=confdir,
        spec=spec,
    )
