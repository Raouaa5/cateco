import os
import json
import logging
import asyncio
from functools import lru_cache
from groq import Groq

logger = logging.getLogger(__name__)

class GroqClient:
    def __init__(self):
        self.api_key = os.getenv("GROQ_API_KEY")
        if not self.api_key:
            logger.warning("[GroqClient] GROQ_API_KEY is not set!")
        self.client = Groq(api_key=self.api_key)
        # llama-3.1-8b-instant: fastest Groq model for structured JSON extraction
        self.model = "llama-3.1-8b-instant"
        self._query_cache: dict = {}  # Simple in-memory cache for repeated queries

    def analyze_query(self, message: str, history: list) -> dict:
        """
        Rewrites the query and extracts context, keywords, budget.
        Returns a JSON structure.
        """
        prompt = f"""Analyse cette requête shopping et retourne un JSON. Requête: "{message}"

JSON requis (tous les champs obligatoires):
{{
  "intent": "recommendation_request"|"category_search"|"budget_request"|"explanation_request",
  "category": string|null,
  "main_context": string|null,
  "required_keywords": [],
  "forbidden_keywords": [],
  "target_keywords": [],
  "budget": float|null,
  "rewritten_query": string
}}

RÈGLES required_keywords (logique OU — au moins 1 doit être dans le NOM du produit ou le TAXON):
- Extrais TOUJOURS le NOM PRINCIPAL du produit ou de la catégorie (ex: "piscine", "table", "bureau", "chaise", "bricolage"). Ne laisse JAMAIS [] vide sauf si c'est juste un budget ("moins de 20€").
- Corrige TOUJOURS l'orthographe et met au SINGULIER (ex: "arrosoire" -> "arrosoir", "fauteuils" -> "fauteuil").
- 1 seul mot clé physique court. JAMAIS de phrase ("meuble de bureau" → "bureau", "équipement de piscine" → "piscine").
- JAMAIS de mots fonctionnels ("rangement","bois","jardin","extérieur","équipement","accessoire"). 
- Catégorie générale → radical (ex: "nettoy","bricol","déco").
- Salon intérieur → ["salon","canapé","fauteuil","meuble tv","table basse"]. Salon extérieur → ["salon de jardin","fauteuil de jardin","transat"].

RÈGLES forbidden_keywords (à utiliser avec PRÉCAUTION) :
- N'interdis "jardin", "exterieur", "plein air" QUE si l'utilisateur précise EXPLICITEMENT qu'il veut de l'intérieur (ex: "fauteuil de salon", "fauteuil d'intérieur").
- Enfant/jouet/bébé: ["chat","chats","chien","chiens","animal"]
- Si le contexte (intérieur/extérieur) n'est pas précisé (ex: "fauteuil"), laisse [] vide pour ne bloquer aucun produit du catalogue.

RÈGLES rewritten_query:
- Garde UNIQUEMENT l'objet précis demandé par le client (ex: "fauteuil", "lit pliable").
- Retire les mots inutiles ("je cherche", "pas cher", "à bas prix").
- Ne remplace JAMAIS par une longue liste générique (ex: ne remplace pas "fauteuil" par "meuble salon canapé fauteuil table").
- Si le client demande une catégorie générale sans objet précis (ex: "des trucs de jardin"), mets "jardin".
- Concepts mixtes (ex: "outils décoration") → garder uniquement la finalité (ex: "décoration")
- budget: si fourchette → prendre la valeur MAX

Réponds UNIQUEMENT avec l'objet JSON, sans markdown.
"""
        
        # ── FAST PATH: Bypass LLM for the vast majority of shopping queries ──
        msg_lower = message.strip().lower()
        
        # --- Step 1: Extract budget ---
        budget_val = None
        import re
        # Patterns: "moins de 50", "budget 100", "max 200", "100 euros", "50€", "bas prix"/"pas cher"
        budget_patterns = [
            r"(?:moins de|budget de|budget|max|maximum)\s*(\d+(?:[.,]\d+)?)\s*(?:euros?|eur|€)?(?:\b|\s|$)",
            r"(\d+(?:[.,]\d+)?)\s*(?:euros?|eur|€)\s*(?:max|maximum|maxi)?(?:\b|\s|$)",
            r"(\d+(?:[.,]\d+)?)\s*(?:euros?|eur|€)\s*au\s*(?:plus|max)(?:\b|\s|$)",
            r"avec\s+un\s+budget\s+de\s*(\d+(?:[.,]\d+)?)(?:\b|\s|$)",
        ]
        for pat in budget_patterns:
            m = re.search(pat, msg_lower)
            if m:
                budget_val = float(m.group(1).replace(',', '.'))
                break

        import re
        # Strip filler prefixes using regex
        core_query = re.sub(
            r"^(?:j\s*veux\s+(?:des\s+|un\s+|une\s+)?|je\s*veux\s+(?:des\s+|un\s+|une\s+)?|je\s*cherche\s+(?:des\s+|un\s+|une\s+)?|montre\s*moi\s+(?:des\s+|un\s+)?|avez-?vous\s+des\s+|montrez\s*moi\s+des\s+|je\s*voudrais\s+(?:un\s+|une\s+|des\s+)?|des\s+|un\s+|une\s+|les\s+|idées?\s+(?:de\s+|d['’]\s*)?)+",
            "", msg_lower
        ).strip()

        # Normalize common tricky terms
        core_query = core_query.replace("ameublement", "meuble")
        
        # --- Step 3: Strip trailing filler words ---
        filler_suffixes = [
            "à bas prix", "a bas prix", "pas cher", "pas trop cher", "bon marché",
            "bon marche", "moins cher", "de qualité", "de qualite", "s'il te plait",
            "s'il vous plait", "svp", "stp", "please",
        ]
        for suf in filler_suffixes:
            if core_query.endswith(suf):
                core_query = core_query[:-len(suf)].strip()
        # Also strip budget from core_query if it was extracted
        if budget_val:
            core_query = re.sub(
                r"\s*(?:à\s+)?(?:avec\s+un\s+budget\s+de?\s*|avec\s+budget\s+|budget\s+de?\s*|moins\s+de\s*)?\d+(?:[.,]\d+)?\s*(?:euros?|eur|€)?\s*(?:max|maxi|maximum)?\s*",
                "", core_query
            ).strip()
        
        # --- Step 4: Extract demographic/context modifiers ---
        main_context = None
        for_context_patterns = [
            (r"pour enfant|pour les enfants|pour mon enfant|pour bébé|pour bebe", "enfant"),
            (r"pour homme|pour les hommes|pour mon mari|pour papa", "homme"),
            (r"pour femme|pour les femmes|pour ma femme|pour maman", "femme"),
            (r"pour chien|pour mon chien", "chien"),
            (r"pour chat|pour mon chat", "chat"),
            (r"cadeau pour enfant|cadeau enfant", "cadeau-enfant"),
            (r"cadeau pour homme|cadeau homme", "cadeau-homme"),
            (r"cadeau pour femme|cadeau femme", "cadeau-femme"),
            (r"cadeau", "cadeau"),
        ]
        for pat, ctx in for_context_patterns:
            if re.search(pat, msg_lower):
                main_context = ctx
                break
        
        # --- Step 5: Decide Fast Path eligibility ---
        # Complex triggers that require LLM interpretation
        complex_triggers = [
            "salle à manger", "salle a manger", "salle de bain", "salon de jardin",
            "machine à laver", "machine a laver", "lave-linge",
            "d'angle", "de coin", "pour deux",
        ]
        is_complex = any(ct in msg_lower for ct in complex_triggers)
        
        # Core must still be meaningful (not empty after stripping)
        core_clean = re.sub(r"\b(pour|avec|dans|les|des|une|aux|est|qui|que|mon|ton|son|mes|tes|ses|nos|vos|pas|sur|par|ces|cet|ma|ta|sa|en|le|la|du|au|enfant|enfants|homme|femme|chien|chat|cadeau|achat|produit|produits|article|articles|chose|choses|truc|trucs)\b", "", core_query).strip()
        
        # Trigger Fast Path if: non-complex AND (has a product keyword, or has context, or has a budget)
        if not is_complex and (core_clean or main_context or budget_val):
            # Extract required keywords from the clean core
            stop_words = {"pour", "avec", "dans", "les", "des", "une", "aux", "est",
                          "qui", "que", "ton", "son", "mes", "tes", "ses", "nos", "vos",
                          "pas", "sur", "par", "mon", "ces", "cet", "ma", "ta", "sa",
                          "en", "le", "la", "du", "au",
                          "recommandation", "recommandations", "recommande", "recommande-moi", "recommandez-moi", "populaire", "populaires",
                          "produit", "produits", "article", "articles", "budget"}
            fast_req = []
            for w in core_clean.split():
                if len(w) >= 3 and w not in stop_words:
                    fast_req.append(w)
                    if w.endswith('s') or w.endswith('x'):
                        fast_req.append(w[:-1])  # singular form
                    if w.endswith('ing') and not w.endswith('jardin'):
                        fast_req.append(w[:-3])  # strip -ing  (jardinage -> jardin)
                        
            # Intelligent indoor/outdoor filtering
            forbidden = []
            indoor_keywords = {"salon", "maison", "interieur", "chambre", "cuisine", "canapé", "canape"}
            if any(w in indoor_keywords for w in fast_req) or any(w in indoor_keywords for w in msg_lower.split()):
                if "jardin" not in msg_lower and "exterieur" not in msg_lower and "extérieur" not in msg_lower:
                    forbidden.extend(["jardin", "exterieur", "extérieur", "plein air", "terrasse"])
            
            logger.info(f"[GroqClient] FAST PATH: core='{core_clean}' budget={budget_val} ctx={main_context} req={fast_req} forb={forbidden}")
            return {
                "intent": "recommendation_request",
                "category": None,
                "main_context": main_context or core_clean or None,
                "required_keywords": fast_req,
                "forbidden_keywords": forbidden,
                "target_keywords": [],
                "budget": budget_val,
                "rewritten_query": core_clean or main_context or "",
            }

        # ── LLM PATH: For complex queries ──
        try:
            # Simple in-memory cache key
            cache_key = message.strip().lower()[:120]
            if cache_key in self._query_cache:
                logger.info(f"[GroqClient] Cache HIT for query: {cache_key[:40]}...")
                return self._query_cache[cache_key]

            response = self.client.chat.completions.create(
                messages=[
                    {"role": "system", "content": "You are a helpful JSON-only API."},
                    {"role": "user", "content": prompt}
                ],
                model=self.model,
                temperature=0.0,
                max_tokens=400,
                response_format={"type": "json_object"}
            )
            content = response.choices[0].message.content
            result = json.loads(content)
            # Cache the result (max 256 entries)
            if len(self._query_cache) >= 256:
                self._query_cache.pop(next(iter(self._query_cache)))
            self._query_cache[cache_key] = result
            return result
        except Exception as e:
            logger.error(f"[GroqClient] analyze_query failed: {e}")
            return {
                "intent": "recommendation_request",
                "category": None,
                "main_context": None,
                "required_keywords": [],
                "forbidden_keywords": [],
                "target_keywords": [],
                "budget": None,
                "rewritten_query": message
            }

    def generate_conversational_reply(self, message: str, products: list, analysis: dict) -> str:
        """
        Generates a natural conversational reply presenting the products.
        Uses a fast template-based approach (no LLM call) to minimize latency.
        """
        if not products:
            return "Je n'ai pas trouvé de produits parfaitement adaptés à votre recherche dans notre catalogue. Essayez avec d'autres mots-clés !"

        category = analysis.get("category") or analysis.get("main_context") or ""
        budget = analysis.get("budget")
        count = len(products)

        # Build a contextual intro with dynamic, engaging templates
        import random
        is_mapped = False
        ctx_display = category
        if category:
            mapping = {
                "cadeau-enfant": "un cadeau pour enfant",
                "cadeau-homme": "un cadeau pour homme",
                "cadeau-femme": "un cadeau pour femme",
                "enfant": "les enfants",
                "homme": "les hommes",
                "femme": "les femmes",
                "chien": "votre chien",
                "chat": "votre chat",
                "cadeau": "un super cadeau"
            }
            if category in mapping:
                ctx_display = mapping[category]
                is_mapped = True
            else:
                ctx_display = f"« {category} »"

        if budget and category:
            if is_mapped:
                intros = [
                    f"Super, j'ai trouvé {count} produit(s) parfaits pour {ctx_display}, tout en respectant votre budget de {budget:.0f}€ !",
                    f"Voici une sélection de {count} article(s) pour {ctx_display} à moins de {budget:.0f}€. J'espère que ça vous plaira !",
                    f"Défi relevé ! Voici {count} produit(s) pour {ctx_display} qui rentrent dans votre budget de {budget:.0f}€ :"
                ]
            else:
                intros = [
                    f"Super, j'ai trouvé {count} produit(s) sur le thème {ctx_display} dans votre budget de {budget:.0f}€ !",
                    f"Voici {count} suggestion(s) autour de {ctx_display} à moins de {budget:.0f}€ :",
                    f"Excellente idée ! Voici {count} pépite(s) pour {ctx_display} sans dépasser les {budget:.0f}€."
                ]
            intro = random.choice(intros)
            
        elif category:
            if is_mapped:
                intros = [
                    f"Excellente recherche ! Voici {count} produit(s) parfaits pour {ctx_display} :",
                    f"J'ai exactement ce qu'il vous faut. Voici {count} article(s) idéaux pour {ctx_display} :",
                    f"Laissez-vous inspirer par ces {count} suggestion(s) pour {ctx_display} !"
                ]
            else:
                intros = [
                    f"Très bon choix ! Voici {count} produit(s) parfaits sur le thème {ctx_display} :",
                    f"J'ai exactement ce qu'il vous faut. Voici {count} article(s) en lien avec {ctx_display} :",
                    f"C'est noté ! Voici notre meilleure sélection de {count} produit(s) pour votre recherche {ctx_display} :"
                ]
            intro = random.choice(intros)
            
        elif budget:
            intros = [
                f"J'ai trouvé {count} article(s) géniaux qui rentrent pile poil dans votre budget de {budget:.0f}€ !",
                f"Voici une belle sélection de {count} produit(s) à moins de {budget:.0f}€ :",
                f"Mission accomplie : voici {count} proposition(s) en dessous de {budget:.0f}€."
            ]
            intro = random.choice(intros)
        else:
            intros = [
                f"Nous avons trouvé {count} produit(s) qui pourraient vous intéresser !",
                f"Voici {count} coup(s) de cœur sélectionnés spécialement pour vous :",
                f"J'ai déniché ces {count} article(s) qui devraient beaucoup vous plaire :"
            ]
            intro = random.choice(intros)

        return intro

groq_client = GroqClient()
