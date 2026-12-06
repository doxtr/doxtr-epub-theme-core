"""EPUB3 XHTML & OPUB manifest post-processing (full-screen part dividers, table hints, OPF properties)."""

from __future__ import annotations

import html
import os
import re
import shutil
import urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from sphinx.util import logging

from doxtr_theme_core import get_highest_contrast_color

from .cover import average_image_region_hex, resolve_asset_path

logger = logging.getLogger(__name__)

_OPF_NS = "http://www.idpf.org/2007/opf"
_DC_NS = "http://purl.org/dc/elements/1.1/"

_HERO_IMG_CLASSES = frozenset({"dox-part-hero", "doxtr-epub-fullscreen-divider"})
_SKIP_DIVIDER_XHTML = frozenset({"epub-cover.xhtml", "nav.xhtml", "genindex.xhtml", "search.xhtml"})
_SKIP_TABLE_HINT_XHTML = frozenset({"epub-cover.xhtml", "nav.xhtml"})
_SKIP_TABLE_CLASSES = frozenset(
    {
        "indextable",
        "modindextable",
        "contentstable",
        "need",
        "footnote",
        "citation",
        "field-list",
        "option-list",
        "docutils-field-list",
        "doto-calendar-grid",
        "doxtr-no-table-hint",
    }
)

_RE_ABS_LINK_CSS = re.compile(
    r"""<link\b[^>]*\bhref\s*=\s*(["'])/[^"']*\1[^>]*/?>\s*""",
    re.IGNORECASE,
)
_RE_H1_BLOCK = re.compile(r"<h1\b([^>]*)>(.*?)</h1>", re.IGNORECASE | re.DOTALL)
_RE_TAG = re.compile(r"<[^>]+>")
_RE_HEADERLINK = re.compile(r"<a\b[^>]*\bheaderlink\b[^>]*>.*?</a>", re.IGNORECASE | re.DOTALL)
_RE_CLASS_ATTR = re.compile(r"""(\bclass\s*=\s*)(["'])([^"']*)\2""", re.IGNORECASE)
_RE_SRC_ATTR = re.compile(r"""\bsrc\s*=\s*(["'])([^"']+)\1""", re.IGNORECASE)
_RE_PART_HERO_TAG = re.compile(
    r"""(?:<a\b[^>]*>\s*)?<img\b[^>]*\bclass\s*=\s*(["'])[^"']*\b(?:dox-part-hero|doxtr-epub-fullscreen-divider)\b[^"']*\1[^>]*>(?:\s*</a>)?""",
    re.IGNORECASE | re.DOTALL,
)
_RE_EMPTY_P = re.compile(r"<p\b[^>]*>\s*</p>\s*", re.IGNORECASE)
_RE_TABLE_TOKEN = re.compile(r"<table\b[^>]*>|</table>", re.IGNORECASE)
_RE_SVG_PRESENT = re.compile(r"<svg\b", re.IGNORECASE)


def _to_roman(num: int) -> str:
    if num <= 0:
        return str(num)
    pairs = (
        (1000, "M"),
        (900, "CM"),
        (500, "D"),
        (400, "CD"),
        (100, "C"),
        (90, "XC"),
        (50, "L"),
        (40, "XL"),
        (10, "X"),
        (9, "IX"),
        (5, "V"),
        (4, "IV"),
        (1, "I"),
    )
    rem = num
    out: list[str] = []
    for val, sym in pairs:
        while rem >= val:
            out.append(sym)
            rem -= val
    return "".join(out)


def _plain_title_from_h1_inner(inner_html: str) -> str:
    cleaned = _RE_HEADERLINK.sub("", inner_html)
    cleaned = _RE_TAG.sub("", cleaned)
    return " ".join(html.unescape(cleaned).split())


def _wrap_svg_title_lines(text: str, max_chars: int = 20, max_lines: int = 3) -> list[str]:
    words = (text or "").strip().split()
    if not words:
        return []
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


def _get_image_dimensions(path: Path | None) -> tuple[int, int]:
    if path is None or not path.is_file():
        return 1240, 1754
    try:
        from PIL import Image

        with Image.open(path) as img:
            return img.size
    except Exception:
        return 1240, 1754


def _sample_part_header_backdrop(path: Path | None, fallback_bg: str) -> str:
    if path is None or not path.is_file():
        return fallback_bg
    try:
        from PIL import Image

        with Image.open(path) as img:
            w, h = img.size
            rgb = img.convert("RGB")
            return average_image_region_hex(
                rgb,
                (int(w * 0.16), int(h * 0.10), int(w * 0.84), int(h * 0.38)),
            )
    except Exception:
        return fallback_bg


