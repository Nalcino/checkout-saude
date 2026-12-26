from functools import lru_cache
from typing import Literal

from cryptography.fernet import Fernet
from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Chave pública, usada só no docker-compose e nos testes. Produção a recusa.
DEV_ENCRYPTION_KEY = "ZGV2LW9ubHkta2V5LWRvLW5vdC11c2UtaW4tcHJvZCE="


class Settings(BaseSettings):
    # Sem isto, um erro de configuração imprimiria senhas e chaves no log.
    model_config = SettingsConfigDict(hide_input_in_errors=True)

    # Sem padrão de propósito: esquecer uma delas impede a API de subir.
    environment: Literal["development", "production"]
    database_url: SecretStr
    # Uma ou mais chaves Fernet separadas por vírgula. A primeira cifra; todas decifram.
    encryption_keys: SecretStr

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
        if self.is_production and DEV_ENCRYPTION_KEY in keys:
            raise ValueError("A chave de desenvolvimento não pode ser usada em produção")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
