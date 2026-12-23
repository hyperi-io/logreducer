"""The install instructions name a Python the package runs on."""

import re
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("page", ["README.md", "docs/pypi.md", "examples/README.md"])
def test_install_instructions_meet_requires_python(page: str):
    requires = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["requires-python"]
    floor_match = re.fullmatch(r">=(\d+)\.(\d+)", requires)
    assert floor_match, requires
    floor = tuple(int(part) for part in floor_match.groups())
    text = (ROOT / page).read_text(encoding="utf-8")
    # Matches python:3.14-slim, --python 3.14, python-version: "3.14" and "Python 3.14".
    named = re.findall(r'(?i)python(?:-version)?:?\s*"?(\d+)\.(\d+)', text)

    assert named
    assert all((int(major), int(minor)) >= floor for major, minor in named), named
    # uv falls back to an old release when the default Python is below the floor.
    assert not re.findall(r"(?:uv tool|pipx) install (?!--python )", text)
