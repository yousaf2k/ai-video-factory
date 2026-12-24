"""Bundle src/ into one index.html, so the draft opens with a double click."""
from pathlib import Path

here = Path(__file__).parent
html = (here / "template.html").read_text(encoding="utf8")
css = (here / "app.css").read_text(encoding="utf8")
html = html.replace('<link rel="stylesheet" href="app.css">', f"<style>\n{css}</style>")
for name in ("icons.js", "data.js", "app.js", "pages.js"):
    code = (here / name).read_text(encoding="utf8").replace("</script", "<\\/script")
    html = html.replace(f'<script src="{name}"></script>', f"<script>\n{code}</script>")
(here.parent / "index.html").write_text(html, encoding="utf8")
