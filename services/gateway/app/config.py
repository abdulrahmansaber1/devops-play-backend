from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # non-sensitive
    auth_service_url: str = "http://localhost:8001"
    products_service_url: str = "http://localhost:8002"
    orders_service_url: str = "http://localhost:8003"
    jwt_algorithm: str = "HS256"

    # sensitive — required, no default
    jwt_secret: str

settings = Settings()