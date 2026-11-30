"""
config.py — Application settings loaded from environment variables.
"""
from pydantic_settings import BaseSettings
from functools import lru_cache


class Settings(BaseSettings):
    # App
    app_name: str = "ArticleAid"
    app_debug: bool = False

    # Database
    database_url: str = "sqlite+aiosqlite:///./articleaid.db"

    # LLM providers
    groq_api_key: str = ""
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    nvidia_api_key: str = ""
    nvidia_model: str = "nvidia/nemotron-3.5-lightning-30b-a3b"
    cloudflare_account_id: str = ""
    cloudflare_api_token: str = ""
    cloudflare_model: str = "@cf/meta/llama-3.1-8b-instruct"
    openrouter_api_key: str = ""
    mistral_api_key: str = ""
    cohere_api_key: str = ""
    together_api_key: str = ""
    huggingface_api_key: str = ""
    jialinyyzz_space_url: str = "https://jialinyyzz-humanizer.hf.space"
    ollama_base_url: str = "http://localhost:11434"

    # Humanizer & Free-Only Policy
    humanizer_free_only: bool = True
    humanizer_daily_limit: int = 25000

    # Journal APIs
    sherpa_romeo_api_key: str = ""

    # AI Detector APIs (optional)
    undetectable_api_key: str = ""

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        extra = "ignore"


@lru_cache()
def get_settings() -> Settings:
    return Settings()
