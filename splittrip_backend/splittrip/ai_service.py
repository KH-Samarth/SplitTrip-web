"""Groq-backed place discovery for the hybrid SplitTrip planner."""
import json
import math
import os
import re

from groq import Groq
from groq import APIConnectionError, APIStatusError


class AIConfigurationError(Exception):
    pass


class AIProviderError(Exception):
    pass


class AIResponseTruncatedError(AIProviderError):
    pass


class AIResponseInvalidError(AIProviderError):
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


def _is_finite_json_number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def _parse_candidates(content, destination):
    try:
        result = _extract_json(content)
    except json.JSONDecodeError as exc:
        raise AIResponseInvalidError("The AI response was not valid JSON.") from exc

    if not isinstance(result, dict):
        raise AIResponseInvalidError("The AI response must be a JSON object.")

    for field in ("title", "summary"):
        if result.get(field) is not None and not isinstance(result[field], str):
            raise AIResponseInvalidError(f"The AI response field '{field}' must be text.")

    places = result.get("places")
    if not isinstance(places, list) or not places:
        raise AIResponseInvalidError("The AI response must contain a non-empty places list.")

    places = places[:35]
    text_fields = ("category", "description", "source_note")
    numeric_fields = ("estimated_cost_inr", "duration_minutes", "preference_score", "quality_score")
    for index, place in enumerate(places):
        if not isinstance(place, dict):
            raise AIResponseInvalidError(f"Place {index + 1} must be a JSON object.")

        name = place.get("name")
        if not isinstance(name, str) or not name.strip():
            raise AIResponseInvalidError(f"Place {index + 1} must have a usable name.")

        for field in text_fields:
            if field in place and not isinstance(place[field], str):
                raise AIResponseInvalidError(f"Place {index + 1} field '{field}' must be text.")

        for field in numeric_fields:
            if field not in place:
                continue
            value = place[field]
            if not _is_finite_json_number(value):
                raise AIResponseInvalidError(f"Place {index + 1} field '{field}' must be a finite number.")
            if field == "estimated_cost_inr" and value < 0:
                raise AIResponseInvalidError(f"Place {index + 1} field '{field}' cannot be negative.")
            if field == "duration_minutes" and value <= 0:
                raise AIResponseInvalidError(f"Place {index + 1} field '{field}' must be positive.")
            if field in ("preference_score", "quality_score") and not 1 <= value <= 10:
                raise AIResponseInvalidError(f"Place {index + 1} field '{field}' must be from 1 to 10.")

        has_latitude = "latitude" in place
        has_longitude = "longitude" in place
        if has_latitude != has_longitude:
            raise AIResponseInvalidError(f"Place {index + 1} must provide both coordinates or neither.")
        if has_latitude:
            latitude, longitude = place["latitude"], place["longitude"]
            if latitude is None or longitude is None:
                if latitude is not None or longitude is not None:
                    raise AIResponseInvalidError(f"Place {index + 1} coordinates must both be numbers or null.")
            elif (
                not _is_finite_json_number(latitude)
                or not _is_finite_json_number(longitude)
                or not -90 <= latitude <= 90
                or not -180 <= longitude <= 180
            ):
                raise AIResponseInvalidError(f"Place {index + 1} coordinates are invalid.")

    return {
        "title": (result.get("title") or f"{destination} trip")[:255],
        "summary": (result.get("summary") or "Candidate attractions discovered for optimization.")[:2000],
        "places": places,
    }


def _compact_retry_prompt(destination, days, budget, preferences):
    return f"""The previous response was truncated or failed JSON/place validation. Retry with a compact response.
Plan discovery for a {days}-day trip to {destination}.
Total attraction budget per person in INR: {budget if budget is not None else 'not specified'}.
Traveller preferences: {preferences or 'a balanced mix of popular attractions, food and relaxed experiences'}.

Return one valid JSON object with a non-empty "places" list of at most 8 DISTINCT real candidates.
Each place must include a non-empty string name, string category, finite numeric estimated_cost_inr,
positive numeric duration_minutes, preference_score and quality_score from 1 to 10, and latitude
and longitude as valid numbers or both null. Keep any description to one short sentence. Do not include
title, summary, source_note, prose or Markdown."""


def _request_candidates(client, model, prompt, max_completion_tokens, destination):
    response = client.chat.completions.create(
        model=model,
        temperature=0.4,
        max_completion_tokens=max_completion_tokens,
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
    choices = getattr(response, "choices", None)
    if not choices:
        raise AIResponseInvalidError("The AI provider returned no completion choices.")

    choice = choices[0]
    finish_reason = getattr(choice, "finish_reason", None)
    if finish_reason == "length":
        raise AIResponseTruncatedError("The AI response reached the completion token limit.")
    if finish_reason != "stop":
        raise AIResponseInvalidError("The AI provider did not finish a complete response.")

    content = getattr(getattr(choice, "message", None), "content", None)
    if not isinstance(content, str) or not content.strip():
        raise AIResponseInvalidError("The AI provider returned an empty response.")
    return _parse_candidates(content, destination)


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

    try:
        try:
            timeout = int(os.getenv("AI_TIMEOUT_SECONDS", "60"))
        except ValueError as exc:
            raise AIConfigurationError("AI_TIMEOUT_SECONDS must be an integer.") from exc

        client = Groq(api_key=api_key, timeout=timeout, max_retries=2)
        try:
            return _request_candidates(client, model, prompt, 8192, destination)
        except (AIResponseTruncatedError, AIResponseInvalidError):
            retry_prompt = _compact_retry_prompt(destination, days, budget, preferences)
            try:
                return _request_candidates(client, model, retry_prompt, 4096, destination)
            except AIResponseTruncatedError as exc:
                raise AIResponseTruncatedError(
                    "The AI response remained truncated after one compact retry."
                ) from exc
            except AIResponseInvalidError as exc:
                raise AIResponseInvalidError(
                    "The AI response remained invalid after one compact retry."
                ) from exc
    except AIConfigurationError:
        raise
    except APIStatusError as exc:
        raise AIProviderError(f"AI provider returned HTTP {exc.status_code}.") from exc
    except APIConnectionError:
        raise AIProviderError("Could not reach the AI provider.") from exc
    except AIProviderError:
        raise
    except Exception as exc:
        raise AIProviderError(f"AI request failed ({type(exc).__name__}).") from exc
