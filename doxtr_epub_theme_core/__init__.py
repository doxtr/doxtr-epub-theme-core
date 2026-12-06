"""Core accessible Sphinx EPUB3 theme powered by ``doxtr-theme-core``."""

from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Any

from sphinx.highlighting import PygmentsBridge
from sphinx.util import logging

from doxtr_theme_core import (
    DEFAULT_CORE_THEME_SPEC,
    add_config_value_if_missing,
    collect_font_files,
    collect_theme_fonts,
    deep_update,
    find_unbundled_css_fonts,
    generate_css_font_faces,
    get_active_theme,
    get_default_icon_path,
    register_renderer,
    validate_font_files,
)

from .cover import (
    build_cover_png_from_config,
    build_cover_svg_from_config,
    has_distinct_dark_title_page,
    sample_png_corner_hex,
)
from .images import collect_epub_image_opt_outs, process_epub_theme_images
from .postprocess import (
    inject_epub_table_hints,
    patch_content_opf,
    strip_external_absolute_stylesheets,
    transform_epub_part_dividers,
)
from .tokens import (
    generate_epub_needs_css,
    generate_epub_tokens_css,
    resolve_epub_palettes,
    rewrite_epub_pygments_css,
)

__version__ = "0.5.0"

logger = logging.getLogger(__name__)

THEME_DIR = Path(__file__).resolve().parent
EPUB_FONT_EXTENSIONS = frozenset({".ttf", ".otf", ".woff"})

register_renderer("epub", "core", "doxtr_epub_theme_core", html_theme_name="doxtr_epub_core")


def _is_epub_builder(app: Any) -> bool:
    builder = getattr(app, "builder", None)
    if builder is None:
        return False
    if not str(getattr(builder, "name", "") or "").lower().startswith("epub"):
        return False
    theme = getattr(builder, "theme", None)
    if theme is not None and hasattr(theme, "get_theme_dirs"):
        dirs = {Path(str(d)).resolve() for d in theme.get_theme_dirs()}
        return THEME_DIR.resolve() in dirs
    return True


def _has_sphinx_needs(app: Any) -> bool:
    exts = set((getattr(app, "extensions", None) or {}).keys())
    cfg_exts = getattr(getattr(app, "config", None), "extensions", None) or ()
    exts.update(str(e) for e in cfg_exts)
    return bool({"sphinx_needs", "sphinxcontrib.needs"} & exts)


def _resolve_brand_cover_icon(app: Any, spec: Any, scheme: str) -> Path | None:
    branding = getattr(spec, "branding", None)
    candidates: list[str] = []
    if branding is not None:
        if scheme == "dark":
            if getattr(branding, "logo_dark", ""):
                candidates.append(str(branding.logo_dark))
            if getattr(branding, "logo_light", ""):
                candidates.append(str(branding.logo_light))
        else:
            if getattr(branding, "logo_light", ""):
                candidates.append(str(branding.logo_light))
            if getattr(branding, "logo_dark", ""):
                candidates.append(str(branding.logo_dark))

    confdir = Path(str(getattr(app, "confdir", "") or "."))
    for raw in candidates:
        p = Path(raw)
        if not p.is_absolute():
            p = confdir / p
        if p.is_file():
            return p

    try:
        return get_default_icon_path()
    except FileNotFoundError:
        return None


