import pytest

from app.model import Role
from app.service.permissions import manageable_roles, organizations_error, sees_all_organizations


def test_who_manages_whom():
    assert manageable_roles("superadmin") == set(Role)
    assert manageable_roles("manager") == {Role.OPERATOR, Role.CLIENT}
    for role in ("operator", "client", "desconhecido"):
        assert manageable_roles(role) == set()
        assert not sees_all_organizations(role)


@pytest.mark.parametrize(
    ("role", "count", "valid"),
    [
        ("client", 0, False),
        ("client", 1, True),
        ("client", 2, False),
        ("operator", 0, True),
        ("operator", 3, True),
        ("manager", 0, True),
        ("manager", 1, False),
        ("superadmin", 1, False),
    ],
)
def test_how_many_organizations_each_role_takes(role, count, valid):
    assert (organizations_error(role, count) is None) == valid
