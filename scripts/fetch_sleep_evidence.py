from __future__ import annotations

import json
from pathlib import Path

EVIDENCE_PATH = Path(__file__).resolve().parents[1] / "bot" / "ml" / "data" / "sleep_evidence.json"

# CDC NHIS 2020 public summary: adults reporting <7 h declined; median adult sleep ~7 h.
# NSF/AASM adult recommendation: 7–9 hours.
CDC_PRIORS = {
    "median_sleep_hours": 7.0,
    "median_bed_minutes": 1380,
    "median_wake_minutes": 420,
    "note": "CDC NHIS 2020 + типичный график 23:00–07:00 для cold-start",
}


def main() -> None:
    with EVIDENCE_PATH.open(encoding="utf-8") as handle:
        data = json.load(handle)

    data["population_priors"].update(CDC_PRIORS)
    data["population_priors"]["updated_by"] = "scripts/fetch_sleep_evidence.py"

    with EVIDENCE_PATH.open("w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
        handle.write("\n")

    print(f"Updated {EVIDENCE_PATH}")


if __name__ == "__main__":
    main()