def _copy_part_image_to_outdir(src_path: Path, out_images_dir: Path, xhtml_dir: Path) -> str:
    out_images_dir.mkdir(parents=True, exist_ok=True)
    dest = out_images_dir / src_path.name
    if not dest.is_file() or src_path.resolve() != dest.resolve():
        shutil.copy2(src_path, dest)
    return os.path.relpath(dest, xhtml_dir).replace(os.sep, "/")


def _resolve_root_part_doc_map(app: Any) -> dict[str, int]:
    env = getattr(app, "env", None)
    config = getattr(app, "config", None)
    if env is None:
        return {}
    toctree_includes = getattr(env, "toctree_includes", None) or {}
    root_doc = getattr(config, "root_doc", None) or getattr(config, "master_doc", None) or "index"
    top_docs = toctree_includes.get(root_doc) or []
    return {str(docname): idx for idx, docname in enumerate(top_docs, start=1)}


def _extract_part_config_images(
    app: Any,
    part_num: int | None,
) -> tuple[Path | None, Path | None]:
    if part_num is None:
        return None, None
    parts_cfg = getattr(getattr(app, "config", None), "doxtr_parts", None)
    if not isinstance(parts_cfg, dict) or not parts_cfg:
        return None, None
    confdir = getattr(app, "confdir", None)

    def _lookup_entry(bucket: Any) -> Path | None:
        if not isinstance(bucket, dict):
            return None
        entry = bucket.get(part_num) or bucket.get(str(part_num))
        if isinstance(entry, dict):
            return resolve_asset_path(entry.get("image") or entry.get("background_image"), confdir=confdir)
        if isinstance(entry, str):
            return resolve_asset_path(entry, confdir=confdir)
        return None

    light_src = _lookup_entry(parts_cfg.get("light"))
    dark_src = _lookup_entry(parts_cfg.get("dark"))
    return light_src, dark_src


def _sample_part_edge_hex(path: Path | None, fallback_bg: str) -> str:
    if path is None or not path.is_file():
        return fallback_bg
    try:
        from PIL import Image

        with Image.open(path) as img:
            r, g, b = img.convert("RGB").getpixel((0, 0))
            return f"#{r:02X}{g:02X}{b:02X}"
    except Exception:
        return fallback_bg


def _build_part_divider_svg(
    *,
    rel_href: str,
    width: int,
    height: int,
    title: str,
    part_num: int | None,
    palette: dict[str, str],
    backdrop_hex: str,
    edge_bg_hex: str,
    heading_font: str,
    wcag_level: float,
    extra_class: str = "",
) -> str:
    safe_title_col = (
        get_highest_contrast_color(
            palette.get("primary") or palette.get("text") or "#183060",
            backdrop_hex,
            target="foreground",
            wcag_level=wcag_level,
        )
        or "#183060"
    )
    safe_accent_col = (
        get_highest_contrast_color(
            palette.get("accent") or palette.get("primary") or safe_title_col,
            backdrop_hex,
            target="foreground",
            wcag_level=wcag_level,
        )
        or safe_title_col
    )
    scale = width / 1240.0
    font_attr = html.escape(heading_font or "sans-serif", quote=True)
    href_esc = html.escape(rel_href, quote=True)
    cls_attr = f"doxtr-epub-part-svg {extra_class}".strip()

    svg_elems: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg"',
        f'     xmlns:xlink="http://www.w3.org/1999/xlink"',
        f'     class="{cls_attr}"',
        f'     viewBox="0 0 {width} {height}"',
        f'     width="100%" height="100%"',
        f'     preserveAspectRatio="xMidYMid meet">',
        f'  <rect x="0" y="0" width="{width}" height="{height}" fill="{html.escape(edge_bg_hex, quote=True)}" />',
        f'  <image x="0" y="0" width="{width}" height="{height}" '
        f'href="{href_esc}" xlink:href="{href_esc}" preserveAspectRatio="xMidYMid slice" />',
    ]

    cx = width / 2.0
    if part_num is not None:
        kicker_y = round(height * 0.145)
        kicker_size = max(20, round(30 * scale))
        svg_elems.append(
            f'  <text x="{cx:.1f}" y="{kicker_y}" text-anchor="middle" '
            f'font-family="{font_attr}" font-size="{kicker_size}" font-weight="700" '
            f'letter-spacing="4" fill="{safe_accent_col}">PART {_to_roman(part_num)}</text>'
        )

    bar_w = max(64, round(104 * scale))
    bar_h = max(4, round(6 * scale))
    bar_y = round(height * 0.168)
    svg_elems.append(
        f'  <rect x="{cx - bar_w / 2.0:.1f}" y="{bar_y}" width="{bar_w}" height="{bar_h}" '
        f'rx="{bar_h // 2}" fill="{safe_accent_col}" />'
    )

    title_lines = _wrap_svg_title_lines(title, max_chars=20, max_lines=3)
    title_size = max(36, round(72 * scale))
    line_step = max(44, round(88 * scale))
    start_y = round(height * 0.232)
    for idx, line in enumerate(title_lines):
        ty = start_y + idx * line_step
        svg_elems.append(
            f'  <text x="{cx:.1f}" y="{ty}" text-anchor="middle" '
            f'font-family="{font_attr}" font-size="{title_size}" font-weight="700" '
            f'fill="{safe_title_col}">{html.escape(line, quote=False)}</text>'
        )

    svg_elems.append("</svg>")
    return "\n".join(svg_elems)


