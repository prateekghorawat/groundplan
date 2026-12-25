from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]

DESIGN_MODEL = "gpt-6.2-sol"
JUDGE_MODEL = "gpt-6.3-astra"
LISTEN_MODEL = "gpt-live-transcribe"
NOTES_MODEL = "gpt-6-luna"

PRICES = {
    "gpt-6.2-sol": (2.0, 0.10, 2.50, 10.0),
    "gpt-6.3-astra": (8.0, 0.40, 10.0, 40.0),
    "gpt-6-luna": (0.1, 0.01, 0.125, 0.5),
}
WEB_SEARCH_PRICE = 0.01
LISTEN_PRICE = 0.017

MAX_OUTPUT_TOKENS = 30_000
MAX_SEARCHES = 6
MAX_CONVERSATION = 120_000
MAX_REQUEST = 1_000_000
MAX_ASKS = 50
MAX_PARTS = 100
KEEP_UNDO = 60


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    openai_api_key: SecretStr = SecretStr("")
    openai_base_url: str = "https://api.openai.com/v1"
    database_url: str = f"sqlite:///{(ROOT / 'data' / 'groundplan.db').as_posix()}"
    daily_limit_usd: float = 5.0
    langfuse_public_key: str = ""
    langfuse_secret_key: SecretStr = SecretStr("")
    langfuse_base_url: str = "https://cloud.langfuse.com"
    allowed_hosts: list[str] = ["localhost", "127.0.0.1"]


settings = Settings()
