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
_RE_OBJECT_TAG = re.compile(r"<object\b[^>]*>.*?</object>", re.IGNORECASE | re.DOTALL)
_RE_ATTR_SRC = re.compile(r"(\bsrc\s*=\s*)([\"'])([^\"']+)\2", re.IGNORECASE)
_RE_ATTR_DATA = re.compile(r"(\bdata\s*=\s*)([\"'])([^\"']+)\2", re.IGNORECASE)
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


def _split_raster_alpha(img: Any) -> tuple[Any, Any, bool]:
    has_alpha = img.mode in ("RGBA", "LA", "PA") or (
        img.mode == "P" and "transparency" in getattr(img, "info", {})
    )
    if has_alpha:
        rgba = img.convert("RGBA")
        return rgba.convert("RGB"), rgba.getchannel("A"), True
    return img.convert("RGB"), None, False


def _save_adapted_raster(rgb_img: Any, alpha: Any, has_alpha: bool, dest_path: Path) -> None:
    ext = dest_path.suffix.lower()
    if has_alpha:
        out = rgb_img.convert("RGBA")
        out.putalpha(alpha)
        if ext in {".jpg", ".jpeg"}:
            out.convert("RGB").save(dest_path)
        else:
            out.save(dest_path)
        return
    rgb_img.save(dest_path)


def _recolour_grayscale_raster(
    img: Any,
    dest_path: Path,
    text_rgb: tuple[int, int, int],
    page_rgb: tuple[int, int, int],
) -> None:
    from PIL import Image

    rgb_img, alpha, has_alpha = _split_raster_alpha(img)
    try:
        import numpy as np

        arr = np.array(rgb_img, dtype=np.float32)
        lum = arr.mean(axis=2, keepdims=True) / 255.0
        t = np.array(text_rgb, dtype=np.float32)
        p = np.array(page_rgb, dtype=np.float32)
        out = np.clip(np.round(t * (1.0 - lum) + p * lum), 0, 255).astype(np.uint8)
        result = Image.fromarray(out, mode="RGB")
    except ImportError:
        new_pixels = []
        for r_val, g_val, b_val in rgb_img.getdata():
            lum = (r_val + g_val + b_val) / (3.0 * 255.0)
            new_pixels.append(
                (
                    max(0, min(255, round(text_rgb[0] * (1.0 - lum) + page_rgb[0] * lum))),
                    max(0, min(255, round(text_rgb[1] * (1.0 - lum) + page_rgb[1] * lum))),
                    max(0, min(255, round(text_rgb[2] * (1.0 - lum) + page_rgb[2] * lum))),
                )
            )
        result = Image.new("RGB", rgb_img.size)
        result.putdata(new_pixels)
    _save_adapted_raster(result, alpha, has_alpha, dest_path)


