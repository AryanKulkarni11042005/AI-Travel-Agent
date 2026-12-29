import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from config import DATA_DIR

PARSED_DIR = DATA_DIR / "parsed"
FEES_FILE = DATA_DIR / "manual" / "entry_fees.json"


def numbers_in(text):
    found, digits = set(), ""
    for char in text.replace(",", "") + " ":
        if char.isdigit():
            digits += char
        elif digits:
            found.add(int(digits))
            digits = ""
    return found


def parsed_prices():
    prices = {}
    for path in PARSED_DIR.glob("*.json"):
        for record in json.loads(path.read_text(encoding="utf-8")):
            if isinstance(record, dict) and "price_raw" in record:
                prices.setdefault((path.name, record["page_title"], record["name"]), []).append(record["price_raw"])
    return prices


def check_row(row, prices):
    errors = []
    key = (row["source_file"], row["page_title"], row["name"])
    if row["price_raw"] not in prices.get(key, []):
        errors.append("price_raw no longer matches the parsed file")
    for field in ("fee_indian", "fee_foreigner"):
        fee = row[field]
        if fee is None:
            continue
        if fee == 0 and "free" not in row["price_raw"].lower():
            errors.append(f"{field} is 0 but price_raw has no 'free'")
        if fee != 0 and fee not in numbers_in(row["price_raw"]):
            errors.append(f"{field}={fee} does not appear in price_raw")
    return errors


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    rows = json.loads(FEES_FILE.read_text(encoding="utf-8"))
    prices = parsed_prices()
    failures = 0
    for row in rows:
        for error in check_row(row, prices):
            failures += 1
            print(f"FAIL {row['page_title']} / {row['name']}: {error}")
        if row["fee_indian"] is not None and row["fee_foreigner"] is not None \
                and row["fee_indian"] > row["fee_foreigner"]:
            print(f"WARN {row['page_title']} / {row['name']}: fee_indian > fee_foreigner")
    print(f"{len(rows)} rows checked, {failures} failures")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
