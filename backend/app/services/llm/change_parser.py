import ipaddress
import json
import os
import re
from urllib.parse import urlparse

import httpx
from pydantic import BaseModel, Field, ValidationError


class RoomContext(BaseModel):
    id: str
    name: str
    width_m: float


class ParsedChange(BaseModel):
    room_id: str | None = None
    width_m: float | None = Field(default=None, gt=0, le=10000)
    confidence: str
    source: str
    ambiguities: list[str] = Field(default_factory=list)


def provider_settings() -> tuple[str, str | None, str]:
    provider = os.getenv("CONSTRUCTMIND_LLM_PROVIDER", "disabled").strip().lower()
    model = os.getenv("CONSTRUCTMIND_OLLAMA_MODEL") or None
    base_url = os.getenv("CONSTRUCTMIND_OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/")
    return provider, model, base_url


def validate_local_url(base_url: str) -> bool:
    try:
        parsed = urlparse(base_url)
        host = parsed.hostname or ""
        if host == "localhost":
            return parsed.scheme == "http"
        return parsed.scheme == "http" and ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def runtime_status() -> dict:
    provider, model, base_url = provider_settings()
    if provider == "disabled":
        return {"provider": "disabled", "available": False, "model": None, "message": "Local model interpretation is disabled; deterministic parsing remains available."}
    if provider != "ollama":
        return {"provider": provider, "available": False, "model": model, "message": "Unsupported local model provider."}
    if not model:
        return {"provider": provider, "available": False, "model": None, "message": "Set CONSTRUCTMIND_OLLAMA_MODEL to enable an installed Ollama model."}
    if not validate_local_url(base_url):
        return {"provider": provider, "available": False, "model": model, "message": "The configured Ollama endpoint must use localhost or a loopback IP."}
    try:
        response = httpx.get(f"{base_url}/api/tags", timeout=1.5)
        response.raise_for_status()
        installed = {entry.get("name") for entry in response.json().get("models", [])}
        available = model in installed
        return {"provider": provider, "available": available, "model": model,
                "message": "Local model is available." if available else "Configured model is not installed in Ollama."}
    except (httpx.HTTPError, ValueError):
        return {"provider": provider, "available": False, "model": model, "message": "Ollama is not responding at the configured local endpoint."}


def deterministic_parse(text: str, rooms: list[RoomContext]) -> ParsedChange:
    request = text.strip()
    if not request:
        return ParsedChange(confidence="none", source="deterministic", ambiguities=["Enter a change request."])

    # Distinguish a relative request ("2 m wider") from an absolute target width.
    relative = re.search(r"\b(?:by\s+)?(\d+(?:\.\d+)?)\s*(?:m|metres?|meters?)\s+(?:wider|broader)\b", request, re.I)
    absolute = re.search(r"\b(?:width\s*(?:to|of|=)?\s*|wide\s*(?:to)?\s*|widen\s+to\s*)(\d+(?:\.\d+)?)\s*(?:m|metres?|meters?)\b", request, re.I)
    if not absolute:
        absolute = re.search(r"\b(\d+(?:\.\d+)?)\s*(?:m|metres?|meters?)\s+wide\b", request, re.I)
    number = relative or absolute
    if number is None:
        hint = "Specify a supported width, such as 'set Living Room width to 7 m'."
        if re.search(r"\b\d+(?:\.\d+)?\s*(?:m|metres?|meters?)\b", request, re.I):
            hint = "The dimension was found, but its intended operation is unclear. Say 'set width to 7 m' or 'make it 2 m wider'."
        return ParsedChange(confidence="none", source="deterministic", ambiguities=[hint])

    mentioned = [room for room in rooms if room.name.lower() in request.lower()]
    if len(mentioned) > 1:
        return ParsedChange(confidence="none", source="deterministic", ambiguities=["More than one room name matched. Specify one room."])
    if mentioned:
        room = mentioned[0]
    elif len(rooms) == 1:
        room = rooms[0]
    else:
        return ParsedChange(confidence="none", source="deterministic", ambiguities=["Specify which room to change."])

    value = float(number.group(1))
    target = room.width_m + value if relative else value
    if target <= 0:
        return ParsedChange(confidence="none", source="deterministic", ambiguities=["The resulting width must be greater than zero."])
    if target > 10000:
        return ParsedChange(confidence="none", source="deterministic", ambiguities=["The resulting width exceeds the supported 10,000 m limit."])
    return ParsedChange(room_id=room.id, width_m=target, confidence="high", source="deterministic")


def ollama_parse(text: str, rooms: list[RoomContext], model: str, base_url: str) -> ParsedChange | None:
    status = runtime_status()
    if not status["available"]:
        return None
    prompt = {
        "request": text,
        "rooms": [room.model_dump() for room in rooms],
        "instructions": "Return JSON only with room_id and width_m for a supported rectangular room width change. Interpret relative wider/narrower requests using the supplied current width. Never invent a room or dimension. If unclear, return null fields.",
    }
    try:
        response = httpx.post(f"{base_url}/api/chat", json={
            "model": model, "stream": False, "format": "json",
            "messages": [{"role": "user", "content": json.dumps(prompt)}],
        }, timeout=8.0)
        response.raise_for_status()
        content = response.json().get("message", {}).get("content", "")
        payload = json.loads(content)
        result = ParsedChange(room_id=payload.get("room_id"), width_m=payload.get("width_m"),
                              confidence="medium", source="ollama")
        if result.room_id not in {room.id for room in rooms}:
            return None
        return result
    except (httpx.HTTPError, ValueError, TypeError, ValidationError, AttributeError):
        return None


def parse_change(text: str, rooms: list[RoomContext]) -> ParsedChange:
    provider, model, base_url = provider_settings()
    if provider == "ollama" and model and validate_local_url(base_url):
        interpretation = ollama_parse(text, rooms, model, base_url)
        if interpretation:
            return interpretation
    return deterministic_parse(text, rooms)
