from reranker import rerank_candidates
from embeddings.vector_search import vector_searcher

vector_searcher.load()

analysis = {
    'forbidden_keywords': ['jardin', 'exterieur', 'bricolage', 'lampe de travail'],
    'required_keywords': ['salon', 'ameublement'],
    'budget': None,
    'main_context': 'salon_indoor'
}

results = vector_searcher.search("idees d'ameublement pour mon salon", top_k=50)
print('FAISS raw top 10:')
for r in results[:10]:
    print(' ', r['product_id'], r['metadata']['name'], '| sim:', round(r['similarity'],3))

print()

class MockEngine:
    user_profiles = {}
    known_users = set()
    def _score(self, *args, **kwargs):
        return {'svd_score': 3.0, 'category_affinity': 0.5, 'popularity_in_category': 0.5, 'price_penalty': 0.0}

print('After reranking:')
ranked = rerank_candidates(results, 0, analysis, MockEngine())
for p in ranked[:10]:
    print(' ', p['product_id'], p['name'])
