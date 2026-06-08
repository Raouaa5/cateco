"""
============================================================
CATECO — Chatbot Service  (google-genai SDK)
============================================================
Uses: google-genai >= 1.0.0
Model: gemini-2.5-flash  (free tier, available, fast)

ONE call per message:
  → detects intent + extracts category / budget / keywords
  → returns structured JSON
  → semantic context used downstream for V4 pre-filtering
============================================================
"""

import os
import json
import re
import random
import logging
from typing import Optional, List

from google import genai
from google.genai import types

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
MODEL_NAME     = "gemini-2.5-flash"

# ─────────────────────────────────────────────────────────
# CATEGORY SYNONYM NORMALIZATION
# ─────────────────────────────────────────────────────────
CATEGORY_SYNONYMS: dict[str, str] = {
    # Cuisine (specific contexts first)
    "cuisine":       "cuisine",
    "bureau":        "maison",
    "chambre":       "maison",
    # Maison / ameublement (generic)
    "salon":         "maison",
    "ameublement":   "maison",
    "meubles":       "maison",
    "meuble":        "maison",
    "décoration":    "maison",
    "decoration":    "maison",
    "déco":          "maison",
    "deco":          "maison",
    "intérieur":     "maison",
    "interieur":     "maison",
    "maison":        "maison",
    "home":          "maison",
    "mobilier":      "maison",
    # Jardin
    "jardin":        "jardin",
    "jardinage":     "jardin",
    "extérieur":     "jardin",
    "exterieur":     "jardin",
    "plante":        "jardin",
    "terrasse":      "jardin",
    "outdoor":       "jardin",
    # Sport
    "sport":         "sport",
    "fitness":       "sport",
    "musculation":   "sport",
    "running":       "sport",
    "vélo":          "sport",
    "velo":          "sport",
    # Bricolage / outillage
    "bricolage":     "bricolage",
    "outillage":     "bricolage",
    "outil":         "bricolage",
    "outils":        "bricolage",
    "diy":           "bricolage",
    "travaux":       "bricolage",
    # Camping / outdoor
    "camping":       "camping",
    "randonnée":     "camping",
    "randonnee":     "camping",
    "tente":         "camping",
    "bivouac":       "camping",
    # Automobile / véhicule
    "automobile":    "automobile",
    "voiture":       "automobile",
    "moto":          "automobile",
    "auto":          "automobile",
    "véhicule":      "automobile",
    "vehicule":      "automobile",
    # Anti-insectes
    "insecte":       "insecte",
    "insectes":      "insecte",
    "moustique":     "insecte",
    "nuisible":      "insecte",
    "anti-insecte":  "insecte",
    # Cadeau
    "cadeau":        "cadeau",
    "cadeaux":       "cadeau",
    "gift":          "cadeau",
    "anniversaire":  "cadeau",
    # Sécurité
    "sécurité":      "securite",
    "securite":      "securite",
    "protection":    "securite",
}

