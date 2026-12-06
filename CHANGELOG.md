# Changelog

All notable changes to `doxtr-epub-theme-core` will be documented here.

## [0.5.1] - 2026-12-06

### Fixed

- **Single-box inline verbatim styling (`code.literal` without `span.pre`).** Removed `span.pre` from the bordered/padded `code.literal` selector and added an explicit `span.pre` box reset so Sphinx `` ``literal`` `` spans render as a single clean pill instead of nested triple/empty boxes, with light/dark and Apple Books fallbacks and transparent overrides in headings, links, captions, and fenced code blocks.

## [0.5.0] - 2026-12-06

### Added & Fixed

- **Title-page EPUB3 bookshelf covers (`cover-image` PNG + zero-margin SVG wrapper).** Render paired light/dark raster PNG covers from `doxtr_title_page` artwork with corner-matched page backgrounds, overlay typography, and explicit `properties="cover-image"` OPF metadata for Apple Books.
- **Full-screen layered SVG section dividers (`doxtr_parts` / `.dox-part-hero`).** Convert part divider hero blocks into full-viewport edge-to-edge layered SVGs with WCAG-checked contrast and hidden `<h1>` anchors.
- **Apple Books dark-mode table header contrast & tap-to-view hints.** Style `table.docutils`, `table.doto-table`, `table.doto-archive-table`, `table.doxtr-secops-summary-table`, and `sphinx-needs` table headers with explicit `-webkit-text-fill-color` rules and append subtle interactive full-screen viewing hints via `doxtr_epub_table_hint`.
- **Strip broken external FontAwesome stylesheet links.** Remove unreachable absolute local FontAwesome `<link>` tags from EPUB XHTML documents.

## [0.4.3] - 2026-12-06

### Updated

- Rebuilt theme preview EPUB3 and light/dark screenshots against Doxamples v1.3.0 and `doxtr-secops` v0.1.2.

## [0.4.2] - 2026-12-03

- Bundled theme web-font auto-embedding, EPUB extension filtering, and late-load option fixes.

## [0.4.1] - 2026-12-03

### Updated

- Rebuilt theme preview EPUB3 and light/dark screenshots against Doxamples v1.2.0 and `doxtr-d2` v0.5.0.

## [0.4.0] - 2026-12-02

### Added & Fixed

- **Apple Books `auto` dark-mode image switching.** Emit dual light/dark EPUB
  assets with CSS media-query toggling and opt-out tracking so reader dark
  mode displays `-dark` diagram variants automatically.
- **Suppress redundant external URL suffixes by default.** Default
  ``epub_show_urls = "no"`` unless explicitly overridden in project config.
- **Centralized WCAG palette resolution.** Delegate palette and WCAG resolution
  to ``doxtr-theme-core>=0.5.0``.

## [0.2.0] - 2026-11-30

### Added

- Auto-loading support via ``epub_theme = "doxtr_epub_core"`` / ``"doxtr_epub_theme_core"`` with zero ``extensions`` entries required.
- Active-theme directory isolation guard in ``_is_epub_builder()`` so foreign EPUB themes do not inherit Core EPUB CSS or cover assets.
- Mix-and-match and shared-palette usage documentation in ``README.md`` and require ``doxtr-theme-core>=0.3.0``.

## [0.1.1] - 2026-11-30

### Fixed

- Inherit missing `'html'` node translation handlers into `'epub'` so third-party HTML extensions (such as `sphinx.ext.todo`, `sphinx_needs`, and diagram builders) render cleanly even when other extensions register explicit `'epub'` handlers.

## [0.1.0] - 2026-11-30

### Added

- Initial EPUB3 core theme (`doxtr_epub_core`) integrated with `doxtr-theme-core` renderer orchestration.
- EPUB-safe semantic CSS token emission (`light`, `dark`, and `auto` color schemes) with WCAG AA enforcement across palette colors and Pygments CSS.
- Dark image pairing (`-dark` / `_dark`) and automatic raster/SVG adaptation with strict self-closing XHTML preservation.
- Automatic SVG EPUB cover generator with WCAG-verified typography and default shared icon embedding.
