"""EPUB3-compatible palette resolution, WCAG enforcement, and CSS token emitter."""

from __future__ import annotations

import re
from typing import Any

from doxtr_theme_core import (
    DEFAULT_CORE_THEME_SPEC,
    DOXTR_SEMANTIC_PALETTE,
    DOXTR_SEMANTIC_PALETTE_DARK_DEFAULTS,
    compute_dark_palette,
    deep_update,
    enforce_pygments_css_wcag,
    ensure_palette_wcag,
    get_active_theme,
    get_highest_contrast_color,
    sync_color_scheme,
)

_RE_HIGHLIGHT_RULE = re.compile(r"(\.highlight\s*\{)([^}]*)(\})")
_EPUB_FG_KEYS = (
    "primary",
    "secondary",
    "info",
    "success",
    "warning",
    "danger",
    "accent",
    "text",
    "text_muted",
    "link",
)


def _ensure_fg(
    candidate: str | None,
    bg: str,
    fallback: str,
    *,
    wcag_level: float,
    color_debug: bool,
) -> str:
    fg = candidate or fallback
    return (
        get_highest_contrast_color(
            fg,
            bg,
            target="foreground",
            wcag_level=wcag_level,
            color_debug=color_debug,
        )
        or fallback
    )


def _normalize_mode_palette(
    raw: dict[str, Any],
    *,
    is_dark: bool,
    wcag_level: float,
    color_debug: bool,
) -> dict[str, str]:
    page_default = "#242424" if is_dark else "#FFFFFF"
    surface_default = "#2D2D2D" if is_dark else "#F8FAFC"
    surface_alt_default = "#363636" if is_dark else "#EEF2F7"
    border_default = "#454545" if is_dark else "#CBD5E1"
    text_default = "#F3F4F6" if is_dark else "#0F172A"
    muted_default = "#B0B3B8" if is_dark else "#475569"

    norm: dict[str, Any] = {str(k): v for k, v in raw.items() if v is not None}
    page_bg = str(norm.setdefault("page", page_default))
    surface_bg = str(norm.setdefault("surface", surface_default))
    norm.setdefault("surface_alt", surface_alt_default)
    norm.setdefault("border", border_default)
    norm.setdefault("text", text_default)
    norm.setdefault("text_muted", muted_default)
    norm.setdefault("accent", norm.get("primary", "#78B4F0" if is_dark else "#183060"))
    norm.setdefault("link", norm.get("secondary", norm.get("primary", "#183060")))

    checked = ensure_palette_wcag(
        norm,
        wcag_level=wcag_level,
        background_keys=("page", "surface"),
        foreground_keys=_EPUB_FG_KEYS,
        color_debug=color_debug,
    )
    checked["text"] = _ensure_fg(
        checked.get("text"), page_bg, text_default, wcag_level=wcag_level, color_debug=color_debug
    )
    checked["text_muted"] = _ensure_fg(
        checked.get("text_muted"),
        page_bg,
        muted_default,
        wcag_level=wcag_level,
        color_debug=color_debug,
    )
    code_bg = str(checked.get("code_bg") or surface_bg)
    code_fg = _ensure_fg(
        checked.get("code_fg") or checked["text"],
        code_bg,
        text_default,
        wcag_level=wcag_level,
        color_debug=color_debug,
    )
    checked["code_bg"] = code_bg
    checked["code_fg"] = code_fg
    return {k: str(v) for k, v in checked.items()}


def resolve_epub_palettes(
    config: Any,
) -> tuple[Any, dict[str, str], dict[str, str], float, bool, str]:
    """Resolve WCAG-checked light/dark palettes and color scheme mode for EPUB."""
    sync_color_scheme(config)
    spec = get_active_theme(config) or DEFAULT_CORE_THEME_SPEC

    raw_palette = dict(getattr(config, "doxtr_semantic_palette", {}) or {})
    raw_dark = raw_palette.pop("dark", {}) if isinstance(raw_palette.get("dark"), dict) else {}

    light_base = spec.light.to_semantic_dict() if spec.light else dict(DOXTR_SEMANTIC_PALETTE)
    light_merged = deep_update(light_base, raw_palette)

    dark_base = (
        spec.dark.to_semantic_dict()
        if spec.dark is not None
        else dict(DOXTR_SEMANTIC_PALETTE_DARK_DEFAULTS)
    )
    extra_dark = dict(getattr(config, "doxtr_dark_semantic_palette", {}) or {})
    strategy = str(getattr(config, "doxtr_dark_mode_strategy", spec.dark_strategy) or "auto")
    dark_merged = compute_dark_palette(
        light_merged,
        deep_update(dark_base, deep_update(raw_dark, extra_dark)),
        strategy=strategy,
    )

    wcag_level = float(getattr(config, "doxtr_wcag_level", None) or 4.5)
    wcag_debug = bool(getattr(config, "doxtr_wcag_color_debug", False))

    light_checked = _normalize_mode_palette(
        light_merged, is_dark=False, wcag_level=wcag_level, color_debug=wcag_debug
    )
    dark_checked = _normalize_mode_palette(
        dark_merged, is_dark=True, wcag_level=wcag_level, color_debug=wcag_debug
    )

    raw_scheme = str(getattr(config, "doxtr_color_scheme", "auto") or "auto").strip().lower()
    if raw_scheme == "dark" or bool(getattr(config, "doxtr_dark_mode", False)):
        scheme = "dark"
    elif raw_scheme == "light":
        scheme = "light"
    else:
        scheme = "auto"

    return spec, light_checked, dark_checked, wcag_level, wcag_debug, scheme


