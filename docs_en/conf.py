# Configuration file for the Sphinx documentation builder.
# English version configuration

import re
from pathlib import Path

# -- Project information -----------------------------------------------------

project = 'DuIvyTools'
copyright = '2022-2024, CharlesHahn, DuIvy'
author = 'CharlesHahn, DuIvy'
_VERSION_FILE = (
    Path(__file__).resolve().parent.parent
    / "DuIvyTools"
    / "DuIvyTools"
    / "version.py"
)
version = re.search(
    r'^__version__\s*=\s*"([^"]+)"',
    _VERSION_FILE.read_text(encoding="utf-8"),
    re.MULTILINE,
).group(1)
release = version

# -- General configuration ---------------------------------------------------

extensions = ['recommonmark', "sphinx.ext.mathjax"]

templates_path = ['templates']

language = "en"

exclude_patterns = ['_build', 'Thumbs.db', '.DS_Store']

# -- Options for HTML output -------------------------------------------------

html_theme = 'sphinx_rtd_theme'
html_static_path = ['../static']

from recommonmark.parser import CommonMarkParser
source_parsers = {
    ".md": CommonMarkParser,
}
source_suffix = [".rst", ".md"]
