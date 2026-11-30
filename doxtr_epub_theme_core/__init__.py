"""Core accessible Sphinx EPUB3 theme powered by ``doxtr-theme-core``."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from sphinx.util import logging

from doxtr_theme_core import (
    DEFAULT_CORE_THEME_SPEC,
    add_config_value_if_missing,
    fonts as _tc_fonts,
    generate_css_font_faces,
    get_active_theme,
    get_default_icon_path,
    get_registered_fonts,
    process_user_font_config,
    register_renderer,
)
from doxtr_theme_core.fonts import collect_font_files

from .cover import build_cover_svg_from_config
from .images import collect_epub_image_opt_outs, process_epub_theme_images
from .tokens import generate_epub_tokens_css, resolve_epub_palettes, rewrite_epub_pygments_css

__version__ = "0.2.0"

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


def _write_cover_svg(app: Any, light_palette: dict[str, str], dark_palette: dict[str, str], scheme: str, wcag_level: float) -> None:
    if not getattr(app.config, "doxtr_epub_auto_cover", True):
        return
    if not getattr(app, "_doxtr_epub_owns_cover", False):
        return
    outdir = Path(app.outdir)
    static_dir = outdir / "_static"
    static_dir.mkdir(parents=True, exist_ok=True)
    try:
        default_icon = get_default_icon_path()
    except FileNotFoundError:
        default_icon = None
    svg_text = build_cover_svg_from_config(
        app.config,
        light_palette,
        dark_palette,
        scheme=scheme,
        icon_path=default_icon,
        wcag_level=wcag_level,
    )
    (static_dir / "doxtr-epub-cover.svg").write_text(svg_text, encoding="utf-8")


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
        if getattr(app.config, "doxtr_fonts", None):
            process_user_font_config(app.config.doxtr_fonts, str(app.confdir))
        registered = list(get_registered_fonts())
        seen_names = {entry.get("name") for entry in registered}
        for api_entry in getattr(_tc_fonts, "_api_font_registrations", ()):
            if api_entry.get("name") not in seen_names:
                registered.append(api_entry)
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
            font_faces_css = generate_css_font_faces(registered, url_prefix="fonts/")

    fonts = spec.fonts
    tokens_css = generate_epub_tokens_css(
        light_pal,
        dark_pal,
        scheme=scheme,
        css_body_stack=fonts.css_body_stack,
        css_heading_stack=fonts.css_heading_stack,
        css_mono_stack=fonts.css_mono_stack,
        font_faces_css=font_faces_css,
    )
    (static_dir / "doxtr-epub-tokens.css").write_text(tokens_css, encoding="utf-8")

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
    _write_cover_svg(app, light_pal, dark_pal, scheme, wcag_level)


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


def _on_builder_inited(app: Any) -> None:
    if not _is_epub_builder(app):
        return
    _inherit_html_translation_handlers(app)
    app.add_css_file("doxtr-epub-tokens.css", priority=150)
    app.add_css_file("doxtr-epub-core.css", priority=175)

    # Wire auto-cover before gen_additional_pages if user didn't configure epub_cover
    app._doxtr_epub_owns_cover = False
    if getattr(app.config, "doxtr_epub_auto_cover", True) and not getattr(app.config, "epub_cover", None):
        app._doxtr_epub_owns_cover = True
        app.config.epub_cover = ("_static/doxtr-epub-cover.svg", "epub-cover.html")
        _, light_pal, dark_pal, wcag_level, _, scheme = resolve_epub_palettes(app.config)
        _write_cover_svg(app, light_pal, dark_pal, scheme, wcag_level)

    builder = app.builder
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

    app.add_html_theme("doxtr_epub_core", str(THEME_DIR))
    app.add_html_theme("doxtr_epub_theme_core", str(THEME_DIR))
    app.connect("builder-inited", _on_builder_inited)
    app.connect("builder-inited", _inherit_html_translation_handlers, priority=950)
    app.connect("doctree-resolved", _on_doctree_resolved)
    app.connect("html-page-context", _inject_epub_page_context, priority=600)

    return {
        "version": __version__,
        "parallel_read_safe": True,
        "parallel_write_safe": True,
    }
