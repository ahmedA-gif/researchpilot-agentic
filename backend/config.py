from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file='.env', extra='ignore')
    database_url: str = 'sqlite:///.data/researchpilot.db'
    app_env: str = 'development'
    data_dir: Path = Path('.data')
    fixture_access: bool = False
    pilot_password: str = ''
    cookie_secure: bool = False
    serverless: bool = False
    inline_worker: bool = True
    allowed_origin: str = 'http://127.0.0.1:5173'
    nvidia_api_key: str = ''
    nvidia_base_url: str = 'https://integrate.api.nvidia.com/v1'
    model_reasoning: str = 'nvidia/nemotron-3.5-super-vl-120b-a12b'
    model_vision: str = 'nvidia/nemotron-3.5-super-vl-120b-a12b'
    model_fast: str = 'nvidia/nemotron-3.5-lightning-30b-a3b'
    model_embed: str = 'nvidia/nemotron-3.5-embed-1b'
    model_rerank: str = 'nvidia/nemotron-3.5-rerank-8b'
    nvidia_rerank_url: str = ''
    openalex_api_key: str = ''


settings = Settings()
