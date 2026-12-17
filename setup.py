""" 
author : charlie
date : 20220220
"""

import re
import shutil
from pathlib import Path

from setuptools import find_packages, setup
from setuptools.command.build_py import build_py

SKILL_SOURCE = Path(__file__).resolve().parent / "skills" / "duivytools-skills"
SKILL_PACKAGE_DIR = Path("DuIvyTools") / "DuIvyTools" / "data" / "skills"
SKILL_IGNORE = shutil.ignore_patterns("evals", "__pycache__", "*.pyc")


class BuildPyWithSkills(build_py):
    """Copy the repository skill into the package data of the built wheel."""

    def run(self):
        super().run()
        self._prune_stale(Path(self.build_lib))
        target = Path(self.build_lib) / SKILL_PACKAGE_DIR / SKILL_SOURCE.name
        self._clean_stale_target(target)
        if not SKILL_SOURCE.is_dir():
            return
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(SKILL_SOURCE, target, ignore=SKILL_IGNORE)

    def _prune_stale(self, build_root):
        """Drop files a previous build left in ``build/lib``.

        ``install_lib`` copies the whole build tree, so a template deleted from
        the sources, a ``__pycache__`` directory or a stale skill copy survived
        into the wheel until this ran.
        """
        if not build_root.is_dir():
            return
        repo_root = Path(__file__).resolve().parent
        for cache in list(build_root.rglob("__pycache__")):
            shutil.rmtree(cache, ignore_errors=True)
        for compiled in list(build_root.rglob("*.pyc")):
            compiled.unlink(missing_ok=True)
        for path in sorted(build_root.rglob("*"), reverse=True):
            if path.is_file() and not (repo_root / path.relative_to(build_root)).exists():
                path.unlink(missing_ok=True)

    def _clean_stale_target(self, target):
        """Drop a previous build copy so deleted skill files cannot leak in."""
        if target.is_symlink():
            target.unlink()
            return
        if not target.exists():
            return
        build_root = Path(self.build_lib).resolve()
        resolved = target.resolve()
        if build_root not in resolved.parents:
            raise RuntimeError(
                f"refusing to clean build output outside {build_root}: {resolved}"
            )
        if resolved.is_dir():
            shutil.rmtree(resolved)
        else:
            resolved.unlink()


INSTALL_REQUIRES = [
    # The web colormap whitelist mirrors the registry of matplotlib 3.10; older
    # releases lack some of those names and choosing one fails at draw time.
    "matplotlib>=3.10",
    "plotly",
    "numpy",
    "pandas",
    "scipy",
    "colorama",
    # plotext 6.1 removed plotext.clear_figure(), which the terminal engine
    # calls; 0.7 is written against the 5.x API. Keep the engine installable
    # instead of letting a resolver pick a release it cannot run.
    "plotext<6",
    # The web interface (`dit web`) ships with the base install, so a user only
    # needs `pip install DuIvyTools` and never has to discover an extra.
    "fastapi>=0.100",
    "uvicorn>=0.20",
    "jinja2>=3.0",
    # Starlette parses multipart bodies through this package; POST /api/upload
    # reads it, so a drag and drop would answer 500 without it.
    "python-multipart>=0.0.6",
]

TEST_REQUIRES = [
    # testing and coverage
    # "pytest",
    # "coverage",
    # "pytest-cov",
    # to be able to run `python setup.py checkdocs`
    # "collective.checkdocs",
    # "pygments",
]


VERSION_FILE = Path(__file__).resolve().parent / "DuIvyTools" / "DuIvyTools" / "version.py"
__version__ = re.search(
    r'^__version__\s*=\s*"([^"]+)"',
    VERSION_FILE.read_text(encoding="utf-8"),
    re.MULTILINE,
).group(1)
long_description = ""

with open(Path(__file__).resolve().parent / "README.md", "r", encoding="utf-8") as fo:
    long_description = fo.read()


setup(
    # PyPI has required the normalised project name in the file names since
    # 2024, and a wheel must carry the matching ``<name>-<version>.dist-info``
    # directory: the capitalised spelling is rejected at upload. The import
    # path and the console script stay ``DuIvyTools``.
    name="duivytools",
    version=__version__,
    author="CharlesHahn,杜艾维",
    author_email="",
    description="A simple tool for GROMACS results analysis and visualization",
    long_description=long_description,
    long_description_content_type="text/markdown",
    url="https://github.com/CharlesHahn/DuIvyTools",
    download_url="https://github.com/CharlesHahn/DuIvyTools",
    platforms="cross-platform",
    packages=find_packages(
        exclude=("DuIvyTools.DuIvyTools_old", "DuIvyTools.DuIvyTools_old.*")
    ),
    # 3.10 reached end of life; 3.11 is the oldest release that still receives
    # fixes and the oldest one the project tests.
    python_requires=">=3.11",
    install_requires=INSTALL_REQUIRES,
    extras_require={
        "test": TEST_REQUIRES + INSTALL_REQUIRES,
    },
    # Explicit patterns: a directory glob such as "DuIvyTools/*" also matches
    # __pycache__ and files this release already deleted, which is how a stale
    # console.html and three .pyc files reached the 0.7.0 wheel. The Python
    # packages themselves are copied by build_py, so only data files are listed.
    package_data={
        "DuIvyTools": [
            "DuIvyTools/data/docs/*.json",
            "DuIvyTools/data/gnuplotstyle/*",
            "DuIvyTools/data/mdps/*",
            "DuIvyTools/data/mplstyle/*",
            "DuIvyTools/data/plotlystyle/*.json",
            "DuIvyTools/data/ramachandran/*.data",
            "DuIvyTools/web/templates/*.html",
            "DuIvyTools/web/static/*",
        ]
    },
    # package_data={"DuIvyTools":["DuIvyTools/*", "DuIvyTools_old/*"]},
    exclude_package_data={"DuIvyTools":["test/*"]},
    entry_points={"console_scripts": ["dit = DuIvyTools.DuIvyTools.DIT:main"]},
    cmdclass={"build_py": BuildPyWithSkills},
    classifiers=[
        # Trove classifiers
        # (https://pypi.python.org/pypi?%3Aaction=list_classifiers)
        "Development Status :: 5 - Production/Stable",
        "License :: OSI Approved :: GNU General Public License v3 (GPLv3)",
        "Programming Language :: Python",
        "Programming Language :: Python :: 3",
        "Topic :: Scientific/Engineering :: Bio-Informatics",
        "Topic :: Scientific/Engineering :: Chemistry",
        "Intended Audience :: Science/Research",
    ],
)
