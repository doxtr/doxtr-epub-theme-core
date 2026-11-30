"""Light/dark image variant pairing, dark adaptation, and strict XHTML rewriting for EPUB3."""

from __future__ import annotations

import fnmatch
import os
import re
import shutil
from pathlib import Path
from typing import Any

from docutils import nodes
from sphinx.util import logging

from doxtr_theme_core import to_bool
from doxtr_theme_core.colors import hex_dark_invert, hex_to_rgb

logger = logging.getLogger(__name__)

RASTER_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"})
SVG_EXTENSION = ".svg"
SUPPORTED_EXTENSIONS = RASTER_EXTENSIONS | {SVG_EXTENSION}
_OPT_OUT_CLASSES = frozenset(
    {"no-auto-image-adapt", "only-light", "only-dark", "doxtr-img-light", "doxtr-img-dark"}
)

_SAMPLE_SIZE = 64
_SAT_THRESHOLD = 0.15
_CHROMATIC_MAX_FRACTION = 0.05
_NEAR_BLACK_CEILING = 20
_ALPHA_THRESHOLD = 128

_RE_VARIANT_STEM = re.compile(r"^(.*?)(?:([-_])(light|dark))$", re.IGNORECASE)
_RE_SVG_MASK = re.compile(r"<mask\b[^>]*>.*?</mask>", re.IGNORECASE | re.DOTALL)
_RE_SVG_DATA_URI = re.compile(r"data:[^\"'()\s<>]+", re.IGNORECASE)
_RE_XML_COLOR_ATTR = re.compile(
    r"(?<![\w-])(fill|stroke|color|stop-color|flood-color|lighting-color)\s*=\s*([\"'])([^\"']+)\2",
    re.IGNORECASE,
)
_RE_CSS_COLOR_PROP = re.compile(
    r"(?<![\w-])(fill|stroke|color|background(?:-color)?|border(?:-(?:top|right|bottom|left))?-color|stop-color)\s*:\s*([^;}\"']+)",
    re.IGNORECASE,
)
_RE_COLOR_TOKEN = re.compile(
    r"(#[0-9a-fA-F]{3,8}\b|rgb\(\s*\d+\s*,\s*\d+\s*,\s*\d+\s*\)|\b(?:white|black)\b)",
    re.IGNORECASE,
)
_RE_IMG_TAG = re.compile(r"<img\b[^>]*>", re.IGNORECASE | re.DOTALL)
_RE_ATTR_SRC = re.compile(r"(\bsrc\s*=\s*)([\"'])([^\"']+)\2", re.IGNORECASE)
_RE_ATTR_CLASS = re.compile(r"\bclass\s*=\s*([\"'])([^\"']*)\1", re.IGNORECASE)
_RE_ATTR_ID = re.compile(r"\s+\bid\s*=\s*([\"'])[^\"']*\1", re.IGNORECASE)


def _split_variant_stem(stem: str) -> tuple[str, str | None]:
    m = _RE_VARIANT_STEM.match(stem)
    if not m or not m.group(1):
        return stem, None
    return m.group(1), m.group(3).lower()


def _find_sibling_variant(
    base_stem: str,
    ext: str,
    role: str,
    search_dirs: list[Path],
    generated_names: set[str],
    images_dir: Path | None = None,
) -> Path | None:
    candidates = (f"{base_stem}-{role}{ext}", f"{base_stem}_{role}{ext}")
    for directory in search_dirs:
        if not directory or not directory.is_dir():
            continue
        in_out_dir = images_dir is not None and directory.resolve() == images_dir.resolve()
        for cand_name in candidates:
            if in_out_dir and cand_name in generated_names:
                continue
            cand = directory / cand_name
            if cand.is_file():
                return cand
    return None


def _is_grayscale_raster(img: Any) -> bool:
    from PIL import Image

    has_trans = img.mode in ("RGBA", "LA", "PA") or (
        img.mode == "P" and "transparency" in getattr(img, "info", {})
    )
    work = img.convert("RGBA") if has_trans else img.convert("RGB")
    small = work.resize((_SAMPLE_SIZE, _SAMPLE_SIZE), Image.Resampling.LANCZOS)
    raw = small.tobytes()
    stride = 4 if has_trans else 3
    total = 0
    chromatic = 0
    for idx in range(0, len(raw), stride):
        r, g, b = raw[idx], raw[idx + 1], raw[idx + 2]
        if has_trans and raw[idx + 3] <= _ALPHA_THRESHOLD:
            continue
        if max(r, g, b) < _NEAR_BLACK_CEILING:
            continue
        total += 1
        mx = max(r, g, b)
        mn = min(r, g, b)
        if mx > 0 and (mx - mn) / mx > _SAT_THRESHOLD:
            chromatic += 1
    if total == 0:
        return True
    return (chromatic / total) <= _CHROMATIC_MAX_FRACTION


