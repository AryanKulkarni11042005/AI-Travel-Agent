import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.normalize import parse_price
from config import DATA_DIR

PARSED_DIR = DATA_DIR / "parsed"
FEES_FILE = DATA_DIR / "manual" / "entry_fees.json"
OUT_FILE = DATA_DIR / "processed" / "places.json"
KINDS = ("see", "do", "eat", "drink", "sleep")
KIND_WORDS = {"see": "place to see", "do": "activity", "eat": "place to eat",
              "drink": "cafe or bar", "sleep": "place to stay"}
GROUPS = [("lat", "lon"), ("price_raw", "fee_indian", "fee_foreigner"), ("price_raw", "price_min", "price_max")]


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def load_fees():
    return {(row["source_file"], row["page_title"], row["name"]): row for row in read_json(FEES_FILE)}


def in_india(lat, lon):
    return lat is not None and lon is not None and 6 <= lat <= 37.5 and 68 <= lon <= 98


def add_fees(place, source_file, fees):
    key = (source_file, place["page_title"], place["name"])
    if key in fees:
        place["fee_indian"] = fees[key]["fee_indian"]
        place["fee_foreigner"] = fees[key]["fee_foreigner"]
        return
    price = parse_price(place["price_raw"])
    single = price is not None and price[0] == price[1]
    place["fee_indian"] = price[0] if single else None
    place["fee_foreigner"] = price[0] if single else None


def add_prices(place):
    price = parse_price(place["price_raw"])
    place["price_min"] = price[0] if price is not None else None
    place["price_max"] = price[1] if price is not None else None


def build():
    fees = load_fees()
    places, skipped = [], 0
    for kind in KINDS:
        source_file = f"{kind}.json"
        for record in read_json(PARSED_DIR / source_file):
            if not record.get("name"):
                skipped += 1
                continue
            place = {**record, "kind": kind}
            if not in_india(place["lat"], place["lon"]):
                place["lat"] = place["lon"] = None
            if kind in ("see", "do"):
                add_fees(place, source_file, fees)
            else:
                add_prices(place)
            places.append(place)
    return places, skipped


def norm(value):
    return value.strip().lower() if isinstance(value, str) else value


def same_place(a, b):
    if a["lat"] is not None and b["lat"] is not None and (a["lat"], a["lon"]) == (b["lat"], b["lon"]):
        return True
    return bool(norm(a["address"])) and norm(a["address"]) == norm(b["address"])


def merge(a, b):
    keep, other = (a, b) if len(a["description"] or "") >= len(b["description"] or "") else (b, a)
    merged = dict(keep)
    grouped = {field for group in GROUPS for field in group}
    for group in GROUPS:
        if all(f in merged for f in group) and all(merged[f] is None for f in group):
            for field in group:
                merged[field] = other[field]
    for field, value in other.items():
        if field not in grouped and merged.get(field) is None:
            merged[field] = value
    return merged


def dedupe(places):
    kept, merges = [], 0
    by_key = {}
    for place in places:
        key = (place["kind"], norm(place["page_title"]), norm(place["name"]))
        match = next((i for i in by_key.get(key, []) if same_place(kept[i], place)), None)
        if match is None:
            by_key.setdefault(key, []).append(len(kept))
            kept.append(place)
            continue
        merges += 1
        print(f"MERGE {place['kind']} | {place['page_title']} | {place['name']} | "
              f"{kept[match]['district']} + {place['district']}")
        kept[match] = merge(kept[match], place)
    return kept, merges


def add_ids(places):
    seen = {}
    for place in places:
        parts = [place[k] for k in ("kind", "page_title", "district", "name", "address", "lat", "lon")]
        digest = hashlib.sha256("|".join("" if p is None else str(p) for p in parts).encode("utf-8"))
        place_id = digest.hexdigest()[:16]
        if place_id in seen:
            count = 2
            while f"{place_id}-{count}" in seen:
                count += 1
            print(f"ID CLASH {place_id}: {seen[place_id]['name']} and {place['name']}")
            place_id = f"{place_id}-{count}"
        seen[place_id] = place
        place["id"] = place_id


def add_text(place):
    head = f"{place['name']} - {KIND_WORDS[place['kind']]}"
    if place["subsection"]:
        head += f", {place['subsection']}"
    text = f"{head}. {place['description']}" if place["description"] else head
    place["text"] = " ".join(text.split())


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    places, skipped = build()
    places, merges = dedupe(places)
    add_ids(places)
    for place in places:
        add_text(place)
    print(f"{merges} merges")
    OUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    OUT_FILE.write_text(json.dumps(places, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"{len(places)} places written to {OUT_FILE}, {skipped} skipped without a name")


if __name__ == "__main__":
    main()
