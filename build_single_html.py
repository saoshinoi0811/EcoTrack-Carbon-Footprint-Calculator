"""Build the single-file EcoTrack frontend from the canonical static assets.

The generated file intentionally changes only how the existing CSS and JS are
included: the tags are replaced by inline style/script blocks.  All application
markup, JavaScript, styling, API paths, and behavior remain byte-for-byte the
same as the source assets.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "static"


def read(name: str) -> str:
    return (STATIC / name).read_text(encoding="utf-8")


def main() -> None:
    html = read("index.html")
    css = read("styles.css")
    charts = read("charts.js")
    app = read("app.js")

    # These assets are inline, so their closing tags must not terminate the
    # surrounding HTML raw-text elements.  The current sources satisfy this;
    # fail loudly rather than silently producing a broken single file if that
    # ever changes.
    for name, text, closing in (
        ("styles.css", css, "</style"),
        ("charts.js", charts, "</script"),
        ("app.js", app, "</script"),
    ):
        if closing.lower() in text.lower():
            raise RuntimeError(f"{name} contains {closing}; cannot inline safely")

    replacements = (
        ('  <link rel="stylesheet" href="styles.css">',
         '  <style>\n' + css + '</style>'),
        ('  <script src="charts.js"></script>',
         '  <script>\n' + charts + '</script>'),
        ('  <script src="app.js"></script>',
         '  <script>\n' + app + '</script>'),
    )
    for old, new in replacements:
        if html.count(old) != 1:
            raise RuntimeError(f"Expected exactly one occurrence of {old!r}")
        html = html.replace(old, new)

    if '<link rel="stylesheet" href="styles.css">' in html or '<script src=' in html:
        raise RuntimeError("An external frontend asset reference remains")

    output = ROOT / "ecotrack.html"
    output.write_text(html, encoding="utf-8")
    print(f"Wrote {output} ({output.stat().st_size} bytes)")
    print("Inlined styles.css, charts.js, and app.js; all other markup is unchanged.")


if __name__ == "__main__":
    main()