# ─────────────────────────────────────────────────────────
# SEMANTIC CONTEXT MAP  (fallback when Gemini is unavailable)
# Maps normalized contexts/synonyms to (required_keywords, target_keywords, forbidden_keywords)
# ─────────────────────────────────────────────────────────
CONTEXT_SEMANTIC_MAP: dict[str, dict] = {
    # ── Salon / Séjour ────────────────────────────────────
    "salon": {
        "required": ["salon", "sejour", "canape", "canapé", "meuble tv", "table basse", "fauteuil"],
        "target":   ["canape", "canapé", "fauteuil", "table basse", "meuble tv", "sofa", "pouf",
                     "banquette", "bibliotheque", "étagère", "tapis", "miroir", "salon", "sejour"],
        "forbidden": ["wc", "toilette", "papier", "conservation", "barbecue", "tente", "chariot",
                      "remorque", "moteur", "filtre", "pompe", "lit", "chambre", "bureau", "jardin"],
    },
    # ── Ameublement général ───────────────────────────────
    "ameublement": {
        "required": ["meuble", "canape", "table", "chaise", "commode", "armoire", "lit", "bureau"],
        "target":   ["canape", "canapé", "fauteuil", "table", "chaise", "meuble", "commode",
                     "etagere", "armoire", "bureau", "buffet", "console", "lit", "matelas", "salon"],
        "forbidden": ["wc", "papier toilette", "conservation", "tente", "chariot", "remorque", "jardin"],
    },
    # ── Chambre ───────────────────────────────────────────
    "chambre": {
        "required": ["lit", "chambre", "matelas", "sommier", "chevet", "armoire"],
        "target":   ["lit", "matelas", "commode", "armoire", "sommier", "drap", "oreiller",
                     "couette", "linge de lit", "chevet", "chambre"],
        "forbidden": ["wc", "barbecue", "tente", "jardin", "chariot", "moteur", "cuisine", "salon"],
    },
    # ── Bureau / Home Office ──────────────────────────────
    "bureau": {
        "required": ["bureau", "chaise bureau", "fauteuil bureau", "lampe bureau", "rangement bureau"],
        "target":   ["bureau", "chaise de bureau", "fauteuil bureau", "tabouret", "rangement",
                     "lampe bureau", "etagere", "organiseur", "tiroir", "moniteur", "repose pied"],
        "forbidden": ["wc", "barbecue", "tente", "piscine", "chariot", "remorque", "jardin", "lit", "salon"],
    },
    # ── Cuisine (Sub-contexts) ────────────────────────────
    "cuisine_furniture": {
        "required": ["cuisine", "meuble cuisine", "desserte", "etagere cuisine", "table cuisine", "tabouret bar"],
        "target":   ["meuble cuisine", "desserte", "etagere cuisine", "table cuisine", "tabouret bar", "rangement cuisine", "plan de travail"],
        "forbidden": ["tv", "television", "chaussure", "lit", "chambre", "wc", "bureau", "jardin", "voiture", "salon", "canape"],
    },
    "cuisine_decor": {
        "required": ["decoration cuisine", "horloge cuisine", "nappe", "deco murale", "cuisine"],
        "target":   ["decoration cuisine", "horloge cuisine", "nappe", "deco murale", "rangement deco", "cuisine"],
        "forbidden": ["tv", "television", "chaussure", "lit", "chambre", "wc", "bureau", "jardin", "voiture", "salon", "canape", "electromenager"],
    },
    "cuisine_appliance": {
        "required": ["micro-onde", "grille-pain", "cafetiere", "blender", "four", "electromenager", "cuisine"],
        "target":   ["micro-onde", "grille-pain", "cafetiere", "blender", "four", "mixeur", "electromenager", "cuisson"],
        "forbidden": ["tv", "television", "chaussure", "lit", "chambre", "wc", "bureau", "jardin", "voiture", "salon", "canape"],
    },
    "cuisine": {
        "required": ["cuisine", "kitchen", "rangement cuisine", "meuble cuisine", "desserte", "etagere cuisine", "vaisselle", "casserole", "evier", "cuisson", "table cuisine", "tabouret bar", "micro-onde", "electromenager", "plan de travail"],
        "target":   ["casserole", "poele", "couteau", "ustensile", "four", "mixeur", "planche",
                     "couverts", "assiette", "verre", "saladier", "cuisine", "cuisinier", "desserte", "tabouret"],
        "forbidden": ["tv", "television", "chaussure", "lit", "chambre", "wc", "bureau", "jardin", "voiture", "canape", "tente", "chariot", "remorque"],
    },
    # ── Camping / Outdoor ─────────────────────────────────
    "camping": {
        "required": ["camping", "tente", "sac couchage", "bivouac", "randonnee"],
        "target":   ["tente", "sac de couchage", "sac couchage", "lampe camping", "rechaud",
                     "randonnee", "gourde", "bivouac", "camp", "camping", "matelas gonflable"],
        "forbidden": ["salon", "canape", "bureau", "wc", "chariot", "remorque", "tv", "cuisine", "lit"],
    },
    # ── Jardin ────────────────────────────────────────────
    "jardin": {
        "required": ["jardin", "terrasse", "tondeuse", "barbecue", "salon jardin", "plante", "abri"],
        "target":   ["jardin", "tondeuse", "arrosoir", "plante", "serre", "terrasse", "barbecue",
                     "parasol", "salon jardin", "abri", "outillage jardin", "taille-haie", "binette",
                     "balai jardin", "pic", "tuteur", "pot", "jardiniere"],
        "forbidden": ["wc", "bureau", "chambre", "sport", "musculation", "salon", "lit", "cuisine"],
    },
    # ── Bricolage / Outillage ─────────────────────────────
    "bricolage": {
        "required": ["bricolage", "outil", "perceuse", "tournevis", "scie", "ponceuse", "meuleuse"],
        "target":   ["tournevis", "perceuse", "marteau", "scie", "outil", "vis", "cheville",
                     "pince", "cle", "niveau", "ponceuse", "meuleuse", "ciseau", "coffret"],
        "forbidden": ["canape", "wc", "tente", "salon", "sport", "cuisine", "lit", "jardin"],
    },
    # ── Sport / Fitness ───────────────────────────────────
    "sport": {
        "required": ["sport", "fitness", "musculation", "entrainement", "haltere", "yoga", "tapis fitness", "cardio", "gym", "velo", "running", "boxe", "exercice"],
        "target":   ["haltere", "haltères", "velo", "vélo", "tapis fitness", "corde a sauter",
                     "musculation", "fitness", "yoga", "boxe", "gym", "cardio", "running",
                     "exercice", "entrainement", "elastique", "kettlebell", "barre", "sport",
                     "poids", "jeu sport", "ballon", "raquette", "natation"],
        "forbidden": ["chariot", "remorque", "bricolage", "wc", "meuble", "jardin",
                      "voiture", "cuisine", "tente", "conservation", "papier", "lit", "salon"],
    },
    # ── Automobile / Véhicule ─────────────────────────────
    "automobile": {
        "required": ["automobile", "voiture", "auto", "moto"],
        "target":   ["voiture", "auto", "moto", "huile", "filtre", "nettoyage auto", "housse",
                     "compresseur", "degivreur", "balai", "accessoire voiture"],
        "forbidden": ["canape", "tente", "wc", "sport", "cuisine", "lit", "salon", "jardin"],
    },
    # ── Maison (général) ─────────────────────────────────
    "maison": {
        "required": ["maison", "meuble", "decoration"],
        "target":   ["meuble", "canape", "table", "chaise", "commode", "rangement", "etagere",
                     "lit", "salon", "decoration", "miroir", "lampe", "tapis"],
        "forbidden": ["wc", "papier toilette", "conservation", "chariot", "remorque"],
    },
    # ── Piscine / Eau ────────────────────────────────────
    "piscine": {
        "required": ["piscine", "nage", "natation"],
        "target":   ["piscine", "nage", "maillot", "parasol", "gonflable", "pompe piscine",
                     "plage", "serviette", "bouee", "natation"],
        "forbidden": ["wc", "bureau", "tente", "bricolage", "salon", "chambre"],
    },
    # ── Insectes / Protection ────────────────────────────
    "insecte": {
        "required": ["insecte", "moustique", "nuisible", "repulsif"],
        "target":   ["moustiquaire", "insecticide", "piege", "anti moustique", "anti insecte",
                     "repulsif", "destructeur nuisible"],
        "forbidden": ["canape", "sport", "bricolage", "meuble"],
    },
    # ── Sécurité ─────────────────────────────────────────
    "securite": {
        "required": ["securite", "alarme", "camera", "cadenas"],
        "target":   ["cadenas", "alarme", "camera", "coffre fort", "antivol", "securite"],
        "forbidden": ["canape", "sport", "jardin", "meuble"],
    },
}


