"""EPUB3-compatible palette resolution, WCAG enforcement, and CSS token emitter."""

from __future__ import annotations

import re
from typing import Any

from doxtr_theme_core import (
    DEFAULT_CORE_THEME_SPEC,
    DOXTR_SEMANTIC_PALETTE,
    DOXTR_SEMANTIC_PALETTE_DARK_DEFAULTS,
    compute_dark_palette,
    compute_tinted_surface,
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
    checked["on_primary"] = _ensure_fg(
        page_bg,
        str(checked["primary"]),
        page_bg if is_dark else "#FFFFFF",
        wcag_level=wcag_level,
        color_debug=color_debug,
    )
    row_fgs = (str(checked["text"]), str(checked["link"]))
    for tone in ("success", "danger", "warning", "info"):
        checked[f"tint_{tone}"] = compute_tinted_surface(
            str(checked[tone]), page_bg, row_fgs, wcag_level=wcag_level
        )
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

    wcag_level = float(
        getattr(config, "doxtr_wcag_level", None) or getattr(spec, "wcag_level", 4.5) or 4.5
    )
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


_STANDARD_EPUB_PALETTE_KEYS: frozenset[str] = frozenset(
    {
        "primary",
        "on_primary",
        "secondary",
        "accent",
        "info",
        "success",
        "warning",
        "danger",
        "tint_success",
        "tint_danger",
        "tint_warning",
        "tint_info",
        "page",
        "text",
        "text_muted",
        "surface",
        "surface_alt",
        "border",
        "code_bg",
        "code_fg",
        "link",
        "dark",
    }
)


def _format_css_font_stack(family_or_stack: str, fallback_stack: str) -> str:
    val = family_or_stack.strip()
    if "," in val or "'" in val or '"' in val:
        return val
    return f"'{val}', {fallback_stack}"


def _css_vars_block(pal: dict[str, str]) -> str:
    pairs = [
        ("primary", pal["primary"]),
        ("on-primary", pal["on_primary"]),
        ("secondary", pal["secondary"]),
        ("accent", pal["accent"]),
        ("info", pal["info"]),
        ("success", pal["success"]),
        ("warning", pal["warning"]),
        ("danger", pal["danger"]),
        ("tint-success", pal["tint_success"]),
        ("tint-danger", pal["tint_danger"]),
        ("tint-warning", pal["tint_warning"]),
        ("tint-info", pal["tint_info"]),
        ("bg", pal["page"]),
        ("text", pal["text"]),
        ("text-muted", pal["text_muted"]),
        ("surface", pal["surface"]),
        ("surface-alt", pal["surface_alt"]),
        ("border", pal["border"]),
        ("code-bg", pal["code_bg"]),
        ("code-fg", pal["code_fg"]),
        ("link", pal["link"]),
    ]
    seen_names = {name for name, _ in pairs}
    for extra_key in sorted(set(pal) - _STANDARD_EPUB_PALETTE_KEYS):
        raw_val = pal.get(extra_key)
        if not isinstance(raw_val, str) or not raw_val.strip().startswith("#"):
            continue
        css_key = re.sub(r"[^a-z0-9]+", "-", str(extra_key).lower()).strip("-")
        if css_key and css_key not in seen_names:
            pairs.append((css_key, raw_val.strip()))
            seen_names.add(css_key)
    return "\n".join(f"  --dd-{name}: {val};" for name, val in pairs)


def generate_epub_tokens_css(
    light_palette: dict[str, str],
    dark_palette: dict[str, str],
    *,
    scheme: str = "auto",
    css_body_stack: str = "system-ui, -apple-system, 'Segoe UI', sans-serif",
    css_heading_stack: str = "system-ui, -apple-system, 'Segoe UI', sans-serif",
    css_mono_stack: str = "ui-monospace, 'Cascadia Mono', monospace",
    heading_fonts: dict[str, str] | None = None,
    font_faces_css: str = "",
) -> str:
    """Emit EPUB3-compatible hex CSS custom properties (no light-dark/color-mix/:has)."""
    mode = scheme.lower() if scheme in {"light", "dark", "auto"} else "auto"
    heading_font_lines = []
    for lvl, fam in sorted((heading_fonts or {}).items()):
        if isinstance(fam, str) and fam.strip():
            safe_lvl = re.sub(r"[^a-z0-9]+", "-", str(lvl).lower()).strip("-")
            if safe_lvl:
                heading_font_lines.append(
                    f"  --dd-font-heading-{safe_lvl}: {_format_css_font_stack(fam, css_heading_stack)};"
                )
    heading_font_extra = ("\n" + "\n".join(heading_font_lines)) if heading_font_lines else ""
    font_vars = (
        f"  --dd-font-sans: {css_body_stack};\n"
        f"  --dd-font-heading: {css_heading_stack};\n"
        f"  --dd-font-mono: {css_mono_stack};{heading_font_extra}"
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


def _sn_vars_declarations(p: dict[str, str]) -> str:
    entries = [
        ("--sn-color-bg-gray", f"var(--dd-surface-alt, {p['surface_alt']})"),
        ("--sn-color-bg-lightgray", f"var(--dd-surface, {p['surface']})"),
        ("--sn-color-bg-green", f"var(--dd-tint-success, {p['tint_success']})"),
        ("--sn-color-bg-red", f"var(--dd-tint-danger, {p['tint_danger']})"),
        ("--sn-color-bg-yellow", f"var(--dd-tint-warning, {p['tint_warning']})"),
        ("--sn-color-bg-blue", f"var(--dd-tint-info, {p['tint_info']})"),
        ("--sn-color-border-lightgray", f"var(--dd-border, {p['border']})"),
        ("--sn-color-border-green", f"var(--dd-success, {p['success']})"),
        ("--sn-color-border-red", f"var(--dd-danger, {p['danger']})"),
        ("--sn-color-border-yellow", f"var(--dd-warning, {p['warning']})"),
        ("--sn-color-border-blue", f"var(--dd-info, {p['info']})"),
        ("--sn-color-bar-green", f"var(--dd-success, {p['success']})"),
        ("--sn-color-bar-red", f"var(--dd-danger, {p['danger']})"),
        ("--sn-color-bar-yellow", f"var(--dd-warning, {p['warning']})"),
        ("--sn-color-bar-orange", f"var(--dd-accent, {p['accent']})"),
        ("--sn-color-bar-blue", f"var(--dd-info, {p['info']})"),
        ("--sn-color-need-border", f"var(--dd-border, {p['border']})"),
        ("--sn-color-need-row-border", f"var(--dd-border, {p['border']})"),
        ("--sn-color-need-bg", f"var(--dd-surface, {p['surface']})"),
        ("--sn-color-need-bg-head", f"var(--dd-surface-alt, {p['surface_alt']})"),
        ("--sn-color-complete-bg-head", f"var(--dd-surface-alt, {p['surface_alt']})"),
        ("--sn-color-complete-bg-foot", f"var(--dd-surface-alt, {p['surface_alt']})"),
        ("--sn-color-table-label", f"var(--dd-text, {p['text']})"),
        ("--sn-color-table-btn-border", f"var(--dd-border, {p['border']})"),
        ("--sn-color-table-popover-bg", f"var(--dd-surface, {p['surface']})"),
        ("--sn-color-table-popover-fg", f"var(--dd-text, {p['text']})"),
        ("--sn-color-debug-btn-border", f"var(--dd-border, {p['border']})"),
        ("--sn-color-debug-btn-on-text", f"var(--dd-danger, {p['danger']})"),
        ("--sn-color-debug-btn-off-text", f"var(--dd-info, {p['info']})"),
        ("--sn-color-forbidden-dead-link", f"var(--dd-danger, {p['danger']})"),
    ]
    return "\n".join(f"  {k}: {v};" for k, v in entries)


def _epub_needs_mode_rules(p: dict[str, str], *, selector_prefix: str = "") -> str:
    pref = f"{selector_prefix} " if selector_prefix else ""

    def _s(selector: str) -> str:
        return ",\n".join(f"{pref}{part.strip()}" for part in selector.split(","))

    return f"""{_s('div.needstable')} {{
  --needstable-label-color: var(--dd-text, {p['text']});
  --needstable-border-color: var(--dd-border, {p['border']});
  --needstable-focus-color: var(--dd-accent, {p['accent']});
  --needstable-popover-bg: var(--dd-surface, {p['surface']});
  --needstable-popover-color: var(--dd-text, {p['text']});
  --needstable-hover-bg: var(--dd-surface-alt, {p['surface_alt']});
  --needstable-current-bg: var(--dd-primary, {p['primary']});
  color: {p['text']};
  color: var(--dd-text, {p['text']});
}}

{_s('div.needstable div.needstable-controls, div.needstable div.needstable-footer')} {{
  color: {p['text']};
  color: var(--dd-text, {p['text']});
}}

{_s('div.needstable input.needstable-search-input, div.needstable select.needstable-page-size-select, div.needstable button.needstable-button, div.needstable button.needstable-page, div.needstable details.needstable-columns > summary')} {{
  background-color: {p['surface']};
  background-color: var(--dd-surface, {p['surface']});
  color: {p['text']};
  color: var(--dd-text, {p['text']});
  border: 1px solid {p['border']};
  border: 1px solid var(--dd-border, {p['border']});
}}

{_s('div.needstable button.needstable-page[aria-current="page"]')} {{
  background-color: {p['primary']};
  background-color: var(--dd-primary, {p['primary']});
  color: {p['on_primary']};
  color: var(--dd-on-primary, {p['on_primary']});
  border-color: {p['primary']};
  border-color: var(--dd-primary, {p['primary']});
}}

{_s('div.needstable div.needstable-columns-list')} {{
  background-color: {p['surface']};
  background-color: var(--dd-surface, {p['surface']});
  color: {p['text']};
  color: var(--dd-text, {p['text']});
  border-color: {p['border']};
  border-color: var(--dd-border, {p['border']});
}}

{_s('table.NEEDS_TABLE.NEEDS_TABLE, table.NEEDS_DATATABLES.NEEDS_DATATABLES')} {{
  width: 100%;
  border-collapse: collapse;
  background-color: {p['page']};
  background-color: var(--dd-bg, {p['page']});
  color: {p['text']};
  color: var(--dd-text, {p['text']});
}}

{_s('table.NEEDS_TABLE.NEEDS_TABLE thead th p, table.NEEDS_DATATABLES.NEEDS_DATATABLES thead th p, table.NEEDS_TABLE.NEEDS_TABLE thead th a, table.NEEDS_DATATABLES.NEEDS_DATATABLES thead th a')} {{
  color: inherit;
  margin: 0;
}}

{_s('table.NEEDS_TABLE.NEEDS_TABLE tbody td, table.NEEDS_DATATABLES.NEEDS_DATATABLES tbody td')} {{
  color: {p['text']};
  color: var(--dd-text, {p['text']});
  border-color: {p['border']};
  border-color: var(--dd-border, {p['border']});
}}

{_s('table.NEEDS_TABLE.NEEDS_TABLE tbody td p, table.NEEDS_DATATABLES.NEEDS_DATATABLES tbody td p')} {{
  margin: 0;
  color: inherit;
}}

{_s('table.NEEDS_TABLE.NEEDS_TABLE tbody td a, table.NEEDS_DATATABLES.NEEDS_DATATABLES tbody td a')} {{
  color: {p['link']};
  color: var(--dd-link, {p['link']});
}}

{_s('table.NEEDS_TABLE.NEEDS_TABLE > tbody > tr:nth-child(odd), table.NEEDS_DATATABLES.NEEDS_DATATABLES > tbody > tr:nth-child(odd)')} {{
  background-color: {p['page']};
  background-color: var(--dd-bg, {p['page']});
}}

{_s('table.NEEDS_TABLE.NEEDS_TABLE > tbody > tr:nth-child(even), table.NEEDS_DATATABLES.NEEDS_DATATABLES > tbody > tr:nth-child(even)')} {{
  background-color: {p['surface']};
  background-color: var(--dd-surface, {p['surface']});
}}

{_s('table.NEEDS_TABLE.NEEDS_TABLE tr.needs_green, table.NEEDS_DATATABLES.NEEDS_DATATABLES tr.needs_green, table.NEEDS_TABLE.NEEDS_TABLE tr.needs_implemented, table.NEEDS_DATATABLES.NEEDS_DATATABLES tr.needs_implemented')} {{
  background-color: {p['tint_success']} !important;
  background-color: var(--dd-tint-success, {p['tint_success']}) !important;
  color: {p['text']};
  color: var(--dd-text, {p['text']});
}}

{_s('table.NEEDS_TABLE.NEEDS_TABLE tr.needs_red, table.NEEDS_DATATABLES.NEEDS_DATATABLES tr.needs_red, table.NEEDS_TABLE.NEEDS_TABLE tr.needs_open, table.NEEDS_DATATABLES.NEEDS_DATATABLES tr.needs_open')} {{
  background-color: {p['tint_danger']} !important;
  background-color: var(--dd-tint-danger, {p['tint_danger']}) !important;
  color: {p['text']};
  color: var(--dd-text, {p['text']});
}}

{_s('table.NEEDS_TABLE.NEEDS_TABLE tr.needs_yellow, table.NEEDS_DATATABLES.NEEDS_DATATABLES tr.needs_yellow, table.NEEDS_TABLE.NEEDS_TABLE tr.needs_in_progress, table.NEEDS_DATATABLES.NEEDS_DATATABLES tr.needs_in_progress')} {{
  background-color: {p['tint_warning']} !important;
  background-color: var(--dd-tint-warning, {p['tint_warning']}) !important;
  color: {p['text']};
  color: var(--dd-text, {p['text']});
}}

{_s('table.NEEDS_TABLE.NEEDS_TABLE tr.needs_blue, table.NEEDS_DATATABLES.NEEDS_DATATABLES tr.needs_blue')} {{
  background-color: {p['tint_info']} !important;
  background-color: var(--dd-tint-info, {p['tint_info']}) !important;
  color: {p['text']};
  color: var(--dd-text, {p['text']});
}}

{_s('table.NEEDS_TABLE.NEEDS_TABLE tr.needs_gray, table.NEEDS_DATATABLES.NEEDS_DATATABLES tr.needs_gray')} {{
  background-color: {p['surface_alt']} !important;
  background-color: var(--dd-surface-alt, {p['surface_alt']}) !important;
  color: {p['text']};
  color: var(--dd-text, {p['text']});
}}

{_s('table.need.need.need')} {{
  background-color: {p['surface']};
  background-color: var(--dd-surface, {p['surface']});
  color: {p['text']};
  color: var(--dd-text, {p['text']});
  border-color: {p['border']};
  border-color: var(--dd-border, {p['border']});
}}

{_s('table.need.need.need > tbody > tr.head')} {{
  background-color: {p['surface_alt']};
  background-color: var(--dd-surface-alt, {p['surface_alt']});
  color: {p['text']};
  color: var(--dd-text, {p['text']});
}}

{_s('table.need.need.need > tbody > tr > td')} {{
  color: {p['text']};
  color: var(--dd-text, {p['text']});
}}

{_s('table.need.need.need a')} {{
  color: {p['link']};
  color: var(--dd-link, {p['link']});
}}

{_s('table.need.need.need span.needs_label')} {{
  color: {p['text_muted']};
  color: var(--dd-text-muted, {p['text_muted']});
}}

{_s('p.needs_filter_warning, p.needs_max_items_notice')} {{
  background-color: {p['tint_warning']};
  background-color: var(--dd-tint-warning, {p['tint_warning']});
  color: {p['text']};
  color: var(--dd-text, {p['text']});
  border: 1px solid {p['warning']};
  border: 1px solid var(--dd-warning, {p['warning']});
  border-left-width: 4px;
  padding: 0.55em 0.85em;
}}"""


def generate_epub_needs_css(
    light_palette: dict[str, str],
    dark_palette: dict[str, str],
    *,
    scheme: str = "auto",
) -> str:
    """Emit EPUB3-compatible sphinx-needs stylesheet (hex fallbacks, no light-dark/color-mix/:has)."""
    mode = scheme.lower() if scheme in {"light", "dark", "auto"} else "auto"
    base_pal = dark_palette if mode == "dark" else light_palette

    chunks: list[str] = [
        "/* doxtr-epub-theme-core: WCAG-compliant sphinx-needs overrides (priority 850) */",
        f":root,\nbody {{\n{_sn_vars_declarations(base_pal)}\n}}",
        _epub_needs_mode_rules(base_pal),
    ]

    if mode == "auto":
        dark_vars = _sn_vars_declarations(dark_palette)
        dark_rules_plain = _epub_needs_mode_rules(dark_palette)
        dark_selectors = (
            'html[data-theme="dark"],\n'
            'html[data-color-scheme="dark"],\n'
            "html.dark,\n"
            "body.dark,\n"
            'body[data-theme="dark"],\n'
            "body.doxtr-scheme-dark"
        )
        class_scoped = "\n\n".join(
            _epub_needs_mode_rules(dark_palette, selector_prefix=sel)
            for sel in (
                'html[data-theme="dark"]',
                "body.dark",
                "body.doxtr-scheme-dark",
            )
        )
        chunks.append(
            f"@media (prefers-color-scheme: dark) {{\n:root,\nbody {{\n{dark_vars}\n}}\n\n{dark_rules_plain}\n}}"
        )
        chunks.append(f"{dark_selectors} {{\n{dark_vars}\n}}\n\n{class_scoped}")

    return "\n\n".join(chunks) + "\n"
