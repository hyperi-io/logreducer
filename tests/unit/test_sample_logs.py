"""The committed sample logs are exactly what data/samples/generate.py writes."""

import runpy
from pathlib import Path

import pytest

SAMPLES_DIR = Path(__file__).resolve().parents[2] / "data" / "samples"
SAMPLES = runpy.run_path(str(SAMPLES_DIR / "generate.py"))["SAMPLES"]


def test_every_sample_has_a_generator():
    assert {path.name for path in SAMPLES_DIR.glob("*.log")} == set(SAMPLES)


@pytest.mark.parametrize("name", sorted(SAMPLES))
def test_sample_matches_its_generator(name: str):
    assert (SAMPLES_DIR / name).read_bytes() == SAMPLES[name]().render().encode(), "run data/samples/generate.py"