def _add_sr_class_to_h1(h1_tag: str) -> str:
    m = _RE_CLASS_ATTR.search(h1_tag)
    if m:
        classes = m.group(3).split()
        if "doxtr-epub-part-heading-sr" not in classes:
            classes.append("doxtr-epub-part-heading-sr")
        return h1_tag[: m.start()] + f'{m.group(1)}"{" ".join(classes)}"' + h1_tag[m.end() :]
    return re.sub(r"<h1\b", '<h1 class="doxtr-epub-part-heading-sr"', h1_tag, count=1, flags=re.IGNORECASE)


def transform_epub_part_dividers(
    app: Any,
    light_pal: dict[str, str],
    dark_pal: dict[str, str],
    *,
    scheme: str = "auto",
    wcag_level: float = 4.5,
    spec: Any = None,
) -> int:
    """Upgrade EPUB part/section divider pages to full-screen layered vector SVGs."""
    outdir = Path(app.outdir)
    part_doc_map = _resolve_root_part_doc_map(app)
    heading_font = str(getattr(getattr(spec, "fonts", None), "css_heading_stack", None) or "sans-serif")
    touched = 0

    for xhtml_path in sorted(outdir.rglob("*.xhtml")):
        if xhtml_path.name in _SKIP_DIVIDER_XHTML:
            continue
        rel_doc = xhtml_path.relative_to(outdir).with_suffix("").as_posix()
        part_num = part_doc_map.get(rel_doc)

        text = xhtml_path.read_text(encoding="utf-8", errors="ignore")
        if "doxtr-epub-part-divider" in text:
            continue

        hero_matches = list(
            re.finditer(
                r'<img\b[^>]*\bclass\s*=\s*(["\'])[^"\']*\b(?:dox-part-hero|doxtr-epub-fullscreen-divider)\b[^"\']*\1[^>]*>',
                text,
                re.IGNORECASE | re.DOTALL,
            )
        )
        cfg_light_src, cfg_dark_src = _extract_part_config_images(app, part_num)

        if not hero_matches and cfg_light_src is None and cfg_dark_src is None:
            continue

        light_href: str | None = None
        dark_href: str | None = None
        light_file: Path | None = None
        dark_file: Path | None = None

        for hm in hero_matches:
            tag = hm.group(0)
            src_m = _RE_SRC_ATTR.search(tag)
            if not src_m:
                continue
            raw_href = urllib.parse.unquote(src_m.group(2))
            resolved_img = (xhtml_path.parent / raw_href).resolve()
            cls_m = _RE_CLASS_ATTR.search(tag)
            cls_tokens = set((cls_m.group(3) if cls_m else "").split())
            if "doxtr-img-dark" in cls_tokens:
                dark_href = src_m.group(2)
                dark_file = resolved_img if resolved_img.is_file() else dark_file
            else:
                light_href = src_m.group(2)
                light_file = resolved_img if resolved_img.is_file() else light_file

        out_images_dir = outdir / "_images"
        if light_href is None and cfg_light_src is not None:
            light_href = _copy_part_image_to_outdir(cfg_light_src, out_images_dir, xhtml_path.parent)
            light_file = out_images_dir / cfg_light_src.name
        if dark_href is None and cfg_dark_src is not None:
            dark_href = _copy_part_image_to_outdir(cfg_dark_src, out_images_dir, xhtml_path.parent)
            dark_file = out_images_dir / cfg_dark_src.name

        if light_href is None and dark_href is None:
            continue

        h1_m = _RE_H1_BLOCK.search(text)
        if not h1_m:
            continue
        title_text = _plain_title_from_h1_inner(h1_m.group(2)) or "Section"

        w, h = _get_image_dimensions(light_file or dark_file)

        svgs: list[str] = []
        if scheme == "dark":
            chosen_href = dark_href or light_href
            chosen_file = dark_file or light_file
            if chosen_href:
                svgs.append(
                    _build_part_divider_svg(
                        rel_href=chosen_href,
                        width=w,
                        height=h,
                        title=title_text,
                        part_num=part_num,
                        palette=dark_pal,
                        backdrop_hex=_sample_part_header_backdrop(chosen_file, dark_pal.get("page", "#111015")),
                        edge_bg_hex=_sample_part_edge_hex(chosen_file, dark_pal.get("page", "#111015")),
                        heading_font=heading_font,
                        wcag_level=wcag_level,
                    )
                )
        elif scheme == "light" or not (dark_href and light_href):
            chosen_href = light_href or dark_href
            chosen_file = light_file or dark_file
            if chosen_href:
                svgs.append(
                    _build_part_divider_svg(
                        rel_href=chosen_href,
                        width=w,
                        height=h,
                        title=title_text,
                        part_num=part_num,
                        palette=light_pal,
                        backdrop_hex=_sample_part_header_backdrop(chosen_file, light_pal.get("page", "#FFFFFF")),
                        edge_bg_hex=_sample_part_edge_hex(chosen_file, light_pal.get("page", "#FFFFFF")),
                        heading_font=heading_font,
                        wcag_level=wcag_level,
                    )
                )
        else:
            svgs.append(
                _build_part_divider_svg(
                    rel_href=light_href,
                    width=w,
                    height=h,
                    title=title_text,
                    part_num=part_num,
                    palette=light_pal,
                    backdrop_hex=_sample_part_header_backdrop(light_file, light_pal.get("page", "#FFFFFF")),
                    edge_bg_hex=_sample_part_edge_hex(light_file, light_pal.get("page", "#FFFFFF")),
                    heading_font=heading_font,
                    wcag_level=wcag_level,
                    extra_class="doxtr-img-light",
                )
            )
            svgs.append(
                _build_part_divider_svg(
                    rel_href=dark_href,
                    width=w,
                    height=h,
                    title=title_text,
                    part_num=part_num,
                    palette=dark_pal,
                    backdrop_hex=_sample_part_header_backdrop(dark_file, dark_pal.get("page", "#111015")),
                    edge_bg_hex=_sample_part_edge_hex(dark_file, dark_pal.get("page", "#111015")),
                    heading_font=heading_font,
                    wcag_level=wcag_level,
                    extra_class="doxtr-img-dark",
                )
            )

        if not svgs:
            continue

        divider_block = '<div class="doxtr-epub-part-divider">\n' + "\n".join(svgs) + "\n</div>\n"
        new_h1 = _add_sr_class_to_h1(h1_m.group(0))
        updated = text[: h1_m.start()] + divider_block + new_h1 + text[h1_m.end() :]
        updated = _RE_PART_HERO_TAG.sub("", updated)
        updated = _RE_EMPTY_P.sub("", updated)
        # Validate XML before writing back
        ET.fromstring(updated.encode("utf-8"))
        xhtml_path.write_text(updated, encoding="utf-8")
        touched += 1

    return touched