def _invert_bright_color_raster(
    img: Any,
    dest_path: Path,
    text_rgb: tuple[int, int, int],
    page_rgb: tuple[int, int, int],
) -> None:
    """Invert HSL lightness to dark page range while preserving original hues."""
    from PIL import Image

    rgb_img, alpha, has_alpha = _split_raster_alpha(img)
    l_text = (max(text_rgb) + min(text_rgb)) / (2.0 * 255.0)
    l_page = (max(page_rgb) + min(page_rgb)) / (2.0 * 255.0)
    invert_peak = l_text
    invert_slope = l_text - l_page

    try:
        import numpy as np

        arr = np.array(rgb_img, dtype=np.float32) / 255.0
        cmax = arr.max(axis=2)
        cmin = arr.min(axis=2)
        delta = cmax - cmin
        lum = (cmax + cmin) / 2.0
        sat = np.zeros_like(lum)
        mask = delta > 0
        low = lum <= 0.5
        sat[mask & low] = delta[mask & low] / np.maximum(cmax[mask & low] + cmin[mask & low], 1e-6)
        sat[mask & ~low] = delta[mask & ~low] / np.maximum(
            2.0 - cmax[mask & ~low] - cmin[mask & ~low], 1e-6
        )

        hue = np.zeros_like(lum)
        r, g, b = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]
        rm = mask & (cmax == r)
        hue[rm] = ((g[rm] - b[rm]) / delta[rm]) % 6.0
        gm = mask & (cmax == g)
        hue[gm] = ((b[gm] - r[gm]) / delta[gm]) + 2.0
        bm = mask & (cmax == b)
        hue[bm] = ((r[bm] - g[bm]) / delta[bm]) + 4.0
        hue = hue / 6.0

        l_new = np.clip(invert_peak - (lum * invert_slope), 0.0, 1.0)
        chroma = (1.0 - np.abs(2.0 * l_new - 1.0)) * sat
        x_val = chroma * (1.0 - np.abs((hue * 6.0) % 2.0 - 1.0))
        m_val = l_new - chroma / 2.0
        h6 = (hue * 6.0).astype(np.int32) % 6
        out = np.zeros_like(arr)
        sectors = [
            (chroma, x_val, None),
            (x_val, chroma, None),
            (None, chroma, x_val),
            (None, x_val, chroma),
            (x_val, None, chroma),
            (chroma, None, x_val),
        ]
        for idx, (c1, c2, c3) in enumerate(sectors):
            sec = h6 == idx
            if c1 is not None:
                out[:, :, 0][sec] = c1[sec]
            if c2 is not None:
                out[:, :, 1][sec] = c2[sec]
            if c3 is not None:
                out[:, :, 2][sec] = c3[sec]
        out = np.clip((out + m_val[:, :, np.newaxis]) * 255.0, 0, 255).astype(np.uint8)
        result = Image.fromarray(out, mode="RGB")
    except ImportError:
        import colorsys

        new_pixels = []
        for r_val, g_val, b_val in rgb_img.getdata():
            h, lum, s = colorsys.rgb_to_hls(r_val / 255.0, g_val / 255.0, b_val / 255.0)
            l_new = max(0.0, min(1.0, invert_peak - (lum * invert_slope)))
            nr, ng, nb = colorsys.hls_to_rgb(h, l_new, s)
            new_pixels.append(
                (
                    max(0, min(255, round(nr * 255))),
                    max(0, min(255, round(ng * 255))),
                    max(0, min(255, round(nb * 255))),
                )
            )
        result = Image.new("RGB", rgb_img.size)
        result.putdata(new_pixels)

    _save_adapted_raster(result, alpha, has_alpha, dest_path)


def _adapt_raster_for_dark(
    src_path: Path,
    dest_path: Path,
    *,
    dark_page_hex: str = "#1A1721",
    dark_text_hex: str = "#F3F1F8",
    brightness_threshold: float = 0.65,
) -> bool:
    try:
        from PIL import Image
    except ImportError:
        return False

    page_rgb = hex_to_rgb(dark_page_hex)
    text_rgb = hex_to_rgb(dark_text_hex)
    with Image.open(src_path) as img:
        img.load()
        if _is_grayscale_raster(img):
            _recolour_grayscale_raster(img, dest_path, text_rgb, page_rgb)
            return True
        if _is_bright_raster(img, brightness_threshold):
            _invert_bright_color_raster(img, dest_path, text_rgb, page_rgb)
            return True
    return False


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


def _add_class_to_tag(tag: str, tag_name: str, extra_class: str) -> str:
    m = _RE_ATTR_CLASS.search(tag)
    if m:
        existing = m.group(2).split()
        if extra_class not in existing:
            existing.append(extra_class)
        return _RE_ATTR_CLASS.sub(f'class="{" ".join(existing)}"', tag, count=1)
    return re.sub(rf"(<{tag_name}\b)", rf'\1 class="{extra_class}"', tag, count=1, flags=re.IGNORECASE)


def _rewrite_img_tag_to_dark(tag: str, new_src: str) -> str:
    updated = _RE_ATTR_SRC.sub(rf"\1\2{new_src}\2", tag, count=1)
    if not updated.rstrip().endswith("/>"):
        updated = re.sub(r"\s*>$", " />", updated)
    return updated


def _add_class_to_img_tag(tag: str, extra_class: str) -> str:
    return _add_class_to_tag(tag, "img", extra_class)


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


def _resolve_dark_asset_target(
    open_tag: str,
    attr_re: re.Pattern[str],
    variants: dict[str, str],
    optouts: set[str],
    patterns: list[str],
) -> str | None:
    attr_m = attr_re.search(open_tag)
    if not attr_m:
        return None
    val = attr_m.group(3)
    if "://" in val or val.startswith(("data:", "/")):
        return None
    clean_val = val.split("#", 1)[0].split("?", 1)[0]
    if "_images/" not in clean_val:
        return None
    cls_m = _RE_ATTR_CLASS.search(open_tag)
    if cls_m and (set(cls_m.group(2).split()) & _OPT_OUT_CLASSES):
        return None
    prefix, img_name = clean_val.rsplit("_images/", 1)
    if _is_excluded(img_name, optouts, patterns):
        return None
    dark_name = variants.get(img_name)
    if not dark_name:
        return None
    return f"{prefix}_images/{dark_name}"


