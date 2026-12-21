"""Load local threat intelligence feeds."""

import csv
import json
from collections.abc import Iterator
from os import PathLike
from pathlib import Path
from typing import Any

import pandas as pd


class ThreatIntelligenceFeed:
    """Read a CSV or JSON feed with row values kept independent."""

    def __init__(self, data_path: str | PathLike[str]) -> None:
        self.data_path = data_path
        path = Path(data_path)
        suffix = path.suffix.lower()
        if suffix not in {".csv", ".json"}:
            raise ValueError("expected a .csv or .json file")
        with path.open(encoding="utf-8-sig", newline="") as source:
            if suffix == ".csv":
                reader = csv.DictReader(source)
                if not reader.fieldnames or not any(reader.fieldnames):
                    raise ValueError("CSV feed has no header row")
                self.indicators = list(reader)
                self.data = pd.DataFrame.from_records(self.indicators, columns=reader.fieldnames)
            else:
                try:
                    payload = json.load(source)
                except json.JSONDecodeError as exc:
                    raise ValueError(
                        f"invalid JSON feed ({exc.msg} at line {exc.lineno})"
                    ) from exc
                if isinstance(payload, dict) and all(
                    isinstance(column, (dict, list)) for column in payload.values()
                ):
                    # Preserve support for column-oriented JSON feeds.
                    self.data = pd.DataFrame(payload, dtype=object)
                    self.indicators = self.data.to_dict("records")
                elif isinstance(payload, list) and all(isinstance(row, dict) for row in payload):
                    self.indicators = payload
                    self.data = pd.DataFrame(payload, dtype=object)
                else:
                    raise ValueError("expected a JSON array of record objects")

    def __len__(self) -> int:
        return len(self.indicators)

    def __iter__(self) -> Iterator[dict[str, Any]]:
        return iter(self.indicators)
