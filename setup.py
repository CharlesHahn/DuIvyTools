""" 
author : charlie
date : 20220220
"""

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
        target = Path(self.build_lib) / SKILL_PACKAGE_DIR / SKILL_SOURCE.name
        self._clean_stale_target(target)
        if not SKILL_SOURCE.is_dir():
            return
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(SKILL_SOURCE, target, ignore=SKILL_IGNORE)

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
    "matplotlib",
    "plotly",
    "numpy",
    "pandas",
    "scipy",
    "argparse",
    "colorama",
    "plotext",
    # The web interface (`dit web`) ships with the base install, so a user only
    # needs `pip install DuIvyTools` and never has to discover an extra.
    "fastapi>=0.100",
    "uvicorn>=0.20",
    "jinja2>=3.0",
    "httpx>=0.24",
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


__version__ = "0.7.0"
long_description = ""

with open("README.md", "r") as fo:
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
    install_requires=INSTALL_REQUIRES,
    extras_require={
        "test": TEST_REQUIRES + INSTALL_REQUIRES,
    },
    package_data={"DuIvyTools":["DuIvyTools/*", "DuIvyTools/data/*/*", "DuIvyTools/Commands/*", "DuIvyTools/Visualizer/*", "DuIvyTools/FileParser/*", "DuIvyTools/web/templates/*.html", "DuIvyTools/web/static/*"]},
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