def _is_bright_raster(img: Any, threshold: float = 0.65) -> bool:
    has_trans = img.mode in ("RGBA", "LA", "PA") or (
        img.mode == "P" and "transparency" in getattr(img, "info", {})
    )
    work = img.convert("RGBA") if has_trans else img.convert("RGB")
    small = work.resize((_SAMPLE_SIZE, _SAMPLE_SIZE))
    raw = small.tobytes()
    stride = 4 if has_trans else 3
    lums: list[float] = []
    for idx in range(0, len(raw), stride):
        if has_trans and raw[idx + 3] <= _ALPHA_THRESHOLD:
            continue
        r, g, b = raw[idx], raw[idx + 1], raw[idx + 2]
        lums.append((0.2126 * r + 0.7152 * g + 0.0722 * b) / 255.0)
    if not lums:
        return False
    return (sum(lums) / len(lums)) >= threshold


def _adapt_raster_for_dark(
    src_path: Path,
    dest_path: Path,
    *,
    dark_page_hex: str = "#1A1721",
    brightness_threshold: float = 0.65,
) -> bool:
    try:
        from PIL import Image, ImageOps
    except ImportError:
        return False

    with Image.open(src_path) as img:
        if not _is_grayscale_raster(img) and not _is_bright_raster(img, brightness_threshold):
            return False

        target_rgb = hex_to_rgb(dark_page_hex)
        has_alpha = img.mode in ("RGBA", "LA", "PA") or (
            img.mode == "P" and "transparency" in getattr(img, "info", {})
        )
        if has_alpha:
            rgba = img.convert("RGBA")
            r_ch, g_ch, b_ch, a_ch = rgba.split()
            rgb = Image.merge("RGB", (r_ch, g_ch, b_ch))
            inverted = ImageOps.invert(rgb)
            bg_layer = Image.new("RGB", rgb.size, target_rgb)
            # Lift near-black inverted background up onto the theme's dark page color
            inv_r, inv_g, inv_b = inverted.split()
            out_r = inv_r.point(lambda v: max(target_rgb[0], v))
            out_g = inv_g.point(lambda v: max(target_rgb[1], v))
            out_b = inv_b.point(lambda v: max(target_rgb[2], v))
            del bg_layer
            out = Image.merge("RGBA", (out_r, out_g, out_b, a_ch))
            ext = dest_path.suffix.lower()
            if ext in {".jpg", ".jpeg"}:
                out.convert("RGB").save(dest_path)
            else:
                out.save(dest_path)
            return True

        rgb = img.convert("RGB")
        inv = ImageOps.invert(rgb)
        inv_r, inv_g, inv_b = inv.split()
        out = Image.merge(
            "RGB",
            (
                inv_r.point(lambda v: max(target_rgb[0], v)),
                inv_g.point(lambda v: max(target_rgb[1], v)),
                inv_b.point(lambda v: max(target_rgb[2], v)),
            ),
        )
        out.save(dest_path)
        return True


def _adapt_color_token(token: str, dark_palette: dict[str, str]) -> str:
    low = token.strip().lower()
    if low == "white":
        raw_hex = "#FFFFFF"
    elif low == "black":
        raw_hex = "#000000"
    elif low.startswith("rgb("):
        nums = [int(x.strip()) for x in low[4:-1].split(",")]
        raw_hex = f"#{nums[0]:02X}{nums[1]:02X}{nums[2]:02X}"
    elif low.startswith("#") and len(low) == 4:
        raw_hex = f"#{low[1]*2}{low[2]*2}{low[3]*2}".upper()
    elif low.startswith("#") and len(low) >= 7:
        raw_hex = low[:7].upper()
    else:
        return token
    dark_bg = str(dark_palette.get("page", "#1A1721"))
    dark_fg = str(dark_palette.get("text", "#F3F1F8"))
    if raw_hex == "#FFFFFF":
        return dark_bg
    if raw_hex == "#000000":
        return dark_fg
    return hex_dark_invert(raw_hex) or raw_hex


