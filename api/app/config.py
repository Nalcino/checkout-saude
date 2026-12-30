from functools import lru_cache
from typing import Literal

from cryptography.fernet import Fernet
from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Chave pública, usada só no docker-compose e nos testes. Produção a recusa.
DEV_ENCRYPTION_KEY = "ZGV2LW9ubHkta2V5LWRvLW5vdC11c2UtaW4tcHJvZCE="

DEV_SEARCH_KEY = "chave-de-busca-so-para-desenvolvimento"


class Settings(BaseSettings):
    # Sem isto, um erro de configuração imprimiria senhas e chaves no log.
    model_config = SettingsConfigDict(hide_input_in_errors=True)

    # Sem padrão de propósito: esquecer uma delas impede a API de subir.
    environment: Literal["development", "production"]
    database_url: SecretStr
    # Uma ou mais chaves Fernet separadas por vírgula. A primeira cifra; todas decifram.
    encryption_keys: SecretStr
    # Chave dos índices de busca. Trocá-la exige recalcular os índices de todos os contatos.
    search_key: SecretStr = Field(min_length=32)

    # Vazias, o WhatsApp fica desligado.
    evolution_url: str = ""
    evolution_key: SecretStr = SecretStr("")
    # Onde a Evolution entrega as mensagens recebidas, por dentro da rede.
    whatsapp_events_url: str = "http://api:8000/whatsapp/events"

    # Aplicativo da ANX na Meta. Sem os quatro, o Meta Lead Ads fica desligado.
    meta_app_id: str = Field(default="", pattern=r"^[0-9]*$")
    # Assina os avisos. Quem o conhece consegue criar leads em qualquer clínica.
    meta_app_secret: SecretStr = SecretStr("")
    # Só confirma o endereço dos avisos, no cadastro do aplicativo.
    meta_verify_token: SecretStr = SecretStr("")
    # Do usuário do sistema no Gerenciador de Negócios. Alcança as páginas de todas as clínicas.
    meta_token: SecretStr = SecretStr("")
    meta_url: str = "https://graph.facebook.com/v27.0"

    session_idle_minutes: int = 60
    session_max_hours: int = 12
    invite_hours: int = 72

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def cookie_name(self) -> str:
        # O prefixo __Host- faz o navegador exigir Secure, Path=/ e nenhum Domain.
        return "__Host-session" if self.is_production else "session"

    @property
    def whatsapp_enabled(self) -> bool:
        return bool(self.evolution_url and self.evolution_key.get_secret_value())

    @property
    def meta_enabled(self) -> bool:
        return all(self._meta_values())

    def _meta_values(self) -> list[str]:
        secrets = (self.meta_app_secret, self.meta_verify_token, self.meta_token)
        return [self.meta_app_id, *(s.get_secret_value() for s in secrets)]

    def key_list(self) -> list[str]:
        return [k.strip() for k in self.encryption_keys.get_secret_value().split(",") if k.strip()]

    @model_validator(mode="after")
    def check(self) -> "Settings":
        keys = self.key_list()
        if not keys:
            raise ValueError("ENCRYPTION_KEYS está vazia")
        for key in keys:
            try:
                Fernet(key)
            except ValueError:
                # "from None" para a chave não aparecer no erro.
                raise ValueError("ENCRYPTION_KEYS contém uma chave inválida") from None
        dev_search_key = self.search_key.get_secret_value() == DEV_SEARCH_KEY
        if self.is_production and (DEV_ENCRYPTION_KEY in keys or dev_search_key):
            raise ValueError("A chave de desenvolvimento não pode ser usada em produção")
        if self.whatsapp_enabled and len(self.evolution_key.get_secret_value()) < 32:
            raise ValueError("EVOLUTION_KEY precisa de pelo menos 32 caracteres")
        if any(self._meta_values()) and not self.meta_enabled:
            raise ValueError("Preencha as quatro variáveis META_ ou nenhuma")
        if self.meta_enabled and any(len(v) < 32 for v in self._meta_values()[1:]):
            raise ValueError("Os segredos META_ precisam de pelo menos 32 caracteres")
        if self.is_production and not self.meta_url.startswith("https://"):
            raise ValueError("META_URL precisa usar HTTPS em produção")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