def _write_cover_assets(
    app: Any,
    light_palette: dict[str, str],
    dark_palette: dict[str, str],
    scheme: str,
    wcag_level: float,
    *,
    spec: Any = None,
) -> None:
    if not getattr(app.config, "doxtr_epub_auto_cover", True):
        return
    if not getattr(app, "_doxtr_epub_owns_cover", False):
        return
    outdir = Path(app.outdir)
    static_dir = outdir / "_static"
    static_dir.mkdir(parents=True, exist_ok=True)
    if spec is None:
        spec = get_active_theme(app.config) or DEFAULT_CORE_THEME_SPEC
    confdir = getattr(app, "confdir", None)
    cover_icon = _resolve_brand_cover_icon(app, spec, scheme)

    png_bytes, cov_w, cov_h = build_cover_png_from_config(
        app.config,
        light_palette,
        dark_palette,
        scheme=scheme,
        confdir=confdir,
        icon_path=cover_icon,
        wcag_level=wcag_level,
        spec=spec,
    )
    (static_dir / "doxtr-epub-cover.png").write_bytes(png_bytes)
    app._doxtr_epub_cover_dims = (cov_w, cov_h)
    app._doxtr_epub_cover_bg = sample_png_corner_hex(png_bytes)

    dark_cover_href: str | None = None
    dark_cover_bg: str | None = None
    if scheme == "auto" and has_distinct_dark_title_page(app.config, confdir=confdir):
        dark_bytes, _, _ = build_cover_png_from_config(
            app.config,
            light_palette,
            dark_palette,
            scheme=scheme,
            confdir=confdir,
            icon_path=_resolve_brand_cover_icon(app, spec, "dark"),
            wcag_level=wcag_level,
            spec=spec,
            force_dark=True,
        )
        (static_dir / "doxtr-epub-cover-dark.png").write_bytes(dark_bytes)
        dark_cover_href = "_static/doxtr-epub-cover-dark.png"
        dark_cover_bg = sample_png_corner_hex(dark_bytes)
    app._doxtr_epub_cover_dark_href = dark_cover_href
    app._doxtr_epub_cover_dark_bg = dark_cover_bg

    stale_svg = static_dir / "doxtr-epub-cover.svg"
    if stale_svg.is_file():
        stale_svg.unlink()


def _finalize_epub_assets(app: Any) -> None:
    """Write EPUB CSS tokens, WCAG Pygments CSS, cover SVG, fonts, and dark images before zip."""
    if not _is_epub_builder(app):
        return
    outdir = Path(app.outdir)
    static_dir = outdir / "_static"
    static_dir.mkdir(parents=True, exist_ok=True)

    spec, light_pal, dark_pal, wcag_level, wcag_debug, scheme = resolve_epub_palettes(app.config)

    font_faces_css = ""
    if getattr(app.config, "doxtr_epub_embed_fonts", False):
        registered = collect_theme_fonts(
            app.config, confdir=getattr(app, "confdir", None), spec=spec
        )
        validate_font_files(registered)
        for fam in find_unbundled_css_fonts(spec, registered):
            logger.warning(
                "[Doxtr EPUB Core] Brand %r references custom CSS font %r without bundled "
                "font files for EPUB embedding.",
                spec.name,
                fam,
            )
        font_files = [
            Path(f)
            for f in collect_font_files(registered)
            if Path(f).suffix.lower() in EPUB_FONT_EXTENSIONS and Path(f).is_file()
        ]
        if font_files:
            fonts_out = static_dir / "fonts"
            fonts_out.mkdir(parents=True, exist_ok=True)
            for src_path in font_files:
                shutil.copy2(src_path, fonts_out / src_path.name)
            font_faces_css = generate_css_font_faces(
                registered,
                url_prefix="fonts/",
                allowed_extensions=EPUB_FONT_EXTENSIONS,
            )

    fonts = spec.fonts
    tokens_css = generate_epub_tokens_css(
        light_pal,
        dark_pal,
        scheme=scheme,
        css_body_stack=fonts.css_body_stack,
        css_heading_stack=fonts.css_heading_stack,
        css_mono_stack=fonts.css_mono_stack,
        heading_fonts=getattr(fonts, "heading_fonts", None) or None,
        font_faces_css=font_faces_css,
    )
    (static_dir / "doxtr-epub-tokens.css").write_text(tokens_css, encoding="utf-8")

    if _has_sphinx_needs(app):
        needs_css = generate_epub_needs_css(light_pal, dark_pal, scheme=scheme)
        (static_dir / "doxtr-epub-needs.css").write_text(needs_css, encoding="utf-8")

    pyg_wcag = float(getattr(app.config, "doxtr_pygments_wcag_level", None) or wcag_level)
    pyg_light_path = static_dir / "pygments.css"
    pyg_dark_path = static_dir / "pygments_dark.css"
    if scheme == "dark" and pyg_dark_path.is_file():
        dark_raw = pyg_dark_path.read_text(encoding="utf-8", errors="ignore")
        fixed_dark = rewrite_epub_pygments_css(
            dark_raw,
            dark_pal["code_bg"],
            dark_pal["code_fg"],
            wcag_level=pyg_wcag,
            color_debug=wcag_debug,
        )
        pyg_dark_path.write_text(fixed_dark, encoding="utf-8")
        # Also populate pygments.css with dark tokens so readers ignoring media queries render cleanly
        pyg_light_path.write_text(fixed_dark, encoding="utf-8")
    else:
        if pyg_light_path.is_file():
            raw_l = pyg_light_path.read_text(encoding="utf-8", errors="ignore")
            pyg_light_path.write_text(
                rewrite_epub_pygments_css(
                    raw_l,
                    light_pal["code_bg"],
                    light_pal["code_fg"],
                    wcag_level=pyg_wcag,
                    color_debug=wcag_debug,
                ),
                encoding="utf-8",
            )
        if pyg_dark_path.is_file():
            raw_d = pyg_dark_path.read_text(encoding="utf-8", errors="ignore")
            pyg_dark_path.write_text(
                rewrite_epub_pygments_css(
                    raw_d,
                    dark_pal["code_bg"],
                    dark_pal["code_fg"],
                    wcag_level=pyg_wcag,
                    color_debug=wcag_debug,
                ),
                encoding="utf-8",
            )

    process_epub_theme_images(app, dark_pal, scheme=scheme)
    transform_epub_part_dividers(
        app,
        light_pal,
        dark_pal,
        scheme=scheme,
        wcag_level=wcag_level,
        spec=spec,
    )
    inject_epub_table_hints(app, outdir)
    strip_external_absolute_stylesheets(outdir)
    _write_cover_assets(app, light_pal, dark_pal, scheme, wcag_level, spec=spec)