def _adapt_svg_for_dark(svg_text: str, dark_palette: dict[str, str]) -> str:
    masked_blocks: list[str] = []

    def _stash(match: re.Match[str]) -> str:
        idx = len(masked_blocks)
        masked_blocks.append(match.group(0))
        return f"__DOXTR_MASK__{idx}__"

    work = _RE_SVG_MASK.sub(_stash, svg_text)
    work = _RE_SVG_DATA_URI.sub(_stash, work)

    def _replace_attr(match: re.Match[str]) -> str:
        attr, q, val = match.group(1), match.group(2), match.group(3)
        if val.strip().lower() in {"none", "transparent", "currentcolor"} or val.strip().startswith("url("):
            return match.group(0)
        new_val = _RE_COLOR_TOKEN.sub(lambda m: _adapt_color_token(m.group(1), dark_palette), val)
        return f"{attr}={q}{new_val}{q}"

    def _replace_css(match: re.Match[str]) -> str:
        prop, val = match.group(1), match.group(2)
        if val.strip().lower() in {"none", "transparent", "currentcolor"} or val.strip().startswith("url("):
            return match.group(0)
        new_val = _RE_COLOR_TOKEN.sub(lambda m: _adapt_color_token(m.group(1), dark_palette), val)
        return f"{prop}: {new_val}"

    work = _RE_XML_COLOR_ATTR.sub(_replace_attr, work)
    work = _RE_CSS_COLOR_PROP.sub(_replace_css, work)

    for idx, original in enumerate(masked_blocks):
        work = work.replace(f"__DOXTR_MASK__{idx}__", original)
    return work


def collect_epub_image_opt_outs(app: Any, doctree: Any) -> None:
    """Record filenames of image nodes carrying opt-out classes during doctree-resolved."""
    optouts: set[str] = getattr(app, "_doxtr_epub_optout_imgs", set())
    for node in doctree.findall(nodes.image):
        classes = set(node.get("classes", []) or [])
        parent_classes = set(getattr(node.parent, "get", lambda *_a: [])("classes", []) or [])
        if (classes | parent_classes) & _OPT_OUT_CLASSES:
            uri = str(node.get("uri", "") or "")
            if uri:
                optouts.add(Path(uri).name)
    app._doxtr_epub_optout_imgs = optouts


def _is_excluded(filename: str, optouts: set[str], patterns: list[str]) -> bool:
    if filename in optouts:
        return True
    return any(fnmatch.fnmatch(filename, pat) for pat in patterns)


def _rewrite_img_tag_to_dark(tag: str, new_src: str) -> str:
    updated = _RE_ATTR_SRC.sub(rf"\1\2{new_src}\2", tag, count=1)
    if not updated.rstrip().endswith("/>"):
        updated = re.sub(r"\s*>$", " />", updated)
    return updated


def _add_class_to_img_tag(tag: str, extra_class: str) -> str:
    m = _RE_ATTR_CLASS.search(tag)
    if m:
        existing = m.group(2).split()
        if extra_class not in existing:
            existing.append(extra_class)
        return _RE_ATTR_CLASS.sub(f'class="{ " ".join(existing) }"', tag, count=1)
    return re.sub(r"(<img\b)", rf'\1 class="{extra_class}"', tag, count=1, flags=re.IGNORECASE)


def _ensure_xhtml_img_pair(light_tag: str, dark_src: str) -> str:
    l_tag = _add_class_to_img_tag(light_tag, "doxtr-img-light")
    if not l_tag.rstrip().endswith("/>"):
        l_tag = re.sub(r"\s*>$", " />", l_tag)

    d_tag = _RE_ATTR_ID.sub("", light_tag)
    d_tag = _RE_ATTR_SRC.sub(rf"\1\2{dark_src}\2", d_tag, count=1)
    d_tag = _add_class_to_img_tag(d_tag, "doxtr-img-dark")
    if not d_tag.rstrip().endswith("/>"):
        d_tag = re.sub(r"\s*>$", " />", d_tag)
    return f"{l_tag}{d_tag}"