def _css_vars_block(pal: dict[str, str]) -> str:
    pairs = (
        ("primary", pal["primary"]),
        ("secondary", pal["secondary"]),
        ("accent", pal["accent"]),
        ("info", pal["info"]),
        ("success", pal["success"]),
        ("warning", pal["warning"]),
        ("danger", pal["danger"]),
        ("bg", pal["page"]),
        ("text", pal["text"]),
        ("text-muted", pal["text_muted"]),
        ("surface", pal["surface"]),
        ("surface-alt", pal["surface_alt"]),
        ("border", pal["border"]),
        ("code-bg", pal["code_bg"]),
        ("code-fg", pal["code_fg"]),
        ("link", pal["link"]),
    )
    return "\n".join(f"  --dd-{name}: {val};" for name, val in pairs)


def generate_epub_tokens_css(
    light_palette: dict[str, str],
    dark_palette: dict[str, str],
    *,
    scheme: str = "auto",
    css_body_stack: str = "system-ui, -apple-system, 'Segoe UI', sans-serif",
    css_heading_stack: str = "system-ui, -apple-system, 'Segoe UI', sans-serif",
    css_mono_stack: str = "ui-monospace, 'Cascadia Mono', monospace",
    font_faces_css: str = "",
) -> str:
    """Emit EPUB3-compatible hex CSS custom properties (no light-dark/color-mix/:has)."""
    mode = scheme.lower() if scheme in {"light", "dark", "auto"} else "auto"
    font_vars = (
        f"  --dd-font-sans: {css_body_stack};\n"
        f"  --dd-font-heading: {css_heading_stack};\n"
        f"  --dd-font-mono: {css_mono_stack};"
    )
    light_vars = _css_vars_block(light_palette)
    dark_vars = _css_vars_block(dark_palette)

    chunks: list[str] = []
    if font_faces_css.strip():
        chunks.append(font_faces_css.strip())

    if mode == "dark":
        chunks.append(
            f""":root {{
  color-scheme: dark;
{font_vars}
{dark_vars}
}}

body {{
  background-color: {dark_palette["page"]};
  color: {dark_palette["text"]};
}}

.doxtr-img-light {{ display: none !important; }}
.doxtr-img-dark {{ display: inline-block; }}
"""
        )
    elif mode == "light":
        chunks.append(
            f""":root {{
  color-scheme: light;
{font_vars}
{light_vars}
}}

body {{
  background-color: {light_palette["page"]};
  color: {light_palette["text"]};
}}

.doxtr-img-dark {{ display: none !important; }}
"""
        )
    else:
        dark_selectors = (
            'html[data-theme="dark"],\n'
            'html[data-color-scheme="dark"],\n'
            "html.dark,\n"
            "body.dark,\n"
            'body[data-theme="dark"],\n'
            "body.doxtr-scheme-dark"
        )
        chunks.append(
            f""":root {{
  color-scheme: light dark;
{font_vars}
{light_vars}
}}

.doxtr-img-dark {{ display: none; }}

@media (prefers-color-scheme: dark) {{
  :root {{
{dark_vars}
  }}
  body {{
    background-color: {dark_palette["page"]};
    color: {dark_palette["text"]};
  }}
  .doxtr-img-light {{ display: none !important; }}
  .doxtr-img-dark {{ display: inline-block !important; }}
}}

{dark_selectors} {{
  color-scheme: dark;
{dark_vars}
  background-color: {dark_palette["page"]};
  color: {dark_palette["text"]};
}}

html[data-theme="dark"] .doxtr-img-light,
html.dark .doxtr-img-light,
body.dark .doxtr-img-light,
body.doxtr-scheme-dark .doxtr-img-light {{
  display: none !important;
}}

html[data-theme="dark"] .doxtr-img-dark,
html.dark .doxtr-img-dark,
body.dark .doxtr-img-dark,
body.doxtr-scheme-dark .doxtr-img-dark {{
  display: inline-block !important;
}}
"""
        )
    return "\n\n".join(chunks)


def rewrite_epub_pygments_css(
    css_text: str,
    background_color: str,
    foreground_color: str,
    *,
    wcag_level: float = 4.5,
    color_debug: bool = False,
) -> str:
    """Enforce WCAG contrast and keep hex fallback before CSS custom properties."""
    rewritten = enforce_pygments_css_wcag(
        css_text,
        background_color,
        wcag_level=wcag_level,
        color_debug=color_debug,
    )
    fallback_body = (
        f" background-color: {background_color}; "
        f"background: var(--dd-code-bg, {background_color}); "
        f"color: {foreground_color}; "
        f"color: var(--dd-code-fg, {foreground_color}); "
    )

    def _patch_highlight(match: re.Match[str]) -> str:
        body = re.sub(r"background(?:-color)?\s*:[^;]+;?", "", match.group(2))
        body = re.sub(r"(?<![-\w])color\s*:[^;]+;?", "", body).strip()
        return f"{match.group(1)}{fallback_body}{body}}}"

    return _RE_HIGHLIGHT_RULE.sub(_patch_highlight, rewritten, count=1)