def rewrite_xhtml_images(
    outdir: Path,
    variants: dict[str, str],
    *,
    scheme: str,
    optouts: set[str],
    patterns: list[str],
) -> int:
    """Rewrite <img> and <object> tags across EPUB .xhtml files preserving strict XML."""
    if not variants:
        return 0
    touched_files = 0
    for xhtml_path in sorted(outdir.rglob("*.xhtml")):
        text = xhtml_path.read_text(encoding="utf-8", errors="ignore")

        def _replace_img(match: re.Match[str]) -> str:
            tag = match.group(0)
            dark_src = _resolve_dark_asset_target(tag, _RE_ATTR_SRC, variants, optouts, patterns)
            if not dark_src:
                return tag
            if scheme == "dark":
                return _rewrite_img_tag_to_dark(tag, dark_src)
            return _ensure_xhtml_img_pair(tag, dark_src)

        def _replace_object(match: re.Match[str]) -> str:
            tag = match.group(0)
            open_end = tag.find(">")
            if open_end == -1:
                return tag
            open_tag = tag[: open_end + 1]
            rest = tag[open_end + 1 :]
            dark_src = _resolve_dark_asset_target(
                open_tag, _RE_ATTR_DATA, variants, optouts, patterns
            )
            if not dark_src:
                return tag
            if scheme == "dark":
                new_open = _RE_ATTR_DATA.sub(rf"\1\2{dark_src}\2", open_tag, count=1)
                return f"{new_open}{rest}"
            l_open = _add_class_to_tag(open_tag, "object", "doxtr-img-light")
            d_open = _RE_ATTR_ID.sub("", open_tag)
            d_open = _RE_ATTR_DATA.sub(rf"\1\2{dark_src}\2", d_open, count=1)
            d_open = _add_class_to_tag(d_open, "object", "doxtr-img-dark")
            return f"{l_open}{rest}{d_open}{rest}"

        new_text = _RE_IMG_TAG.sub(_replace_img, text)
        new_text = _RE_OBJECT_TAG.sub(_replace_object, new_text)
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
    images_resolved = images_dir.resolve()
    search_dirs: list[Path] = [srcdir / "_images", confdir / "_images"]
    env = getattr(app, "env", None)
    if env is not None and getattr(env, "images", None):
        for orig_rel in list(env.images):
            cand_dir = (srcdir / Path(str(orig_rel)).parent).resolve()
            if cand_dir not in search_dirs:
                search_dirs.append(cand_dir)
    source_search_dirs = [d for d in search_dirs if d.resolve() != images_resolved]

    native_dark_siblings: set[str] = set()
    if env is not None:
        for item in getattr(env, "_doxtr_epub_native_dark_siblings", None) or ():
            if item:
                native_dark_siblings.add(Path(str(item)).name)

    optouts: set[str] = set(getattr(app, "_doxtr_epub_optout_imgs", set()) or set())
    if env is not None:
        for env_attr in ("_doxtr_dark_substituted", "_doxtr_epub_image_skip", "_doxtr_image_skip"):
            for item in getattr(env, env_attr, None) or ():
                if item:
                    optouts.add(Path(str(item)).name)
    patterns = list(getattr(app.config, "doxtr_image_exclude_patterns", ()) or ())
    threshold = float(getattr(app.config, "doxtr_epub_dark_image_brightness_threshold", 0.65) or 0.65)
    dark_bg = str(dark_palette.get("page", "#1A1721"))
    dark_text = str(dark_palette.get("text", "#F3F1F8"))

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

        native_cand = next(
            (
                cand
                for cand in (f"{base_stem}-dark{ext}", f"{base_stem}_dark{ext}")
                if cand in native_dark_siblings and (images_dir / cand).is_file()
            ),
            None,
        )
        if native_cand is not None:
            variants[img_path.name] = native_cand
            continue

        dark_sibling = _find_sibling_variant(
            base_stem, ext, "dark", source_search_dirs, generated_names, images_dir=images_dir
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
                    dark_text_hex=dark_text,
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
