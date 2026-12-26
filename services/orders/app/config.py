from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # non-sensitive
    db_host: str = "mysql"
    db_port: int = 3306
    db_user: str = "devops_user"
    db_name: str = "devops_db"
    products_service_url: str = "http://products:8002"

    # sensitive — required, no default
    db_password: str

settings = Settings()