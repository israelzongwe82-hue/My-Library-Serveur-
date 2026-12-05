from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    app_name: str = "MY LIBRARY SERVER"
    app_env: str = "development"
    public_base_url: str = "http://localhost:8000"
    cors_origins: str = "http://localhost:3000"
    database_url: str = "sqlite:///./my_library.db"
    jwt_secret: str = "DEV_ONLY_CHANGE_ME"
    jwt_expire_minutes: int = 90
    admin_username: str = "admin"
    admin_password: str = "CHANGE_ME"
    admin_registration_code: str = ""
    s3_endpoint_url: str | None = None
    s3_region: str = "auto"
    s3_bucket: str | None = None
    s3_access_key_id: str | None = None
    s3_secret_access_key: str | None = None
    s3_presigned_url_seconds: int = 1800
    app_terms_version: str = "1"
    app_terms_text: str = "Conditions d'utilisation de MY LIBRARY."
    app_initial_client_version: str = "1.0.0"
    app_initial_admin_version: str = "1.0.0"
    firebase_service_account_file: str | None = None
    login_max_attempts: int = 8
    login_window_seconds: int = 300
    max_upload_bytes: int = 2 * 1024 * 1024 * 1024
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    @property
    def cors_list(self) -> list[str]:
        return [x.strip() for x in self.cors_origins.split(",") if x.strip()]
settings = Settings()
