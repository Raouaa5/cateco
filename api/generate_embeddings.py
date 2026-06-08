import json
import os
import numpy as np
from sentence_transformers import SentenceTransformer
import faiss

METADATA_FILE = "faiss_index/products_metadata.json"
INDEX_FILE = "faiss_index/product.index"

def build_hybrid_text(p):
    """
    Constructs a rich text representation of the product for better semantic matching.
    Includes: name, taxons, description.
    """
    parts = []
    if p.get("name"):
        parts.append(p["name"])
    if p.get("taxons"):
        parts.append(" ".join(p["taxons"]))
    if p.get("description"):
        parts.append(p["description"])
    
    return " | ".join(parts)

def main():
    print(f"Loading metadata from {METADATA_FILE}...")
    if not os.path.exists(METADATA_FILE):
        print("Error: Metadata file not found. Run the PHP generator first.")
        return

    with open(METADATA_FILE, "r", encoding="utf-8") as f:
        products = json.load(f)

    print(f"Loaded {len(products)} products.")

    print("Loading SentenceTransformer model (all-MiniLM-L6-v2)...")
    model = SentenceTransformer('all-MiniLM-L6-v2')

    texts = [build_hybrid_text(p) for p in products]

    print("Encoding texts to embeddings... (This may take a minute)")
    embeddings = model.encode(texts, show_progress_bar=True, convert_to_numpy=True)
    
    # Normalize embeddings for cosine similarity
    faiss.normalize_L2(embeddings)

    dimension = embeddings.shape[1]
    print(f"Embeddings generated. Dimension: {dimension}")

    print("Building FAISS index...")
    # IndexFlatIP is inner product. Since vectors are L2 normalized, IP = Cosine Similarity
    index = faiss.IndexFlatIP(dimension)
    index.add(embeddings)

    os.makedirs("faiss_index", exist_ok=True)
    
    print(f"Saving FAISS index to {INDEX_FILE}...")
    faiss.write_index(index, INDEX_FILE)

    print("Done! FAISS index and embeddings are ready.")

if __name__ == "__main__":
    main()