def _inherit_html_translation_handlers(app: Any) -> None:
    """Fill missing 'epub' node handlers from 'html' when extensions register partial 'epub' nodes."""
    if not _is_epub_builder(app):
        return
    registry = getattr(app, "registry", None)
    th = getattr(registry, "translation_handlers", None)
    if not isinstance(th, dict):
        return
    html_handlers = th.get("html")
    epub_handlers = th.get("epub")
    if isinstance(html_handlers, dict) and isinstance(epub_handlers, dict):
        for node_name, pair in html_handlers.items():
            epub_handlers.setdefault(node_name, pair)


_EPUB_OPTION_CONFIG_MAP: dict[str, str] = {
    "embed_fonts": "doxtr_epub_embed_fonts",
    "auto_cover": "doxtr_epub_auto_cover",
    "dark_images": "doxtr_epub_dark_images",
    "image_brightness_threshold": "doxtr_epub_dark_image_brightness_threshold",
}


def _on_config_inited_epub_core(app: Any, config: Any) -> None:
    """Propagate ``ThemeSpec.epub_options`` and bundled-font embedding defaults cleanly."""
    try:
        app._doxtr_epub_core_opts_applied = True
    except AttributeError:
        pass
    spec = get_active_theme(config) or DEFAULT_CORE_THEME_SPEC
    opts = dict(getattr(spec, "epub_options", None) or {})
    raw_cfg = getattr(config, "_raw_config", None) or {}
    overrides = getattr(config, "_overrides", None) or {}
    for opt_key, cfg_key in _EPUB_OPTION_CONFIG_MAP.items():
        if opt_key in opts and cfg_key not in raw_cfg and cfg_key not in overrides:
            setattr(config, cfg_key, opts[opt_key])
    if isinstance(opts.get("cover_style"), dict):
        existing_cs = dict(getattr(config, "doxtr_epub_cover_style", None) or {})
        config.doxtr_epub_cover_style = deep_update(dict(opts["cover_style"]), existing_cs)

    fonts_spec = getattr(spec, "fonts", None)
    has_bundled = bool(
        getattr(fonts_spec, "fonts_dirs", ()) or getattr(fonts_spec, "registered_families", {})
    )
    if (
        has_bundled
        and "embed_fonts" not in opts
        and "doxtr_epub_embed_fonts" not in raw_cfg
        and "doxtr_epub_embed_fonts" not in overrides
    ):
        config.doxtr_epub_embed_fonts = True


