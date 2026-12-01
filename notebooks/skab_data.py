"""Download pinned SKAB data and load the experiment split."""

import csv
import math
from datetime import datetime
from io import TextIOWrapper
from pathlib import Path
from urllib.request import urlretrieve
from zipfile import ZipFile

from windowing import SENSORS


REVISION = "b2c0d46c2971dcbfe71e26087b6d231998bb91c2"
URL = f"https://codeload.github.com/waico/SKAB/zip/{REVISION}"
CSV_FIELDS = (
    "Accelerometer1RMS", "Accelerometer2RMS", "Current", "Pressure",
    "Temperature", "Thermocouple", "Voltage", "Volume Flow RateRMS",
)
VALIDATION = {"valve1/1.csv", "valve1/5.csv", "valve1/9.csv", "valve1/13.csv",
              "valve2/1.csv", "valve2/3.csv"}


def load_runs(cache: Path) -> tuple:
    """Read CSV files directly from the archive and keep experiment labels offline."""
    cache.mkdir(parents=True, exist_ok=True)
    archive_path = cache / "skab.zip"
    if not archive_path.exists():
        temporary = archive_path.with_suffix(".part")
        urlretrieve(URL, temporary)
        temporary.replace(archive_path)
    with ZipFile(archive_path) as archive:
        path = f"SKAB-{REVISION}/data/"
        names = sorted(name.removeprefix(path) for name in archive.namelist()
                       if name.startswith((path + "valve1/", path + "valve2/")) and name.endswith(".csv"))
        if not VALIDATION <= set(names):
            raise ValueError("The archive does not contain the expected SKAB validation experiments.")
        normal = read_rows(archive, path + "anomaly-free/anomaly-free.csv")
        runs = {name: read_rows(archive, path + name) for name in names}
    return normal, {name: runs[name] for name in names if name in VALIDATION}, {
        name: runs[name] for name in names if name not in VALIDATION
    }


def read_rows(archive: ZipFile, path: str) -> list:
    """Keep ordered finite readings, replacing repeated timestamps with the last row."""
    records = {}
    with archive.open(path) as source:
        for row in csv.DictReader(TextIOWrapper(source, encoding="utf-8-sig"), delimiter=";"):
            timestamp = datetime.fromisoformat(row["datetime"])
            values = [float(row[field]) for field in CSV_FIELDS]
            if not all(map(math.isfinite, values)):
                continue
            records[timestamp] = (dict(zip(SENSORS, values, strict=True)),
                                  int(float(row.get("anomaly", 0))),
                                  int(float(row.get("changepoint", 0))))
    if not records:
        raise ValueError(f"No valid samples in {path}")
    start = min(records)
    return [(int((timestamp - start).total_seconds()), timestamp.isoformat(), *records[timestamp])
            for timestamp in sorted(records)]
