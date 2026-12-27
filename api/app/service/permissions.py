"""Quem pode o quê entre os perfis. Regras puras, sem banco e sem HTTP."""

from app.model.user import Role

STAFF = frozenset({Role.SUPERADMIN, Role.MANAGER})

# O gestor não cria nem altera outro gestor: isso permitiria escalar o próprio acesso.
_MANAGES: dict[str, frozenset[Role]] = {
    Role.SUPERADMIN: frozenset(Role),
    Role.MANAGER: frozenset({Role.OPERATOR, Role.CLIENT}),
}


def manageable_roles(role: str) -> frozenset[Role]:
    return _MANAGES.get(role, frozenset())


def sees_all_organizations(role: str) -> bool:
    return role in STAFF


def organizations_error(role: str, count: int) -> str | None:
    """Confere a quantidade de clínicas vinculadas que cada perfil aceita."""
    if role == Role.CLIENT and count != 1:
        return "O cliente precisa de exatamente uma clínica"
    if role in STAFF and count:
        return "Gestor e superadministrador já acessam todas as clínicas"
    return None
