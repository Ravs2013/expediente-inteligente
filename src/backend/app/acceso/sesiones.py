"""Sesiones: JWT HS256 de corta duración firmado con el secreto ``jwt-signing-key``."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt

EMISOR = "expediente-inteligente"
AUDIENCIA = "expediente-web"
LONGITUD_MINIMA_CLAVE = 32


class SesionInvalida(Exception):
    """El token no es válido, venció o corresponde a una sesión revocada."""


@dataclass(frozen=True)
class Sesion:
    """Contenido verificado de un token."""

    usuario: str
    version: int


class EmisorSesiones:
    """Emite y verifica los tokens de sesión.

    El token lleva la versión de sesión de la cuenta: al cambiar la contraseña o desactivar la cuenta, la versión
    aumenta y los tokens anteriores dejan de ser válidos.
    """

    def __init__(self, clave: str, horas: int) -> None:
        self._clave = clave
        self._duracion = timedelta(hours=horas)

    def emitir(self, usuario: str, version: int) -> tuple[str, datetime]:
        ahora = datetime.now(UTC)
        vence = ahora + self._duracion
        contenido = {
            "iss": EMISOR,
            "aud": AUDIENCIA,
            "sub": usuario,
            "ver": version,
            "iat": ahora,
            "exp": vence,
            "jti": uuid.uuid4().hex,
        }
        return jwt.encode(contenido, self._clave, algorithm="HS256"), vence

    def verificar(self, token: str) -> Sesion:
        try:
            contenido = jwt.decode(
                token,
                self._clave,
                algorithms=["HS256"],
                audience=AUDIENCIA,
                issuer=EMISOR,
                options={"require": ["exp", "iat", "sub", "ver"]},
            )
        except jwt.PyJWTError as exc:
            raise SesionInvalida("Sesión inválida o vencida") from exc
        return Sesion(usuario=str(contenido["sub"]), version=int(contenido["ver"]))
