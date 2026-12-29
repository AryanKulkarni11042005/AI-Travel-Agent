from config import DATA_DIR
from app.search import model, load_places
import numpy as np 



if __name__ == "__main__":
    places = load_places()
    list_of_texts = []
    list_of_ids = []
    for place in places:
        list_of_texts.append(place["text"])
        list_of_ids.append(place["id"])

    vectors = model.encode(list_of_texts, normalize_embeddings=True, show_progress_bar=True)

    np.savez(DATA_DIR / "processed" / "index.npz", vectors = vectors, ids= list_of_ids)
    # data = np.load(DATA_DIR / "processed" / "index.npz")
    # print(data["vectors"].shape, len(data["ids"]))

