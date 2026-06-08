from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel
from typing import List, Optional
import os
import logging
from contextlib import asynccontextmanager

from scorer import RecommenderEngine
from llm.groq_client import groq_client
from embeddings.vector_search import vector_searcher
from reranker import rerank_candidates

logging.basicConfig(level=logging.INFO, format="%(levelname)s:%(name)s:%(message)s")
logger = logging.getLogger(__name__)

# Global engine instances
engine_v4 = None

@asynccontextmanager
async def lifespan(app: FastAPI):
    global engine_v4
    logger.info("[lifespan] Starting up. Loading models and indices...")
    
    # 1. Load V4 Engine
    try:
        model_path = os.getenv("MODEL_PATH", "../ml/svd_model_v4.pkl")
        csv_path = os.getenv("HYBRID_CSV", "../ml/interactions_hybrid.csv")
        engine_v4 = RecommenderEngine(model_path, csv_path)
        logger.info("[lifespan] V4 Engine loaded.")
    except Exception as e:
        logger.error(f"[lifespan] Failed to load V4 Engine: {e}")
        
    # 2. Load FAISS and SentenceTransformer
    try:
        vector_searcher.load()
    except Exception as e:
        logger.error(f"[lifespan] Failed to load VectorSearch: {e}")
        
    yield
    logger.info("[lifespan] Shutting down.")

app = FastAPI(title="CATECO AI Assistant", version="2.0", lifespan=lifespan)

class ChatMessage(BaseModel):
    role: str
    content: str

class ChatRequest(BaseModel):
    user_id: int
    message: str
    history: List[ChatMessage] = []

@app.post("/chat", tags=["AI Shopping Assistant"])
async def chat_endpoint(request: ChatRequest):
    """
    Main entrypoint for the AI Shopping Assistant.
    Pipeline:
    1. Llama 3 (Groq) rewrites query & extracts intents/budgets/keywords
    2. FAISS semantic search retrieves Top 50 candidates
    3. Reranker uses V4 Personalized SVD + semantic similarity + context filtering
    4. Llama 3 (Groq) generates a conversational response
    """
    if not request.message.strip():
        raise HTTPException(status_code=400, detail="Message cannot be empty")
        
    user_id = request.user_id or 0
    message = request.message.strip()
    history = [{"role": h.role, "content": h.content} for h in request.history]
    
    # 1. Intent Extraction & Query Rewriting
    logger.info(f"[chat] Processing query: {message}")
    import asyncio
    loop = asyncio.get_event_loop()
    analysis = await loop.run_in_executor(None, groq_client.analyze_query, message, history)
    
    rewritten_query = analysis.get("rewritten_query", message)
    logger.info(f"[chat] Analysis: {analysis}")
    
    # 2. Vector Search (FAISS) — runs in thread pool to avoid blocking event loop
    try:
        budget = analysis.get("budget")
        faiss_results = await loop.run_in_executor(
            None, lambda: vector_searcher.search(rewritten_query, top_k=50, budget=budget)
        )
        logger.info(f"[chat] FAISS returned {len(faiss_results)} candidates.")
    except Exception as e:
        logger.error(f"[chat] Vector search failed: {e}")
        faiss_results = []
        
    # 3. Reranking & Filtering
    enriched_products = rerank_candidates(faiss_results, user_id, analysis, engine_v4)
    
    # Top 5
    top_5 = enriched_products[:5]
    logger.info(f"[chat] Reranking selected {len(top_5)} final products.")
    
    # 4. Conversational Response — also in thread pool
    reply = await loop.run_in_executor(None, groq_client.generate_conversational_reply, message, top_5, analysis)
    
    return {
        "reply": reply,
        "products": top_5,
        "intent": analysis.get("intent"),
        "category": analysis.get("category"),
        "budget": analysis.get("budget"),
        "main_context": analysis.get("main_context"),
        "required_keywords": analysis.get("required_keywords", []),
        "target_keywords": analysis.get("target_keywords", []),
        "forbidden_keywords": analysis.get("forbidden_keywords", []),
        "rewritten_query": rewritten_query
    }

@app.get("/recommendations", tags=["Recommendations"])
def recommendations_endpoint(user_id: int, top_k: int = 10):
    """
    Returns personalized SVD recommendations for the homepage.
    Fallback to popular products if user is unknown or not enough history.
    """
    if not engine_v4:
        raise HTTPException(status_code=503, detail="SVD Engine not loaded")
        
    try:
        # engine_v4.recommend already returns {"user_id": X, "fallback": bool, "recommendations": [...]}
        return engine_v4.recommend(user_id=user_id, top_k=top_k)
    except Exception as e:
        logger.error(f"[recommendations] Error: {e}")
        raise HTTPException(status_code=500, detail=str(e))