# ─────────────────────────────────────────────────────────
# VARIED REPLY TEMPLATES  (randomly selected per intent)
# ─────────────────────────────────────────────────────────
TEMPLATES = {
    "category_search": [
        "J'ai trouvé des produits dans cette catégorie pour vous ! 😊",
        "Voici ma sélection dans ce domaine :",
        "Cette sélection correspond bien à votre recherche :",
        "Parfait ! Voici des articles qui pourraient vous intéresser :",
        "J'ai sélectionné ces produits spécialement pour vous :",
    ],
    "budget_request": [
        "Voici les meilleurs produits dans votre budget ! 💰",
        "J'ai trouvé ces articles compatibles avec votre budget :",
        "Ces produits sont dans votre gamme de prix :",
        "Voici une sélection adaptée à votre budget :",
        "Des bonnes affaires pour vous dans cette fourchette de prix :",
    ],
    "recommendation_request": [
        "Voici ma sélection personnalisée pour vous ! ✨",
        "J'ai trouvé ces produits qui pourraient vous plaire :",
        "Quelques idées qui pourraient vous intéresser :",
        "Voici des produits que je vous recommande :",
        "Ma sélection du moment, rien que pour vous :",
    ],
    "greeting": [
        (
            "Bonjour ! 👋 Je suis votre assistant shopping CATECO. "
            "Je peux vous recommander des produits personnalisés, "
            "filtrer par budget ou catégorie. Que recherchez-vous ?"
        ),
    ],
    "explanation_request": [
        "Je vais vous expliquer pourquoi ce produit vous a été recommandé :",
    ],
    "unknown": [
        "Voici quelques produits populaires qui pourraient vous intéresser :",
        "Je vous propose cette sélection :",
    ],
}

