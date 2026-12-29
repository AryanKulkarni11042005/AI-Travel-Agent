import json
from collections import Counter
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

import httpx
import mwparserfromhell

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from config import DATA_DIR

API = "https://en.wikivoyage.org/w/api.php"
USER_AGENT = "AI-Travel-Agent/0.1 (https://github.com/AryanKulkarni11042005/AI-Travel-Agent)"
CITIES_FILE = DATA_DIR / "cities.json"
RAW_DIR = DATA_DIR / "raw" / "wikivoyage"
PARSED_DIR = DATA_DIR / "parsed"
FAILURES_FILE = RAW_DIR / "_failures.log"
FETCH_LOG_FILE = RAW_DIR / "_fetch_log.json"

CANDIDATES = {
    "Andhra Pradesh": ["Visakhapatnam", "Tirupati", "Vijayawada", "Araku Valley"],
    "Arunachal Pradesh": ["Tawang", "Itanagar", "Ziro", "Bomdila"],
    "Assam": ["Guwahati", "Jorhat", "Tezpur", "Majuli"],
    "Bihar": ["Patna", "Bodh Gaya", "Rajgir", "Nalanda"],
    "Chhattisgarh": ["Raipur", "Jagdalpur", "Bilaspur (Chhattisgarh)"],
    "Goa": ["Panaji", "Margao", "Old Goa", "Calangute"],
    "Gujarat": ["Ahmedabad", "Vadodara", "Dwarka", "Bhuj"],
    "Haryana": ["Gurgaon", "Kurukshetra", "Faridabad", "Panchkula"],
    "Himachal Pradesh": ["Shimla", "Manali", "Dharamsala", "Dalhousie (India)"],
    "Jharkhand": ["Ranchi", "Jamshedpur", "Deoghar"],
    "Karnataka": ["Bangalore", "Mysore", "Hampi", "Gokarna"],
    "Kerala": ["Kochi", "Thiruvananthapuram", "Munnar", "Alappuzha"],
    "Madhya Pradesh": ["Bhopal", "Indore", "Khajuraho", "Ujjain", "Gwalior"],
    "Maharashtra": ["Mumbai", "Pune", "Nagpur", "Nashik"],
    "Manipur": ["Imphal", "Moirang"],
    "Meghalaya": ["Shillong", "Cherrapunji"],
    "Mizoram": ["Aizawl", "Champhai"],
    "Nagaland": ["Kohima", "Dimapur"],
    "Odisha": ["Bhubaneswar", "Puri", "Konark", "Cuttack"],
    "Punjab": ["Amritsar", "Ludhiana", "Patiala", "Jalandhar"],
    "Rajasthan": ["Jaipur", "Udaipur", "Jodhpur", "Jaisalmer"],
    "Sikkim": ["Gangtok", "Pelling", "Lachung", "Namchi"],
    "Tamil Nadu": ["Chennai", "Madurai", "Ooty", "Mamallapuram"],
    "Telangana": ["Hyderabad", "Warangal", "Karimnagar"],
    "Tripura": ["Agartala", "Udaipur (Tripura)"],
    "Uttar Pradesh": ["Agra", "Varanasi", "Lucknow", "Mathura", "Jhansi"],
    "Uttarakhand": ["Rishikesh", "Haridwar", "Nainital", "Mussoorie"],
    "West Bengal": ["Kolkata", "Darjeeling", "Siliguri", "Kalimpong"],
    "Andaman and Nicobar Islands": ["Port Blair", "Havelock Island"],
    "Chandigarh": ["Chandigarh"],
    "Dadra and Nagar Haveli and Daman and Diu": ["Diu", "Daman (India)"],
    "Delhi": ["Delhi"],
    "Jammu and Kashmir": ["Srinagar", "Jammu"],
    "Ladakh": ["Leh", "Kargil"],
    "Lakshadweep": ["Agatti"],
    "Puducherry": ["Puducherry", "Karaikal"],
}

CITY_CHECK = ("Dalhousie (India)", "Daman (India)")
STATUSES = [f"Template:{level}{kind}" for level in ("Outline", "Usable", "Guide", "Star")
            for kind in ("city", "ruralarea", "district")]
LISTING_TYPES = ("see", "do", "eat", "drink", "sleep")
UNITS = {"km": "km", "m": "m", "mi": "mi", "ft": "ft", "feet": "ft", "acre": "acres", "m2": "m²",
         "km2": "km²", "ft2": "ft²", "sqft": "sq ft", "mph": "mph"}
