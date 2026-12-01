"""SVG EPUB cover generation with WCAG-verified contrast and brand icon support."""

from __future__ import annotations

import base64
import html
from pathlib import Path
from typing import Any

from doxtr_theme_core import get_default_icon_path, get_highest_contrast_color

_SVG_WIDTH = 600
_SVG_HEIGHT = 900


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
