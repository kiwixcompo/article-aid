"""
routers/llm.py — LLM generation and API key management endpoints.
"""

from __future__ import annotations

import os
from typing import Optional
from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from services.llm_service import PROVIDER_REGISTRY, list_provider_models
from config import get_settings

router = APIRouter(prefix="/llm", tags=["llm"])
settings = get_settings()


class LLMRequest(BaseModel):
    provider: str
    model: str
    prompt: str
    stream: bool = False
    api_key: Optional[str] = None


class SaveKeyRequest(BaseModel):
    provider: str
    api_key: str


class ModelsRequest(BaseModel):
    provider: str
    api_key: Optional[str] = None


@router.post("/generate")
async def llm_generate(payload: LLMRequest):
    provider_cls = PROVIDER_REGISTRY.get(payload.provider.lower())
    if not provider_cls:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown provider '{payload.provider}'. Available: {list(PROVIDER_REGISTRY.keys())}",
        )

    provider = provider_cls()

    try:
        if payload.stream:
            def stream_gen():
                for chunk in provider.generate(
                    payload.prompt,
                    payload.model,
                    stream=True,
                    api_key=payload.api_key,
                ):
                    yield chunk

            return StreamingResponse(stream_gen(), media_type="text/plain")

        result = provider.generate(
            payload.prompt,
            payload.model,
            stream=False,
            api_key=payload.api_key,
        )
        return {"text": result}
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except ConnectionError as ce:
        raise HTTPException(status_code=502, detail=str(ce))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"LLM generation failed: {exc}")


@router.get("/key-status")
async def key_status():
    """Returns which providers have an active API key configured."""
    hf_configured = bool(settings.huggingface_api_key or os.getenv("HUGGINGFACE_API_KEY"))
    cf_configured = bool(
        (settings.cloudflare_account_id or os.getenv("CLOUDFLARE_ACCOUNT_ID"))
        and (settings.cloudflare_api_token or os.getenv("CLOUDFLARE_API_TOKEN"))
    )
    return {
        "groq": bool(settings.groq_api_key or os.getenv("GROQ_API_KEY")),
        "gemini": bool(settings.gemini_api_key or os.getenv("GEMINI_API_KEY")),
        "nvidia": bool(settings.nvidia_api_key or os.getenv("NVIDIA_API_KEY")),
        "cloudflare": cf_configured,
        "openrouter": bool(settings.openrouter_api_key or os.getenv("OPENROUTER_API_KEY")),
        "mistral": bool(settings.mistral_api_key or os.getenv("MISTRAL_API_KEY")),
        "cohere": bool(settings.cohere_api_key or os.getenv("COHERE_API_KEY")),
        "together": bool(settings.together_api_key or os.getenv("TOGETHER_API_KEY")),
        "huggingface": hf_configured,
        "jialinyyzz": True,
        "jialinyyzz_hf_auth": hf_configured,
        "ollama": True,
    }


@router.post("/save-key")
async def save_key(req: SaveKeyRequest):
    """
    Saves an API key to backend/.env and updates in-memory settings.
    """
    provider = req.provider.lower().strip()
    key = req.api_key.strip()
    env_var_name = f"{provider.upper()}_API_KEY"

    # 1. Update in-memory settings
    if hasattr(settings, f"{provider}_api_key"):
        setattr(settings, f"{provider}_api_key", key)
    os.environ[env_var_name] = key

    # 2. Update .env file
    env_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), ".env")
    lines = []
    found = False
    if os.path.exists(env_path):
        with open(env_path, "r", encoding="utf-8") as f:
            lines = f.readlines()

    new_lines = []
    for line in lines:
        if line.startswith(f"{env_var_name}="):
            new_lines.append(f"{env_var_name}={key}\n")
            found = True
        else:
            new_lines.append(line)

    if not found:
        new_lines.append(f"\n{env_var_name}={key}\n")

    with open(env_path, "w", encoding="utf-8") as f:
        f.writelines(new_lines)

    return {"status": "ok", "provider": provider, "saved": True}


@router.post("/models")
async def get_provider_models(req: ModelsRequest):
    """Fetch live available models for the given provider/key (falls back cleanly if offline/no key)."""
    return list_provider_models(req.provider, req.api_key)