UNCONVERTED = Counter()


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def request(client, params):
    params = {**params, "format": "json", "formatversion": 2}
    last = None
    for attempt in range(6):
        time.sleep(1)
        try:
            response = client.get(API, params=params)
            response.raise_for_status()
            data = response.json()
            if "error" in data:
                raise RuntimeError(data["error"].get("info"))
            return response.text, data
        except httpx.HTTPStatusError as error:
            last = error
            retry_after = error.response.headers.get("retry-after", "")
            time.sleep(int(retry_after) if retry_after.isdigit() else 5 * 2 ** attempt)
        except (httpx.HTTPError, ValueError) as error:
            last = error
            time.sleep(5 * 2 ** attempt)
    raise RuntimeError(f"failed after retries: {last}")


def make_client():
    return httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=30)


def read_json(path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def resolve_titles(client, titles):
    result = {}
    for start in range(0, len(titles), 50):
        batch = titles[start:start + 50]
        _, data = request(client, {"action": "query", "titles": "|".join(batch), "redirects": 1,
                                   "prop": "pageprops|templates", "ppprop": "disambiguation",
                                   "tltemplates": "|".join(STATUSES), "tllimit": 500})
        query = data["query"]
        mapping = {t: t for t in batch}
        for step in query.get("normalized", []) + query.get("redirects", []):
            for title, target in mapping.items():
                if target == step["from"]:
                    mapping[title] = step["to"]
        pages = {p["title"]: p for p in query["pages"]}
        result.update({t: pages[target] for t, target in mapping.items()})
    return result


def status(page):
    names = [t["title"].lower() for t in page.get("templates", [])]
    for kind in ("district", "ruralarea", "city"):
        if any(name.endswith(kind) for name in names):
            return kind
    return None


def heading_text(heading):
    return heading.title.strip_code().strip()


def find_section(code, name, level=2):
    for section in code.get_sections(levels=[level]):
        if heading_text(section.filter_headings()[0]).lower() == name.lower():
            return section
    return None


def district_pages(client, title):
    _, data = request(client, {"action": "query", "list": "allpages", "apprefix": title + "/",
                               "apnamespace": 0, "apfilterredir": "nonredirects", "aplimit": 100})
    found = [p["title"] for p in data["query"]["allpages"]]
    _, data = request(client, {"action": "parse", "page": title, "prop": "wikitext"})
    section = find_section(mwparserfromhell.parse(data["parse"]["wikitext"]), "Districts")
    if section is not None:
        links = list(dict.fromkeys(str(link.title).strip() for link in section.filter_wikilinks()))
        for page in resolve_titles(client, links).values() if links else []:
            if status(page) == "district" and page["title"] not in found:
                found.append(page["title"])
    return found


def build_cities():
    cities, problems = [], []
    with make_client() as client:
        for state, names in CANDIDATES.items():
            for name, page in resolve_titles(client, names).items():
                if page.get("missing") or page.get("invalid"):
                    problems.append(f"{state}: {name} missing")
                    continue
                if "disambiguation" in page.get("pageprops", {}):
                    problems.append(f"{state}: {name} is a disambiguation page")
                    continue
                if name in CITY_CHECK and status(page) != "city":
                    problems.append(f"{state}: {name} -> {page['title']} is not a city article")
                    continue
                title = page["title"]
                city = {"state": state, "city": title.split(" (")[0], "page_title": title}
                if name != title:
                    city["aliases"] = [name]
                districts = district_pages(client, title)
                if districts:
                    city["district_pages"] = districts
                cities.append(city)
    write_json(CITIES_FILE, cities)
    for city in cities:
        extra = f"  aliases={city['aliases']}" if "aliases" in city else ""
        extra += f"  districts={city['district_pages']}" if "district_pages" in city else ""
        print(f"{city['state']:<42} {city['page_title']:<26}{extra}")
    print(f"\n{len(cities)} cities written to {CITIES_FILE}")
    for problem in problems:
        print("PROBLEM:", problem)


def safe_name(title):
    return "".join(c if c.isalnum() or c in "-_()." else "_" for c in title)


def raw_path(title):
    return RAW_DIR / f"{safe_name(title)}.json"


def selected_cities(titles):
    cities = read_json(CITIES_FILE, [])
    return [c for c in cities if not titles or c["page_title"] in titles]


def city_pages(city):
    return [(city["page_title"], None)] + [(d, d) for d in city.get("district_pages", [])]


def log_failure(title, error):
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    with FAILURES_FILE.open("a", encoding="utf-8") as log:
        log.write(f"{now()}\t{title}\t{error}\n")
    print(f"FAILED {title}: {error}")


def fetch(titles):
    fetch_log = read_json(FETCH_LOG_FILE, {})
    with make_client() as client:
        for city in selected_cities(titles):
            for title, _ in city_pages(city):
                path = raw_path(title)
                if path.exists():
                    print(f"skip {title}")
                    continue
                try:
                    text, _ = request(client, {"action": "parse", "page": title,
                                               "prop": "wikitext|revid", "redirects": 1})
                except Exception as error:
                    log_failure(title, error)
                    continue
                RAW_DIR.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8")
                fetch_log[path.name] = now()
                write_json(FETCH_LOG_FILE, fetch_log)
                print(f"saved {title}")


def template_text(template):
    key = str(template.name).strip().lower()
    pos = [strip_markup(p.value).strip() for p in template.params if not p.showkey]
    first = pos[0] if pos else ""

    def named(name):
        return strip_markup(template.get(name).value).strip() if template.has(name) else ""

    if key in UNITS and first:
        return f"{first} {UNITS[key]}"
    if key == "convert" and len(pos) >= 2:
        return f"{pos[0]} {UNITS.get(pos[1], pos[1])}"
    if key in ("station", "phone", "cautionbox") and first:
        return first
    if key == "iata" and first:
        return f"IATA: {first}"
    if key == "inr" and first:
        return f"₹{first}"
    if key == "marker" and named("name"):
        return named("name")
    if key == "main" and first:
        return f"Main article: {first}"
    if key in ("see also", "seealso") and pos:
        return "See also: " + ", ".join(pos)
    if key == "infobox" and pos:
        return ": ".join(x for x in pos if x)
    if key in ("listing", "see", "do", "eat", "drink", "sleep", "buy", "go") and named("name"):
        return ". ".join(x for x in (named("name"), named("content")) if x)
    UNCONVERTED[key] += 1
    return ""


def strip_markup(code):
    for template in code.filter_templates(recursive=False):
        text = template_text(template)
        if text:
            code.replace(template, text)
        else:
            code.remove(template)
    for link in code.filter_wikilinks():
        if str(link.title).strip().lower().startswith(("file:", "image:")) and link in code:
            code.remove(link)
    return code.strip_code(normalize=True, collapse=True)


def clean(value, strip=True):
    if value is None:
        return None
    text = strip_markup(value) if strip else str(value)
    text = " ".join(text.split()) if strip else text.strip()
    return text or None


def param(template, *names, strip=True):
    for name in names:
        if template.has(name):
            return clean(template.get(name).value, strip)
    return None


def number(template, *names):
    value = param(template, *names)
    try:
        return float(value) if value is not None else None
    except ValueError:
        return None


def listing_type(template, section):
    name = str(template.name).strip().lower()
    if name == "listing":
        kind = param(template, "type")
        kind = kind.lower() if kind else (section or "").lower()
        return kind if kind in LISTING_TYPES else None
    return name if name in LISTING_TYPES else None


def listing_record(template, kind, base, subsection):
    record = {
        "name": param(template, "name"),
        "page_title": base["page_title"],
        "city": base["city"],
        "state": base["state"],
        "district": base["district"],
        "subsection": subsection,
        "lat": number(template, "lat"),
        "lon": number(template, "long", "lon"),
        "address": param(template, "address"),
        "directions": param(template, "directions"),
        "hours": param(template, "hours"),
        "price_raw": param(template, "price", strip=False),
        "description": param(template, "content", "description"),
        "wikidata": param(template, "wikidata"),
    }
    if kind == "sleep":
        record["checkin"] = param(template, "checkin")
        record["checkout"] = param(template, "checkout")
    return {**record, **{k: base[k] for k in ("source_url", "revid", "fetched_at")}}


def parse_listings(code, base, out):
    section = subsection = None
    bullet = None

    def flush():
        nonlocal bullet
        if bullet is not None and not bullet["listing"] and (section or "").lower() == "see":
            raw = "".join(str(n) for n in bullet["nodes"]).strip()
            if raw.lstrip("*#:; ").strip():
                out["unparsed"].append({"raw_text": raw, **base, "subsection": subsection})
        bullet = None

    for node in code.nodes:
        if isinstance(node, mwparserfromhell.nodes.Heading):
            flush()
            if node.level == 2:
                section, subsection = heading_text(node), None
            else:
                subsection = heading_text(node)
            continue
        if isinstance(node, mwparserfromhell.nodes.Text) and bullet is not None and "\n" in node.value:
            bullet["nodes"].append(node.value.split("\n")[0])
            flush()
            continue
        if isinstance(node, mwparserfromhell.nodes.Tag) and node.wiki_markup in ("*", "#") and bullet is None:
            bullet = {"nodes": [], "listing": False}
        if isinstance(node, mwparserfromhell.nodes.Template):
            kind = listing_type(node, section)
            if kind:
                out[kind].append(listing_record(node, kind, base, subsection))
                if bullet is not None:
                    bullet["listing"] = True
        if bullet is not None:
            bullet["nodes"].append(node)
    flush()


def parse_transport(code, base, out):
    section = find_section(code, "Get around")
    if section is None:
        return
    subsections = section.get_sections(levels=[3])
    intro = section
    if subsections:
        intro = mwparserfromhell.parse(str(section).split(str(subsections[0]))[0])
    records = [(None, intro)] + [(heading_text(s.filter_headings()[0]), s) for s in subsections]
    for mode, part in records:
        part = mwparserfromhell.parse(str(part))
        for heading in part.filter_headings(recursive=False)[:1]:
            part.remove(heading)
        text = strip_markup(part).strip()
        if mode is None and not text:
            continue
        out["transport"].append({"page_title": base["page_title"], "city": base["city"],
                                 "state": base["state"], "district": base["district"],
                                 "mode": mode, "text": text or None,
                                 **{k: base[k] for k in ("source_url", "revid", "fetched_at")}})


def parse(titles):
    fetch_log = read_json(FETCH_LOG_FILE, {})
    out = {name: [] for name in (*LISTING_TYPES, "transport", "unparsed")}
    for city in selected_cities(titles):
        for title, district in city_pages(city):
            path = raw_path(title)
            if not path.exists():
                print(f"missing raw file for {title}")
                continue
            data = json.loads(path.read_text(encoding="utf-8"))["parse"]
            base = {"page_title": city["page_title"], "city": city["city"], "state": city["state"],
                    "district": district,
                    "source_url": "https://en.wikivoyage.org/wiki/" + quote(data["title"].replace(" ", "_")),
                    "revid": data.get("revid"), "fetched_at": fetch_log.get(path.name)}
            code = mwparserfromhell.parse(data["wikitext"])
            parse_listings(code, base, out)
            parse_transport(code, base, out)
    for name, records in out.items():
        write_json(PARSED_DIR / f"{name}.json", records)
    write_json(PARSED_DIR / "unconverted_templates.json", dict(UNCONVERTED.most_common()))
    return out


def short(value, limit=160):
    if isinstance(value, str) and len(value) > limit:
        return value[:limit] + f"... [{len(value)} chars]"
    return value


def report_block(out):
    for name, records in out.items():
        print(f"\n=== {name}.json: {len(records)} records")
        if not records:
            continue
        fields = list(dict.fromkeys(k for r in records for k in r))
        for field in fields:
            filled = sum(r.get(field) is not None for r in records)
            print(f"  {field:<12} {100 * filled / len(records):5.1f}% non-null")
    print(f"\nunparsed count: {len(out['unparsed'])}")
    for name, records in out.items():
        if not records:
            continue
        print(f"\n--- samples: {name}.json")
        picks = sorted({0, len(records) // 2, len(records) - 1})[:3]
        for index in picks:
            print(json.dumps({k: short(v) for k, v in records[index].items()}, indent=2, ensure_ascii=False))


def report_extras(out):
    cities = read_json(CITIES_FILE, [])
    missing = [t for c in cities for t, _ in city_pages(c) if not raw_path(t).exists()]
    print("\n########## failed pages (no raw file):", missing or "none")
    see = Counter(r["page_title"] for r in out["see"])
    few = [(c["page_title"], see[c["page_title"]]) for c in cities if see[c["page_title"]] < 5]
    print(f"\n########## cities with fewer than 5 see records ({len(few)}):")
    for title, count in few:
        print(f"  {title:<28} {count}")
    unparsed = Counter(r["page_title"] for r in out["unparsed"])
    print(f"\n########## unparsed count per city (total {len(out['unparsed'])}):")
    for city in cities:
        print(f"  {city['page_title']:<28} {unparsed[city['page_title']]}")
    dropped = read_json(PARSED_DIR / "unconverted_templates.json", {})
    print(f"\n########## templates removed without conversion ({sum(dropped.values())}):")
    for name, count in dropped.items():
        print(f"  {name:<28} {count}")


def report(by_state):
    out = {name: read_json(PARSED_DIR / f"{name}.json", [])
           for name in (*LISTING_TYPES, "transport", "unparsed")}
    if not by_state:
        report_block(out)
    else:
        states = list(dict.fromkeys(r["state"] for records in out.values() for r in records))
        for state in states:
            print(f"\n########## {state}")
            report_block({name: [r for r in records if r["state"] == state] for name, records in out.items()})
    report_extras(out)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    command, args = (sys.argv[1], sys.argv[2:]) if len(sys.argv) > 1 else ("", [])
    if command == "cities":
        build_cities()
    elif command == "fetch":
        fetch(args)
    elif command == "parse":
        parse(args)
    elif command == "report":
        report("--by-state" in args)
    elif command == "run":
        fetch(args)
        parse(args)
        report(not args)
    else:
        print("usage: fetch_wikivoyage.py cities | fetch|parse|run [page_title ...] | report [--by-state]")


if __name__ == "__main__":
    main()
