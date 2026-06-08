import os
import json
import faiss
import numpy as np
from sentence_transformers import SentenceTransformer

METADATA_FILE = "faiss_index/products_metadata.json"
INDEX_FILE = "faiss_index/product.index"

class VectorSearch:
    def __init__(self):
        self.model = None
        self.index = None
        self.metadata = []
        self.id_to_meta = {}

    def load(self):
        print("[VectorSearch] Loading SentenceTransformer...")
        self.model = SentenceTransformer('all-MiniLM-L6-v2')
        
        print("[VectorSearch] Loading FAISS index...")
        if not os.path.exists(INDEX_FILE):
            raise RuntimeError(f"FAISS index not found at {INDEX_FILE}")
        self.index = faiss.read_index(INDEX_FILE)
        
        print("[VectorSearch] Loading metadata...")
        if not os.path.exists(METADATA_FILE):
            raise RuntimeError(f"Metadata not found at {METADATA_FILE}")
        
        with open(METADATA_FILE, "r", encoding="utf-8") as f:
            self.metadata = json.load(f)
            
        for idx, m in enumerate(self.metadata):
            m["faiss_id"] = idx
            self.id_to_meta[m["product_id"]] = m
            
        print(f"[VectorSearch] Ready. Loaded {len(self.metadata)} products in index.")

    def embed_query(self, query: str) -> np.ndarray:
        # Encode and normalize
        emb = self.model.encode([query], convert_to_numpy=True)
        faiss.normalize_L2(emb)
        return emb

    def search(self, query: str, top_k: int = 50, budget: float = None) -> list:
        """
        Returns a list of dicts: {"product_id": int, "similarity": float, "metadata": dict}
        """
        if not self.index or not self.model:
            raise RuntimeError("VectorSearch not loaded. Call load() first.")

        # Pure budget search fallback (no semantic query)
        if not query.strip():
            if budget is not None:
                import random
                cheap_items = [m for m in self.metadata if m.get("price") and m["price"] <= budget * 1.05]
                sampled = random.sample(cheap_items, min(top_k, len(cheap_items)))
                return [{"product_id": m["product_id"], "similarity": 1.0, "metadata": m} for m in sampled]
            return []

        search_k = top_k * 10 if budget else top_k
        query_emb = self.embed_query(query)
        distances, indices = self.index.search(query_emb, search_k)
        
        results = []
        for dist, idx in zip(distances[0], indices[0]):
            if len(results) >= top_k:
                break
            if idx == -1:
                continue
            meta = self.metadata[idx]
            
            if budget and meta.get("price") and meta["price"] > budget * 1.05:
                continue
                
            results.append({
                "product_id": meta["product_id"],
                "similarity": float(dist), # since IP + normalized vectors = cosine similarity
                "metadata": meta
            })
            
        return results

# Singleton instance
vector_searcher = VectorSearch()
