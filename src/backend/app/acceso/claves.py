"""Contraseñas: hash con Argon2id, política mínima y claves temporales."""

from __future__ import annotations

import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

LONGITUD_MINIMA = 12
_ALFABETO_TEMPORAL = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKMNPQRSTUVWXYZ23456789"  # sin caracteres que se confunden
_hasher = PasswordHasher()
_HASH_DE_REFERENCIA = _hasher.hash(secrets.token_urlsafe(16))


class ClaveDebil(ValueError):
    """La contraseña no cumple la política."""


def hashear(clave: str) -> str:
    return _hasher.hash(clave)


def verificar(clave: str, almacenada: str | None) -> bool:
    """Compara una contraseña con su hash.

    Sin hash almacenado (usuario inexistente) verifica contra uno de referencia, para que el tiempo de respuesta no
    revele qué usuarios existen.
    """
    try:
        coincide = _hasher.verify(almacenada or _HASH_DE_REFERENCIA, clave)
    except (VerificationError, InvalidHashError):
        return False
    return coincide and almacenada is not None


def exigir_politica(clave: str, usuario: str) -> None:
    """Longitud mínima y distinta del nombre de usuario (NIST SP 800-63B: longitud antes que composición)."""
    if len(clave) < LONGITUD_MINIMA:
        raise ClaveDebil(f"La contraseña debe tener al menos {LONGITUD_MINIMA} caracteres.")
    if usuario.lower() in clave.lower():
        raise ClaveDebil("La contraseña no debe contener el nombre de usuario.")


def generar_temporal() -> str:
    """Contraseña temporal legible, en cuatro grupos de cuatro caracteres."""
    grupos = ("".join(secrets.choice(_ALFABETO_TEMPORAL) for _ in range(4)) for _ in range(4))
    return "-".join(grupos)