def _on_builder_inited(app: Any) -> None:
    if not _is_epub_builder(app):
        return
    if not getattr(app, "_doxtr_epub_core_opts_applied", False):
        _on_config_inited_epub_core(app, app.config)
    _inherit_html_translation_handlers(app)
    app.add_css_file("doxtr-epub-tokens.css", priority=150)
    app.add_css_file("doxtr-epub-core.css", priority=175)
    if _has_sphinx_needs(app):
        app.add_css_file("doxtr-epub-needs.css", priority=850)

    spec, light_pal, dark_pal, wcag_level, _, scheme = resolve_epub_palettes(app.config)
    raw_cfg = getattr(app.config, "_raw_config", None) or {}
    overrides = getattr(app.config, "_overrides", None) or {}
    if "epub_show_urls" not in raw_cfg and "epub_show_urls" not in overrides:
        epub_opts = dict(getattr(spec, "epub_options", None) or {})
        app.config.epub_show_urls = str(epub_opts.get("show_urls", "no"))
    if scheme == "dark":
        if (
            getattr(spec, "pygments_dark_style", None)
            and "pygments_style" not in raw_cfg
            and "pygments_style" not in overrides
            and "pygments_dark_style" not in raw_cfg
            and "pygments_dark_style" not in overrides
        ):
            app.builder.highlighter = PygmentsBridge("html", spec.pygments_dark_style)
            app.builder.dark_highlighter = PygmentsBridge("html", spec.pygments_dark_style)
    else:
        if (
            getattr(spec, "pygments_style", None)
            and "pygments_style" not in raw_cfg
            and "pygments_style" not in overrides
        ):
            app.config.pygments_style = spec.pygments_style
            app.builder.highlighter = PygmentsBridge("html", spec.pygments_style)
        if (
            getattr(spec, "pygments_dark_style", None)
            and "pygments_dark_style" not in raw_cfg
            and "pygments_dark_style" not in overrides
        ):
            app.builder.dark_highlighter = PygmentsBridge("html", spec.pygments_dark_style)

    # Wire auto-cover before gen_additional_pages if user didn't configure epub_cover
    app._doxtr_epub_owns_cover = False
    if getattr(app.config, "doxtr_epub_auto_cover", True) and not getattr(app.config, "epub_cover", None):
        app._doxtr_epub_owns_cover = True
        app.config.epub_cover = ("_static/doxtr-epub-cover.png", "epub-cover.html")
        _write_cover_assets(app, light_pal, dark_pal, scheme, wcag_level, spec=spec)

    builder = app.builder
    if not getattr(builder, "_doxtr_epub_wrapped_build_content", False) and hasattr(builder, "build_content"):
        orig_build_content = builder.build_content

        def _wrapped_build_content() -> Any:
            res = orig_build_content()
            try:
                cov = getattr(app.config, "epub_cover", None)
                cov_href = cov[0] if isinstance(cov, (tuple, list)) and cov else None
                patch_content_opf(Path(app.outdir), cov_href)
            except Exception as exc:  # pragma: no cover - defensive build guard
                logger.warning("[Doxtr EPUB Core] Failed patching content.opf properties: %s", exc)
            return res

        builder.build_content = _wrapped_build_content
        builder._doxtr_epub_wrapped_build_content = True

    if not getattr(builder, "_doxtr_epub_wrapped_finish", False):
        orig_handle_finish = builder.handle_finish

        def _wrapped_handle_finish() -> Any:
            try:
                _finalize_epub_assets(app)
            except Exception as exc:  # pragma: no cover - defensive build guard
                logger.warning("[Doxtr EPUB Core] Failed finalizing EPUB assets: %s", exc)
            return orig_handle_finish()

        builder.handle_finish = _wrapped_handle_finish
        builder._doxtr_epub_wrapped_finish = True


def _on_doctree_resolved(app: Any, doctree: Any, docname: str) -> None:
    if _is_epub_builder(app):
        collect_epub_image_opt_outs(app, doctree)


