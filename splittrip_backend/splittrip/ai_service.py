"""Groq-backed place discovery for the hybrid SplitTrip planner."""
import json
import os
import re

from groq import Groq
from groq import APIConnectionError, APIStatusError


class AIConfigurationError(Exception):
    pass


class AIProviderError(Exception):
    pass


def _extract_json(text):
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.IGNORECASE)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start >= 0 and end > start:
            return json.loads(text[start:end + 1])
        raise


def generate_place_candidates(destination, days, budget=None, preferences=""):
    """Use AI for natural-language interpretation and candidate discovery only."""
    api_key = os.getenv("AI_API_KEY", "").strip()
    model = os.getenv("AI_MODEL", "").strip()
    if not api_key or not model:
        raise AIConfigurationError(
            "AI is not configured. Add AI_API_KEY and AI_MODEL to splittrip_backend/.env."
        )

    prompt = f"""Plan discovery for a {days}-day trip to {destination}.
Total attraction budget per person in INR: {budget if budget is not None else 'not specified'}.
Traveller preferences: {preferences or 'a balanced mix of popular attractions, food and relaxed experiences'}.

Do NOT write a day-by-day itinerary. Return 18 to 25 DISTINCT real attraction/place candidates in this JSON shape:
{{
 "title":"Short trip title",
 "summary":"Brief overview",
 "places":[
  {{
   "name":"Recognisable real place name",
   "category":"nature|history|food|culture|adventure|shopping|relaxation|other",
   "description":"One concise useful sentence",
   "estimated_cost_inr":500,
   "duration_minutes":90,
   "preference_score":8,
   "quality_score":8,
   "latitude":15.2993,
   "longitude":74.1240,
   "source_note":"Coordinates and costs are approximate estimates; verify locally"
  }}
 ]
}}

Rules:
- Include a variety of relevant places in and around the requested destination, but avoid impractical long-distance day trips.
- preference_score is 1-10 based on the user's stated interests; quality_score is 1-10 for general visitor appeal.
- estimated_cost_inr is an approximate per-person attraction/activity cost, excluding hotel, flights and most meals. Use 0 only when genuinely free.
- duration_minutes should usually be 45-180.
- Coordinates must be plausible approximate coordinates for the named place, not random coordinates. If uncertain, set latitude and longitude to null.
- Do not invent exact opening hours, availability, reservations or precise prices.
- Do not duplicate places or create generic entries like "explore the city".
- Output valid JSON only."""

    timeout = int(os.getenv("AI_TIMEOUT_SECONDS", "60"))
    try:
        client = Groq(api_key=api_key, timeout=timeout, max_retries=2)
        response = client.chat.completions.create(
            model=model,
            temperature=0.4,
            max_completion_tokens=8192,
            reasoning_effort="low",
            reasoning_format="hidden",
            messages=[
                {
                    "role": "system",
                    "content": "You are a careful travel research assistant. Return valid JSON only and never invent certainty."
                },
                {"role": "user", "content": prompt},
            ],
            response_format={"type": "json_object"},
        )
        content = response.choices[0].message.content
        if not content:
            raise AIProviderError("The AI provider returned an empty response.")
        result = _extract_json(content)
    except APIStatusError as exc:
        raise AIProviderError(f"AI provider returned HTTP {exc.status_code}: {str(exc)[:400]}") from exc
    except APIConnectionError as exc:
        raise AIProviderError(f"Could not reach the AI provider: {exc}") from exc
    except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
        raise AIProviderError("The AI provider returned invalid place data.") from exc
    except AIProviderError:
        raise
    except Exception as exc:
        raise AIProviderError(f"AI request failed: {str(exc)[:400]}") from exc

    places = result.get("places") if isinstance(result, dict) else None
    if not isinstance(places, list) or not places:
        raise AIProviderError("The AI response did not contain attraction candidates.")
    return {
        "title": str(result.get("title") or f"{destination} trip")[:255],
        "summary": str(result.get("summary") or "Candidate attractions discovered for optimization.")[:2000],
        "places": places[:35],
    }