def inject_epub_table_hints(app: Any, outdir: Path) -> int:
    """Append a subtle reader tap-to-view note after data tables in EPUB XHTMLs."""
    hint = str(getattr(getattr(app, "config", None), "doxtr_epub_table_hint", "") or "").strip()
    if not hint:
        return 0
    hint_markup = f'\n<p class="doxtr-epub-table-hint">{html.escape(hint, quote=False)}</p>'
    touched = 0

    for xhtml_path in sorted(outdir.rglob("*.xhtml")):
        if xhtml_path.name in _SKIP_TABLE_HINT_XHTML:
            continue
        text = xhtml_path.read_text(encoding="utf-8", errors="ignore")
        if "<table" not in text.lower():
            continue

        stack: list[bool] = []
        insert_positions: list[int] = []
        for tok in _RE_TABLE_TOKEN.finditer(text):
            tag = tok.group(0)
            if tag.lower().startswith("<table"):
                cls_m = _RE_CLASS_ATTR.search(tag)
                cls_tokens = set((cls_m.group(3) if cls_m else "").split())
                skip = bool(cls_tokens & _SKIP_TABLE_CLASSES)
                stack.append(not skip)
            else:
                if stack:
                    should_hint = stack.pop()
                    if not stack and should_hint:
                        tail = text[tok.end() : tok.end() + 120].lstrip()
                        if not tail.startswith('<p class="doxtr-epub-table-hint"'):
                            insert_positions.append(tok.end())

        if not insert_positions:
            continue

        parts: list[str] = []
        prev = 0
        for pos in insert_positions:
            parts.append(text[prev:pos])
            parts.append(hint_markup)
            prev = pos
        parts.append(text[prev:])
        updated = "".join(parts)
        ET.fromstring(updated.encode("utf-8"))
        xhtml_path.write_text(updated, encoding="utf-8")
        touched += 1

    return touched


