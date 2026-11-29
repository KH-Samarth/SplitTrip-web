"""Groq-backed itinerary generation using Groq's official Python SDK."""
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


def generate_itinerary(destination, days, budget=None, preferences=""):
    api_key = os.getenv("AI_API_KEY", "").strip()
    model = os.getenv("AI_MODEL", "").strip()
    if not api_key or not model:
        raise AIConfigurationError(
            "AI is not configured yet. Add AI_API_KEY and AI_MODEL to splittrip_backend/.env."
        )

    prompt = f"""Create a practical {days}-day travel itinerary for {destination}.
Budget: {budget if budget is not None else 'not specified'} INR total per person.
Preferences: {preferences or 'balanced mix of popular sights, local food and relaxed time'}.
Return ONLY valid JSON in this exact shape:
{{"title":"Short trip title","summary":"2 sentence overview","days":[{{"day_number":1,"theme":"Day theme","activities":[{{"time":"09:00 AM","activity":"Specific activity/place","notes":"Short useful detail and estimated cost if known"}}]}}]}}
Include exactly {days} day objects. Give 3 to 5 activities per day. Avoid claiming reservations or live opening hours. Do not invent precise prices; use approximate ranges or say verify locally. Keep travel between activities geographically sensible. If information is uncertain, say so in notes."""

    timeout = int(os.getenv("AI_TIMEOUT_SECONDS", "60"))
    try:
        # The official SDK uses a standard HTTP client and identifies itself as
        # an API client, avoiding urllib's default Python-urllib User-Agent.
        client = Groq(api_key=api_key, timeout=timeout, max_retries=2)
        response = client.chat.completions.create(
            model=model,
            temperature=0.7,
            messages=[
                {"role": "system", "content": "You are a careful travel planner. Output valid JSON only."},
                {"role": "user", "content": prompt},
            ],
            response_format={"type": "json_object"},
        )
        content = response.choices[0].message.content
        if not content:
            raise AIProviderError("The AI provider returned an empty response. Please try again.")
        itinerary = _extract_json(content)
    except APIStatusError as exc:
        detail = str(exc)[:500]
        raise AIProviderError(f"AI provider returned HTTP {exc.status_code}: {detail}") from exc
    except APIConnectionError as exc:
        raise AIProviderError(f"Could not reach the AI provider: {exc}") from exc
    except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
        raise AIProviderError("The AI provider returned an invalid itinerary response.") from exc
    except AIProviderError:
        raise
    except Exception as exc:
        raise AIProviderError(f"AI request failed: {str(exc)[:400]}") from exc

    days_data = itinerary.get("days") if isinstance(itinerary, dict) else None
    if not isinstance(days_data, list) or len(days_data) != days:
        raise AIProviderError("The AI response did not contain the requested number of days. Please try again.")

    clean_days = []
    for expected_day, day in enumerate(days_data, start=1):
        if not isinstance(day, dict) or not isinstance(day.get("activities"), list):
            raise AIProviderError("The AI response contained an invalid day. Please try again.")
        activities = []
        for item in day["activities"]:
            if not isinstance(item, dict) or not str(item.get("activity", "")).strip():
                continue
            activities.append({
                "time": str(item.get("time", "Flexible"))[:50],
                "activity": str(item["activity"]).strip()[:255],
                "notes": str(item.get("notes", "")).strip()[:2000],
            })
        if not activities:
            raise AIProviderError(f"The AI response had no activities for day {expected_day}.")
        clean_days.append({
            "day_number": expected_day,
            "theme": str(day.get("theme", f"Day {expected_day}"))[:255],
            "activities": activities,
        })

    return {
        "title": str(itinerary.get("title") or f"{destination} trip")[:255],
        "summary": str(itinerary.get("summary") or "Your generated travel plan.")[:2000],
        "days": clean_days,
    }