def rewrite_xhtml_images(
    outdir: Path,
    variants: dict[str, str],
    *,
    scheme: str,
    optouts: set[str],
    patterns: list[str],
) -> int:
    """Rewrite <img> tags across EPUB .xhtml files preserving strict self-closing XML."""
    if not variants:
        return 0
    touched_files = 0
    for xhtml_path in sorted(outdir.rglob("*.xhtml")):
        text = xhtml_path.read_text(encoding="utf-8", errors="ignore")

        def _replace(match: re.Match[str]) -> str:
            tag = match.group(0)
            src_m = _RE_ATTR_SRC.search(tag)
            if not src_m:
                return tag
            src_val = src_m.group(3)
            if "://" in src_val or src_val.startswith(("data:", "/")):
                return tag
            clean_src = src_val.split("#", 1)[0].split("?", 1)[0]
            if "_images/" not in clean_src:
                return tag
            cls_m = _RE_ATTR_CLASS.search(tag)
            if cls_m and (set(cls_m.group(2).split()) & _OPT_OUT_CLASSES):
                return tag
            prefix, img_name = clean_src.rsplit("_images/", 1)
            if _is_excluded(img_name, optouts, patterns):
                return tag
            dark_name = variants.get(img_name)
            if not dark_name:
                return tag
            dark_src = f"{prefix}_images/{dark_name}"
            if scheme == "dark":
                return _rewrite_img_tag_to_dark(tag, dark_src)
            return _ensure_xhtml_img_pair(tag, dark_src)

        new_text = _RE_IMG_TAG.sub(_replace, text)
        if new_text != text:
            xhtml_path.write_text(new_text, encoding="utf-8")
            touched_files += 1
    return touched_files


def process_epub_theme_images(
    app: Any,
    dark_palette: dict[str, str],
    *,
    scheme: str = "auto",
) -> dict[str, str]:
    """Generate/pair dark-mode image variants and update EPUB .xhtml files."""
    if not to_bool(getattr(app.config, "doxtr_epub_dark_images", True)) or scheme == "light":
        return {}

    outdir = Path(app.outdir)
    images_dir = outdir / "_images"
    if not images_dir.is_dir():
        return {}

    srcdir = Path(str(getattr(app, "srcdir", "") or outdir))
    confdir = Path(str(getattr(app, "confdir", "") or srcdir))
    search_dirs: list[Path] = [images_dir, srcdir / "_images", confdir / "_images"]
    env = getattr(app, "env", None)
    if env is not None and getattr(env, "images", None):
        for orig_rel in list(env.images):
            cand_dir = (srcdir / Path(str(orig_rel)).parent).resolve()
            if cand_dir not in search_dirs:
                search_dirs.append(cand_dir)

    optouts: set[str] = getattr(app, "_doxtr_epub_optout_imgs", set())
    patterns = list(getattr(app.config, "doxtr_image_exclude_patterns", ()) or ())
    threshold = float(getattr(app.config, "doxtr_epub_dark_image_brightness_threshold", 0.65) or 0.65)
    dark_bg = str(dark_palette.get("page", "#1A1721"))

    generated_names: set[str] = set()
    variants: dict[str, str] = {}

    for img_path in sorted(images_dir.iterdir()):
        if not img_path.is_file():
            continue
        ext = img_path.suffix.lower()
        if ext not in SUPPORTED_EXTENSIONS:
            continue
        base_stem, role = _split_variant_stem(img_path.stem)
        if role == "dark":
            continue
        if _is_excluded(img_path.name, optouts, patterns):
            continue

        dark_sibling = _find_sibling_variant(
            base_stem, ext, "dark", search_dirs, generated_names, images_dir=images_dir
        )
        if dark_sibling is not None:
            dest = images_dir / dark_sibling.name
            if dark_sibling.resolve() != dest.resolve():
                shutil.copy2(dark_sibling, dest)
            variants[img_path.name] = dest.name
            continue

        dark_name = f"{base_stem}-dark{ext}"
        dest_dark = images_dir / dark_name
        if ext == SVG_EXTENSION:
            adapted_svg = _adapt_svg_for_dark(
                img_path.read_text(encoding="utf-8", errors="ignore"), dark_palette
            )
            dest_dark.write_text(adapted_svg, encoding="utf-8")
            generated_names.add(dark_name)
            variants[img_path.name] = dark_name
        else:
            try:
                if _adapt_raster_for_dark(
                    img_path,
                    dest_dark,
                    dark_page_hex=dark_bg,
                    brightness_threshold=threshold,
                ):
                    generated_names.add(dark_name)
                    variants[img_path.name] = dark_name
            except Exception as exc:  # pragma: no cover - defensive image guard
                logger.warning("[Doxtr EPUB Core] Failed adapting image %s: %s", img_path.name, exc)

    if variants:
        rewrite_xhtml_images(
            outdir,
            variants,
            scheme=scheme,
            optouts=optouts,
            patterns=patterns,
        )
    return variants
