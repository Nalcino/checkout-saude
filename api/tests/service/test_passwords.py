import pytest

from app.security import is_guessable


@pytest.mark.parametrize(
    "password",
    [
        "Senha@123456",
        "clinica@2026",
        "111111111111",
        "123456789012",
        "qwertyuiopas",
        "Admin!Admin!1",
    ],
)
def test_the_first_guesses_of_an_attacker_are_refused(password):
    assert is_guessable(password)


@pytest.mark.parametrize(
    "password", ["uma frase longa 42", "cavalo bateria grampo", "xK9#mQ2$vL7w"]
)
def test_good_passwords_are_accepted(password):
    assert not is_guessable(password)