# ─────────────────────────────────────────────────────────
# SYSTEM INSTRUCTION
# ─────────────────────────────────────────────────────────
SYSTEM_INSTRUCTION = (
    "Tu es l'assistant shopping de CATECO, une boutique française en ligne. "
    "Tu réponds TOUJOURS en français, de façon concise (2-3 phrases max). "
    "Tu ne génères JAMAIS de faux produits — les produits réels seront affichés séparément. "
    "CATECO vend : jardin, sport, maison, camping, bricolage, automobile, anti-insectes."
)

# ─────────────────────────────────────────────────────────
# UNIFIED PROMPT  (single call → full structured context)
# ─────────────────────────────────────────────────────────
UNIFIED_PROMPT = '''Message de l\'utilisateur : "{message}"

Analyse ce message et réponds en JSON UNIQUEMENT (pas de markdown, pas de ```, juste le JSON brut).

{{
  "intent": "...",
  "category": null,
  "budget": null,
  "main_context": null,
  "required_keywords": [],
  "target_keywords": [],
  "forbidden_keywords": [],
  "keywords": [],
  "needs_recommendation": true,
  "reply": "..."
}}

=== RÈGLES INTENT ===
- "recommendation_request" : recommandations personnalisées générales
- "budget_request"          : budget ou prix maximum mentionné ("50€", "pas cher", "moins de 80€")
- "category_search"         : catégorie spécifique mentionnée (jardin, sport, maison, salon, ameublement, etc.)
- "explanation_request"     : pourquoi un produit est recommandé
- "greeting"                : salutation / demande d\'aide
- "unknown"                 : tout le reste

NOTE : si l\'utilisateur mentionne à la fois une catégorie ET un budget, utilise "category_search" comme intent principal, et remplis quand même "budget".

=== RÈGLES CATEGORY ===
Catégorie normalisée (mot unique, en français) si mentionnée dans le message, sinon null.
Exemples de mapping :
- "salon", "ameublement", "décoration", "meuble", "intérieur" → "maison"
- "jardinage", "plantes", "terrasse", "extérieur" → "jardin"
- "bricolage", "outils", "travaux" → "bricolage"
- "sport", "fitness", "musculation", "vélo" → "sport"
- "camping", "randonnée", "tente" → "camping"
- "voiture", "moto", "auto" → "automobile"
- "moustique", "insecte", "nuisible" → "insecte"
- "cadeau", "anniversaire", "gift" → "cadeau"
Retourne null si aucune catégorie n\'est identifiable.

=== RÈGLES BUDGET ===
Montant numérique entier en euros (ex: 50). Null si aucun budget.
- "pas cher" / "bon marché" → 30
- "abordable" → 50
- "moins de X€" → X

=== RÈGLES KEYWORDS & CONTEXTE ===
- "main_context" : Le contexte précis du besoin utilisateur. S'il s'agit d'une sous-catégorie spécifique (ex: "cuisine_furniture", "cuisine_decor", "cuisine_appliance"), utilise cette clé précise. Null si recherche générale sans contexte.
- "required_keywords" : Liste de mots ou entités OBLIGATOIRES qui doivent être présents (dans le nom du produit ou sa catégorie Sylius) pour valider le contexte. (ex: pour "cuisine" → ["cuisine", "kitchen", "rangement cuisine", "meuble cuisine", "evier", "cuisson"]). Max 10 mots.
- "target_keywords" : Liste des sous-catégories ou produits cibles idéaux pour ce contexte (ex: pour "salon" → ["canapé", "table basse", "fauteuil", "meuble tv"]). Max 5 mots.
- "forbidden_keywords" : Liste de mots ou concepts stricts à exclure totalement car hors contexte. TRÈS IMPORTANT pour l'isolation (ex: pour "cuisine" → ["tv", "télévision", "chaussure", "lit", "chambre", "wc", "bureau", "jardin", "voiture", "canapé"]). Max 10 mots.
- "keywords" : Liste des mots-clés importants restants (noms communs, adjectifs). Max 5 mots.

=== RÈGLES NEEDS_RECOMMENDATION ===
true si on doit afficher des produits (tous les intents sauf greeting et explanation_request).

=== RÈGLES REPLY ===
Courte intro (1-2 phrases max) avant les produits. Ne liste JAMAIS de produits dans le reply.
'''

