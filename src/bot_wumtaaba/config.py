from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    whatsapp_token: SecretStr = SecretStr("")
    whatsapp_phone_number_id: str = ""
    whatsapp_agreements_flow_id: str = Field(default="", pattern=r"^[0-9]*$")
    whatsapp_agreements_flow_mode: Literal["draft", "published"] = "draft"
    meta_app_secret: SecretStr = SecretStr("")
    webhook_verify_token: SecretStr = SecretStr("")
    gemini_api_key: SecretStr = SecretStr("")
    burkimbia_api_url: str = "https://bia-backend.fly.dev/api/v1"
    burkimbia_api_key: SecretStr = SecretStr("")
    burkimbia_translation_model: str = "bia-translation-v1-fast"
    burkimbia_timeout_seconds: int = Field(default=330, ge=5, le=360)
    runpod_api_key: SecretStr = SecretStr("")
    runpod_api_base_url: str = "https://api.runpod.ai/v2"
    runpod_transcription_endpoint_id: str = ""
    runpod_speech_endpoint_id: str = ""
    runpod_timeout_seconds: int = Field(default=330, ge=5, le=600)
    moore_neon_enabled: bool = False
    mac_bridge_api_key: SecretStr = SecretStr("")
    burkimbia_yaaba_enabled: bool = False
    graph_version: str = "v25.0"
    transcription_model: str = "gemini-3.8-flash"
    extraction_model: str = "gemini-3.8-flash"
    french_tts_model: str = "gemini-3.1-flash-tts-preview"
    database_url: SecretStr = SecretStr("")
    database_schema: str = "wuumtaaba"
    supabase_url: str = ""
    supabase_api_key: SecretStr = SecretStr("")
    media_bucket: str = "wuumtaaba-media"
    # All bot, experiment and annotation audio uses the existing private Tigris bucket.
    annotation_bucket: str = "burkimbia-store"
    aws_endpoint_url_s3: str = "https://t3.storage.dev"
    aws_region: str = "auto"
    aws_access_key_id: SecretStr = SecretStr("")
    aws_secret_access_key: SecretStr = SecretStr("")
    aws_session_token: SecretStr = SecretStr("")
    # 0 = never; on Fly the bot stops itself once idle, and the next request starts it again.
    idle_shutdown_seconds: int = Field(default=0, ge=0)
    public_access: bool = False
    allowed_senders: str = ""
    max_audio_bytes: int = Field(default=14_000_000, ge=1024, le=14_000_000)
    max_messages_per_hour: int = Field(default=30, ge=1)
    retention_days: int = Field(default=0, ge=0)
    reminder_enabled: bool = True
    reminder_template_name: str = ""
    reminder_template_language: str = "fr"
    # Modèle Meta du rappel commerçant hors fenêtre de 24 h ; bouton URL …/rappel/{{1}}.
    merchant_reminder_template_name: str = ""
    admin_password: SecretStr = SecretStr("")
    admin_cookie_secure: bool = True
    support_contact: str = "L’équipe Wuumtaaba"
    # Lien « plus de détails » vers l’app mobile, ex. https://app.example/accord/{reference}.
    # Vide : aucun lien affiché (l’app n’a pas encore de lien profond).
    app_agreement_url: str = ""

    @property
    def senders(self) -> set[str]:
        return {s.strip().lstrip("+") for s in self.allowed_senders.split(",") if s.strip()}

    def validate_live(self) -> None:
        missing = [key for key in (
            "whatsapp_token", "meta_app_secret", "webhook_verify_token", "gemini_api_key",
            "database_url", "aws_access_key_id", "aws_secret_access_key",
        ) if not getattr(self, key).get_secret_value()]
        if not self.whatsapp_phone_number_id.isdigit():
            missing.append("whatsapp_phone_number_id")
        if (not self.public_access and not self.senders) or not all(s.isdigit() for s in self.senders):
            missing.append("allowed_senders")
        if len(self.webhook_verify_token.get_secret_value()) < 24:
            missing.append("webhook_verify_token (24 caractères minimum)")
        if missing:
            raise ValueError("Configuration manquante ou invalide : " + ", ".join(missing))
