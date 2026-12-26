from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    db_host: str = "mysql"
    db_port: int = 3306
    db_user: str = "devops_user"
    db_name: str = "devops_db"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60

    db_password: str
    jwt_secret: str

settings = Settings()