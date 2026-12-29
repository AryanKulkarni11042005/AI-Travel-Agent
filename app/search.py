import json
from config import DATA_DIR
from sentence_transformers  import SentenceTransformer
import numpy as np 
model = SentenceTransformer("all-MiniLM-L6-v2")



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

def load_index(places):
    data = np.load(DATA_DIR / "processed" / "index.npz")
    place_ids = [place["id"] for place in places]
    if place_ids != data["ids"].tolist():
        raise ValueError("Index is out of date. Run: uv run python -m scripts.build_index")
    return data["vectors"]


def rank(query, places, model,k = 5) -> list[tuple[float, dict]]:
    ## Ranking
    all_places = load_places()
    vectors = load_index(all_places)
    row_of = {place["id"]: row for row, place in enumerate(all_places)}
    rows = [row_of[place["id"]] for place in places]   # new
    vectors = vectors[rows]
    query_vector = model.encode(query, normalize_embeddings = True)
    scores = vectors @ query_vector
    top = scores.argsort()[::-1] 
    results = []
    for i in top[:k]:
        results.append((scores[i], places[i]))
    return results



if __name__ == "__main__":
    all_places = load_places()
    print(len(all_places))
    places = filter_places(all_places, "Mumbai", "see",)
    query = "Historical British Structure"
    ranks = rank(query, places, model)
    for score, place in ranks:
        print(round(float(score), 3), place["name"])
    