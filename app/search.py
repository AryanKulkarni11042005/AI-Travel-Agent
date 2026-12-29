import json
from config import DATA_DIR


PLACES_FILE = DATA_DIR / "processed" / "places.json"
def load_places() -> list[dict]:
    # read places.json and return the list
    with open(PLACES_FILE, "r", encoding="utf-8") as file:
        data = json.load(file)
    return data

def filter_places(places, city, kind, state = None) -> list[dict]:
    # Load places 
    
    filtered_data = [
        place for place in places
        if place["city"] == city and place["kind"] == kind and (state is None or place["state"] == state)
    ]
    return filtered_data

if __name__ == "__main__":
    places = load_places()
    print(len(places))
    for place in filter_places(places, "Udaipur", "see", "Rajasthan"):
        print(place["name"], "-", place["state"])