# doxtr-epub-theme-core

Core accessible Sphinx EPUB3 theme powered by `doxtr-theme-core`.

## Features

- Consumes brand specs (`ColorPalette`, `FontSpec`, `BrandConfig`) from `doxtr-theme-core`
- Emits EPUB3-compatible hex CSS variables (`light`, `dark`, and `auto` modes via `prefers-color-scheme` and reader dark-mode selectors)
- Enforces WCAG contrast across semantic palette tokens, Pygments syntax CSS, and SVG covers
- Automatically pairs user `-dark` / `_dark` assets or adapts bright raster/SVG diagrams while preserving strict XHTML validity
- Generates an accessible SVG EPUB cover with shared `doxtr-theme-core` icon fallback

## Installation

```bash
pip install doxtr-epub-theme-core
```

## Usage

```python
extensions = ["doxtr_epub_theme_core"]
epub_theme = "doxtr_epub_core"
```