EXPLANATION_PROMPT = (
    "L'utilisateur demande pourquoi ce produit lui a été recommandé.\n\n"
    "Scores du moteur de recommandation V4 :\n"
    "- Score SVD (filtrage collaboratif) : {svd_score}\n"
    "- Affinité catégorie (0=faible, 1=forte) : {cat_affinity}\n"
    "- Popularité dans catégorie (0=peu populaire, 1=très populaire) : {popularity}\n"
    "- Pénalité de prix (0=dans sa gamme, 1=hors budget) : {price_penalty}\n\n"
    "Génère une explication naturelle en français (2-3 phrases).\n"
    "Ne mentionne pas les noms techniques des scores.\n"
    "Commence par \"Ce produit vous est recommandé car...\""
)


class ChatbotService:
    def __init__(self):
        if not GEMINI_API_KEY:
            raise RuntimeError("GEMINI_API_KEY is not set.")
        # Disable automatic retries so that 429 errors fall back immediately instead of blocking for minutes
        self.client = genai.Client(
            api_key=GEMINI_API_KEY,
            http_options={"api_version": "v1beta"} # using a generic dict since there's no direct retry disable in 1.0 client init without config
        )
        logger.info("[chatbot] google-genai client initialized. Model: %s", MODEL_NAME)

    def process_message(self, message: str, history: list) -> dict:
        """
        Single Gemini call: detects intent + extracts full context.
        Returns: { intent, category, budget, keywords, reply, needs_recommendation }
        """
        logger.info("[chatbot] ─── NEW MESSAGE ───────────────────────")
        logger.info("[chatbot] Input message: %r", message)

        contents = self._build_contents(history, message)

        try:
            import threading
            
            result_container = {}
            def _call_gemini():
                try:
                    res = self.client.models.generate_content(
                        model=MODEL_NAME,
                        contents=contents,
                        config=types.GenerateContentConfig(
                            system_instruction=SYSTEM_INSTRUCTION,
                            temperature=0.1,
                            max_output_tokens=400,
                        ),
                    )
                    result_container['response'] = res
                except Exception as e:
                    result_container['error'] = e

            t = threading.Thread(target=_call_gemini, daemon=True)
            t.start()
            t.join(timeout=2.5)

            if t.is_alive():
                logger.warning("[chatbot] Gemini timed out (>2.5s) — using keyword fallback.")
                raise TimeoutError("Gemini timed out.")
            if 'error' in result_container:
                raise result_container['error']
            if 'response' not in result_container:
                raise RuntimeError("Empty response from Gemini")
                
            response = result_container['response']

            raw = response.text.strip()
            logger.debug("[chatbot] Gemini raw response: %s", raw)

            # Strip accidental markdown fences
            raw_clean = re.sub(r"```(?:json)?", "", raw).strip().rstrip("`").strip()
            parsed    = json.loads(raw_clean)

            intent        = parsed.get("intent", "unknown")
            category      = parsed.get("category")
            budget        = parsed.get("budget")
            main_context  = parsed.get("main_context")
            required_kws  = parsed.get("required_keywords", [])
            target_kws    = parsed.get("target_keywords", [])
            forbidden_kws = parsed.get("forbidden_keywords", [])
            keywords      = parsed.get("keywords", [])
            reply         = parsed.get("reply", "")
            needs         = parsed.get("needs_recommendation", True)

            # Validate intent
            valid_intents = {
                "recommendation_request", "budget_request", "category_search",
                "explanation_request", "greeting", "unknown"
            }
            if intent not in valid_intents:
                intent = "unknown"

            # Normalize category through synonym map
            if category:
                category = self._normalize_category(str(category).lower().strip())

            # Also scan keywords for category clues if category still null
            if not category and keywords:
                for kw in keywords:
                    normalized = self._normalize_category(kw.lower().strip())
                    if normalized:
                        category = normalized
                        logger.info("[chatbot] Category inferred from keyword %r → %r", kw, category)
                        break

            # Enrich from CONTEXT_SEMANTIC_MAP if Gemini returned them empty or to supplement
            ctx_key = main_context or category
            if ctx_key:
                ctx_map = CONTEXT_SEMANTIC_MAP.get(ctx_key.lower()) or {}
                if ctx_map:
                    if not required_kws:
                        required_kws = ctx_map.get("required", [])
                    if not target_kws:
                        target_kws = ctx_map.get("target", [])
                    forbidden_kws = list(set(forbidden_kws + ctx_map.get("forbidden", [])))
                    logger.info("[chatbot] Enriched from CONTEXT_SEMANTIC_MAP[%s]: required=%s", ctx_key, required_kws)

            # Use template reply if Gemini gave something generic
            template_reply = random.choice(TEMPLATES.get(intent, TEMPLATES["unknown"]))
            if not reply or len(reply) < 10:
                reply = template_reply

            logger.info("[chatbot] Intent     : %s", intent)
            logger.info("[chatbot] Category   : %s", category)
            logger.info("[chatbot] Context    : %s | Required=%s | Targets=%s | Forbidden=%s", main_context, required_kws, target_kws, forbidden_kws)
            logger.info("[chatbot] Budget     : %s", budget)
            logger.info("[chatbot] Keywords   : %s", keywords)

            return {
                "intent":               intent,
                "category":             category,
                "budget":               float(budget) if budget is not None else None,
                "main_context":         main_context,
                "required_keywords":    required_kws,
                "target_keywords":      target_kws,
                "forbidden_keywords":   forbidden_kws,
                "keywords":             keywords,
                "reply":                reply,
                "needs_recommendation": needs,
            }

        except json.JSONDecodeError as e:
            logger.warning("[chatbot] JSON parse error: %s — raw: %r", e, raw if "raw" in dir() else "")
            return self._keyword_fallback(message)

        except Exception as e:
            logger.error("[chatbot] Gemini call failed: %s", e)
            return self._keyword_fallback(message)

    def generate_explanation(self, product: dict, history: list) -> str:
        """Generate a personalized explanation for why a product was recommended."""
        prompt = EXPLANATION_PROMPT.format(
            svd_score     = product.get("svd_score",              "N/A"),
            cat_affinity  = product.get("category_affinity",      "N/A"),
            popularity    = product.get("popularity_in_category", "N/A"),
            price_penalty = product.get("price_penalty",          "N/A"),
        )
        try:
            response = self.client.models.generate_content(
                model=MODEL_NAME,
                contents=prompt,
                config=types.GenerateContentConfig(
                    system_instruction=SYSTEM_INSTRUCTION,
                    temperature=0.6,
                    max_output_tokens=200,
                ),
            )
            return response.text.strip()
        except Exception as e:
            logger.warning("[chatbot] Explanation generation failed: %s", e)
            return (
                "Ce produit vous est recommandé car il correspond à vos "
                "préférences de catégorie et à votre gamme de prix habituelle."
            )

    # ── Helpers ───────────────────────────────────────────
    @staticmethod
    def _normalize_category(raw: str) -> Optional[str]:
        """Normalize a raw category string using the synonym map."""
        if not raw:
            return None
        # Direct match
        if raw in CATEGORY_SYNONYMS:
            return CATEGORY_SYNONYMS[raw]
        # Partial match (substring)
        for key, val in CATEGORY_SYNONYMS.items():
            if key in raw or raw in key:
                return val
        return None

    @staticmethod
    def _build_contents(history: list, message: str) -> list:
        """Build Gemini contents list from conversation history + new message."""
        contents = []
        for item in history[-4:]:
            role    = "user" if item.get("role") == "user" else "model"
            content = str(item.get("content", ""))[:200]
            contents.append({"role": role, "parts": [{"text": content}]})

        prompt = UNIFIED_PROMPT.format(message=message)
        contents.append({"role": "user", "parts": [{"text": prompt}]})
        return contents

    @staticmethod
    def _keyword_fallback(message: str) -> dict:
        """Keyword-based fallback when Gemini JSON parsing fails."""
        msg = message.lower()

        # Budget detection
        budget_match = re.findall(r"(\d+)\s*(?:€|eur|euros?)", msg)
        has_budget_word = any(k in msg for k in ["pas cher", "bon march", "économ", "budget", "moins de", "abordable"])

        if budget_match or has_budget_word:
            budget = float(budget_match[0]) if budget_match else 50.0
            return {
                "intent": "budget_request",
                "category": None,
                "budget": budget,
                "main_context": None,
                "target_keywords": [],
                "forbidden_keywords": [],
                "keywords": [],
                "reply": random.choice(TEMPLATES["budget_request"]),
                "needs_recommendation": True,
            }

        # Category detection via synonym map — enrich with semantic hints
        for key, normalized in CATEGORY_SYNONYMS.items():
            if key in msg:
                ctx_map = CONTEXT_SEMANTIC_MAP.get(key) or CONTEXT_SEMANTIC_MAP.get(normalized) or {}
                return {
                    "intent": "category_search",
                    "category": normalized,
                    "budget": None,
                    "main_context": key,
                    "required_keywords": ctx_map.get("required", []),
                    "target_keywords": ctx_map.get("target", [key]),
                    "forbidden_keywords": ctx_map.get("forbidden", []),
                    "keywords": [],
                    "reply": random.choice(TEMPLATES["category_search"]),
                    "needs_recommendation": True,
                }

        # Greeting
        if any(k in msg for k in ["bonjour", "salut", "hello", "aide", "help"]):
            return {
                "intent": "greeting",
                "category": None,
                "budget": None,
                "main_context": None,
                "target_keywords": [],
                "forbidden_keywords": [],
                "keywords": [],
                "reply": TEMPLATES["greeting"][0],
                "needs_recommendation": False,
            }

        # Default: general recommendation
        return {
            "intent": "recommendation_request",
            "category": None,
            "budget": None,
            "main_context": None,
            "target_keywords": [],
            "forbidden_keywords": [],
            "keywords": [],
            "needs_recommendation": True,
            "reply": random.choice(TEMPLATES["recommendation_request"])
        }