def strip_external_absolute_stylesheets(outdir: Path) -> int:
    """Remove host-filesystem absolute <link rel='stylesheet' href='/...'> tags from EPUB XHTMLs."""
    touched = 0
    for xhtml_path in sorted(outdir.rglob("*.xhtml")):
        text = xhtml_path.read_text(encoding="utf-8", errors="ignore")
        if 'href="/' not in text and "href='/" not in text:
            continue
        updated = _RE_ABS_LINK_CSS.sub("", text)
        if updated != text:
            ET.fromstring(updated.encode("utf-8"))
            xhtml_path.write_text(updated, encoding="utf-8")
            touched += 1
    return touched


_RE_MANIFEST_ITEM = re.compile(r"<item\b([^>]*)/?>", re.IGNORECASE)
_RE_HREF_ATTR = re.compile(r"""\bhref\s*=\s*(["'])([^"']+)\1""", re.IGNORECASE)
_RE_MEDIA_ATTR = re.compile(r"""\bmedia-type\s*=\s*(["'])([^"']+)\1""", re.IGNORECASE)
_RE_PROPS_ATTR = re.compile(r"""(\bproperties\s*=\s*)(["'])([^"']*)\2""", re.IGNORECASE)


def patch_content_opf(outdir: Path, cover_href: str | None = None) -> None:
    """Add EPUB3 ``cover-image`` and ``svg`` manifest properties in ``content.opf``."""
    opf_path = outdir / "content.opf"
    if not opf_path.is_file():
        return

    raw_opf = opf_path.read_text(encoding="utf-8", errors="ignore")
    norm_cover = cover_href.replace(os.sep, "/").lstrip("/") if cover_href else None

    def _patch_item(match: re.Match[str]) -> str:
        full_tag = match.group(0)
        href_m = _RE_HREF_ATTR.search(full_tag)
        if not href_m:
            return full_tag
        href = urllib.parse.unquote(href_m.group(2)).replace(os.sep, "/").lstrip("/")
        media_m = _RE_MEDIA_ATTR.search(full_tag)
        media_type = media_m.group(2) if media_m else ""

        add_props: list[str] = []
        if norm_cover and href == norm_cover:
            add_props.append("cover-image")
        elif media_type == "application/xhtml+xml" or href.endswith(".xhtml"):
            target = outdir / href
            if target.is_file():
                body = target.read_text(encoding="utf-8", errors="ignore")
                if _RE_SVG_PRESENT.search(body):
                    add_props.append("svg")

        if not add_props:
            return full_tag

        props_m = _RE_PROPS_ATTR.search(full_tag)
        if props_m:
            existing = props_m.group(3).split()
            changed_tag = False
            for p in add_props:
                if p not in existing:
                    existing.append(p)
                    changed_tag = True
            if not changed_tag:
                return full_tag
            new_props = " ".join(existing)
            return full_tag[: props_m.start()] + f'{props_m.group(1)}"{new_props}"' + full_tag[props_m.end() :]

        new_props = " ".join(add_props)
        if full_tag.rstrip().endswith("/>"):
            return re.sub(r"\s*/>$", f' properties="{new_props}" />', full_tag, count=1)
        return re.sub(r"\s*>$", f' properties="{new_props}">', full_tag, count=1)

    updated = _RE_MANIFEST_ITEM.sub(_patch_item, raw_opf)
    if updated != raw_opf:
        ET.fromstring(updated.encode("utf-8"))
        opf_path.write_text(updated, encoding="utf-8")
