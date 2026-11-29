from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """All configuration comes from environment variables (see .env.example)."""

    database_url: str
    anthropic_api_key: str = ""
    lmstudio_base_url: str = "http://127.0.0.1:1234/v1"
    openai_compat_name: str = ""
    openai_compat_base_url: str = ""
    openai_compat_api_key: str = ""
    default_provider: str = ""
    default_model: str = ""
    allow_remote_hosting: bool = False
    proposal_cooldown_seconds: float = 30  # between one player's suggestions
    log_dir: str = ""
    log_request_bodies: bool = True
