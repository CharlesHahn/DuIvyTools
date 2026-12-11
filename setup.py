""" 
author : charlie
date : 20220220
"""

from setuptools import find_packages, setup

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
    name="DuIvyTools",
    version=__version__,
    author="CharlesHahn,杜艾维",
    author_email="",
    description="A simple tool for GROMACS results analysis and visualization",
    long_description=long_description,
    long_description_content_type="text/markdown",
    url="https://github.com/CharlesHahn/DuIvyTools",
    download_url="https://github.com/CharlesHahn/DuIvyTools",
    platforms="cross-platform",
    packages=find_packages(),
    install_requires=INSTALL_REQUIRES,
    extras_require={
        "test": TEST_REQUIRES + INSTALL_REQUIRES,
    },
    package_data={"DuIvyTools":["DuIvyTools/*", "DuIvyTools/data/*/*", "DuIvyTools/Commands/*", "DuIvyTools/Visualizer/*", "DuIvyTools/FileParser/*", "DuIvyTools/web/templates/*.html", "DuIvyTools/web/static/*", "DuIvyTools_old/*", "DuIvyTools_old/data/*"]},
    # package_data={"DuIvyTools":["DuIvyTools/*", "DuIvyTools_old/*"]},
    exclude_package_data={"DuIvyTools":["test/*"]},
    entry_points={"console_scripts": ["dit = DuIvyTools.DuIvyTools.DIT:main", "dito = DuIvyTools.DuIvyTools_old.DIT:main"]},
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
