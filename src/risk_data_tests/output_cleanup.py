from __future__ import annotations

from pathlib import Path
import shutil

from risk_data_tests.config import ROOT_DIR


GENERATED_OUTPUT_DIRS = (
    ROOT_DIR / "artifacts",
    ROOT_DIR / "downloads",
    ROOT_DIR / "reports",
)


def clean_generated_outputs() -> None:
    for directory in GENERATED_OUTPUT_DIRS:
        directory.mkdir(parents=True, exist_ok=True)
        for child in directory.iterdir():
            if child.is_dir():
                shutil.rmtree(child)
            else:
                child.unlink()
