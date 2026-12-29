import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from config import DATA_DIR

PARSED_DIR = DATA_DIR / "parsed"
OUT_FILE = DATA_DIR / "manual" / "entry_fees.json"
SOURCES = ("see", "do", "eat", "drink", "sleep")


def find_rows():
    rows = []
    for source in SOURCES:
        records = json.loads((PARSED_DIR / f"{source}.json").read_text(encoding="utf-8"))
        for record in records:
            price = record.get("price_raw")
            if price and "foreign" in price.lower():
                rows.append({"source_file": f"{source}.json", "page_title": record["page_title"],
                             "name": record["name"], "price_raw": price,
                             "fee_indian": None, "fee_foreigner": None, "note": None})
    return rows


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    if OUT_FILE.exists():
        print(f"{OUT_FILE} already exists, not changing it")
        return
    rows = find_rows()
    OUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    OUT_FILE.write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"{len(rows)} records written to {OUT_FILE}")
    keys = Counter((r["source_file"], r["page_title"], r["name"]) for r in rows)
    duplicates = [(key, count) for key, count in keys.items() if count > 1]
    print(f"duplicates: {len(duplicates)}")
    for key, count in duplicates:
        print(f"  {key} x{count}")


if __name__ == "__main__":
    main()
