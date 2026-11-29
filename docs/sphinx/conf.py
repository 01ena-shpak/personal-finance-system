"""Configure the single-page Python reference for Personal Finance System."""

import sys
from pathlib import Path

from sphinx.application import Sphinx

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

project = "Personal Finance System"
language = "uk"
extensions = ["sphinx.ext.autodoc"]
autodoc_default_options = {
    "members": True,
    "member-order": "bysource",
    "special-members": "__init__",
}
autodoc_inherit_docstrings = False
html_theme = "classic"
html_copy_source = False
html_show_sourcelink = False
html_use_index = False
html_sidebars = {"**": ["localtoc.html"]}


def _disable_single_page_search(app: Sphinx) -> None:
    if app.builder.name == "singlehtml":
        # The single-page builder does not emit a standalone search page.
        app.builder.search = False


def setup(app: Sphinx) -> None:
    """Suppress the standalone search link in the single-page reference."""
    app.connect("builder-inited", _disable_single_page_search)
