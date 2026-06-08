import logging
import unicodedata
import re

logger = logging.getLogger(__name__)

# Constants for scoring
W_SIMILARITY = 0.35
W_SVD        = 0.30
W_CAT        = 0.10
W_POP        = 0.10
W_CTX        = 0.10
W_PRICE      = 0.05
MIN_SEMANTIC_SCORE = 0.20

def rerank_candidates(faiss_results: list, user_id: int, analysis: dict, engine) -> list:
    """
    Reranks FAISS candidate products using V4 personalized SVD engine + Semantic Similarity.

    IMPORTANT: Hard filters (forbidden/required keywords, budget, min_semantic_score)
    are ALWAYS applied, even if the SVD engine is not loaded.
    If the engine is unavailable, products are ranked by semantic similarity only.
    """
    enriched = []
    budget           = analysis.get("budget")
    required_keywords = analysis.get("required_keywords", [])
    forbidden_keywords = analysis.get("forbidden_keywords", [])

    engine_ready = bool(engine and getattr(engine, "model", None))

    if not engine_ready:
        logger.warning("[Reranker] SVD engine not loaded — applying hard filters, ranking by similarity.")

    is_known = (user_id in engine.known_users) if engine_ready else False
    if is_known:
        profile   = engine.user_profiles[user_id]
        cat_pref  = profile["category_affinity"]
        user_price = profile["avg_price"]
    else:
        cat_pref  = {}
        user_price = budget if budget else 0.0

    for item in faiss_results:
        pid  = item["product_id"]
        sim  = item["similarity"]
        meta = item["metadata"]

        # ── 1. Hard filters (ALWAYS applied) ──────────────────────────────

        # Minimum semantic quality
        if sim < MIN_SEMANTIC_SCORE:
            continue

        # Strict budget filter (5% tolerance)
        if budget and meta.get("price") and meta["price"] > budget * 1.05:
            continue

        # Build searchable text from name + taxons (normalize accents for robust matching)
        def normalize(text: str) -> str:
            return unicodedata.normalize("NFD", text).encode("ascii", "ignore").decode("utf-8").lower()

        hybrid_text = normalize(meta.get("name", "") + " " + " ".join(meta.get("taxons", [])))

        # Forbidden keywords — hard exclude (check name + taxons)
        if forbidden_keywords:
            if any(normalize(f) in hybrid_text for f in forbidden_keywords):
                logger.debug(f"[Reranker] EXCLUDED pid={pid} ({meta.get('name')}) — forbidden keyword")
                continue

        # Required keywords — at least one must match IN THE PRODUCT NAME ONLY
        # EXCEPT for abstract categories (bricolage, jardin...) which can match taxons.
        context_relevance = 1.0
        if required_keywords:
            name_only = normalize(meta.get("name", ""))
            taxons_list = [normalize(t) for t in meta.get("taxons", [])]
            
            matched = False
            abstract_categories = {"bricol", "lumiere", "jardin", "salon", "chambre", "cuisine", "sport", "camping", "auto", "exterieur", "interieur", "salle de bain", "wc", "nettoyag", "decorat", "salle a manger", "salon de jardin", "machine a laver", "piscine", "outil", "equipement", "materiel"}
            
            for r in required_keywords:
                r_norm = normalize(r)
                # Use regex with word boundaries to prevent 'lit' from matching 'litiere'
                pattern = r"\b" + re.escape(r_norm) + r"\b"
                if re.search(pattern, name_only):
                    matched = True
                    break
                
                # Match taxons using root words
                for abstract in abstract_categories:
                    if abstract in r_norm:
                        if any(abstract in t for t in taxons_list):
                            matched = True
                            break
                if matched: break
                        
            if not matched:
                logger.debug(f"[Reranker] EXCLUDED pid={pid} ({meta.get('name')}) — no required keyword in name/taxon")
                continue

        # ── 2. Scoring ─────────────────────────────────────────────────────
        if engine_ready:
            v4  = engine._score(user_id, pid, cat_pref, user_price)
            svd_score     = max(0.0, (v4["svd_score"] - 1.0) / 4.0)
            cat_aff       = v4["category_affinity"]
            pop           = v4["popularity_in_category"]
            price_penalty = v4["price_penalty"]
            final_score = (
                W_SIMILARITY * sim
                + W_SVD  * svd_score
                + W_CAT  * cat_aff
                + W_POP  * pop
                + W_CTX  * context_relevance
                - W_PRICE * price_penalty
            )
        else:
            svd_score   = 0.0
            final_score = sim  # Fallback: rank purely by semantic similarity

        # Penalty for missing image to prioritize products with photos
        if not meta.get("image_url"):
            final_score -= 1.0

        enriched.append({
            "product_id": pid,
            "name":       meta.get("name"),
            "price":      f"{meta.get('price')} €" if meta.get("price") else None,
            "image_url":  meta.get("image_url"),
            "slug":       meta.get("slug"),
            "similarity": sim,
            "svd":        svd_score,
            "final_score": final_score,
        })

    enriched.sort(key=lambda x: x["final_score"], reverse=True)
    logger.info(f"[Reranker] {len(enriched)} products passed all filters (from {len(faiss_results)} candidates).")
    return enriched