_RE_HTML_CLASS_ATTR = re.compile(r"""(\bclass\s*=\s*)(["'])([^"']*)\2""")
_IBOOKS_CUSTOM_TEXT_CLASS = "ibooks-dark-theme-use-custom-text-color"


def _add_ibooks_custom_text_class(html_tag: str) -> str:
    """Ensure ``<html>`` carries Apple Books' custom-dark-text opt-in class."""
    if not isinstance(html_tag, str) or not html_tag.lstrip().startswith("<html"):
        return html_tag
    if _IBOOKS_CUSTOM_TEXT_CLASS in html_tag:
        return html_tag
    m = _RE_HTML_CLASS_ATTR.search(html_tag)
    if m:
        existing = m.group(3).split()
        existing.append(_IBOOKS_CUSTOM_TEXT_CLASS)
        new_attr = f'{m.group(1)}"{" ".join(existing)}"'
        return html_tag[: m.start()] + new_attr + html_tag[m.end() :]
    return re.sub(r"\s*>$", f' class="{_IBOOKS_CUSTOM_TEXT_CLASS}">', html_tag, count=1)


def _inject_epub_page_context(
    app: Any,
    pagename: str,
    templatename: str,
    context: dict[str, Any],
    doctree: Any,
) -> None:
    if not _is_epub_builder(app):
        return
    spec = get_active_theme(app.config) or DEFAULT_CORE_THEME_SPEC
    _, _, _, _, _, scheme = resolve_epub_palettes(app.config)

    html_tag = context.get("html_tag")
    if isinstance(html_tag, str) and html_tag.strip():
        context["html_tag"] = _add_ibooks_custom_text_class(html_tag)

    cov_w, cov_h = getattr(app, "_doxtr_epub_cover_dims", (1240, 1754))
    context["doxtr_epub_cover_width"] = cov_w
    context["doxtr_epub_cover_height"] = cov_h
    context["doxtr_epub_cover_dark_image"] = getattr(app, "_doxtr_epub_cover_dark_href", None)
    context["doxtr_epub_cover_bg"] = getattr(app, "_doxtr_epub_cover_bg", "#14121D")
    context["doxtr_epub_cover_dark_bg"] = getattr(app, "_doxtr_epub_cover_dark_bg", None)
    context["doxtr_color_scheme"] = scheme
    context["doxtr_active_brand"] = spec.name
    context["doxtr_brand"] = spec.branding
    context["doxtr_epub_body_class"] = f"doxtr-scheme-{scheme}"
    context["doxtr_epub_meta_color_scheme"] = (
        "light dark" if scheme == "auto" else scheme
    )


def setup(app: Any) -> dict[str, Any]:
    """Sphinx extension entry point for ``doxtr_epub_theme_core``."""
    app.setup_extension("doxtr_theme_core")
    add_config_value_if_missing(app, "doxtr_epub_dark_images", True, "env")
    add_config_value_if_missing(app, "doxtr_epub_dark_image_brightness_threshold", 0.65, "env")
    add_config_value_if_missing(app, "doxtr_epub_embed_fonts", False, "env")
    add_config_value_if_missing(app, "doxtr_epub_auto_cover", True, "env")
    add_config_value_if_missing(app, "doxtr_epub_cover_style", {}, "env")
    add_config_value_if_missing(app, "doxtr_title_page", {}, "env")
    add_config_value_if_missing(app, "doxtr_parts", {}, "env")
    add_config_value_if_missing(
        app,
        "doxtr_epub_table_hint",
        "Tip: Tap or double-tap the table to view it full-screen.",
        "env",
    )

    app.add_html_theme("doxtr_epub_core", str(THEME_DIR))
    app.add_html_theme("doxtr_epub_theme_core", str(THEME_DIR))
    app.connect("config-inited", _on_config_inited_epub_core, priority=820)
    app.connect("builder-inited", _on_builder_inited)
    app.connect("builder-inited", _inherit_html_translation_handlers, priority=950)
    app.connect("doctree-resolved", _on_doctree_resolved)
    app.connect("html-page-context", _inject_epub_page_context, priority=600)

    return {
        "version": __version__,
        "parallel_read_safe": True,
        "parallel_write_safe": True,
    }
