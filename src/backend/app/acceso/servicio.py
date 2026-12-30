"""Inicio de sesión, cambio de contraseña y administración de cuentas."""

from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass
from datetime import UTC, datetime

from ..config import Settings
from ..limites import VentanaDeslizante
from . import claves
from .modelos import Rol, Usuario
from .repositorio import Cuenta, RepositorioCuentas
from .sesiones import LONGITUD_MINIMA_CLAVE, EmisorSesiones, SesionInvalida

log = logging.getLogger("expediente.acceso")

INTENTOS_POR_CUENTA = 5
MINUTOS_DE_BLOQUEO = 5
INTENTOS_POR_IP = 20
_USUARIO_VALIDO = re.compile(r"[a-z0-9][a-z0-9._-]{2,39}")


class ErrorAcceso(ValueError):
    """La operación sobre la cuenta no es válida."""


class CredencialesInvalidas(ErrorAcceso):
    """Usuario o contraseña incorrectos."""


class AccesoBloqueado(ErrorAcceso):
    """Demasiados intentos fallidos para la cuenta o la dirección IP."""


class CuentaNoEncontrada(ErrorAcceso):
    """No existe la cuenta indicada."""


@dataclass(frozen=True)
class SesionIniciada:
    token: str
    vence: datetime
    cuenta: Cuenta


class ServicioAcceso:
    def __init__(self, repo: RepositorioCuentas, emisor: EmisorSesiones) -> None:
        self._repo = repo
        self._emisor = emisor
        self._fallos_por_ip = VentanaDeslizante(INTENTOS_POR_IP, ventana_s=300)

    @classmethod
    def desde_settings(cls, repo: RepositorioCuentas, settings: Settings) -> ServicioAcceso:
        clave = settings.secreto("jwt_signing_key", minimo=LONGITUD_MINIMA_CLAVE)
        return cls(repo, EmisorSesiones(clave, settings.jwt_horas))

    # ------------------------------------------------------------------ sesiones
    async def iniciar_sesion(self, usuario: str, clave: str, ip: str) -> SesionIniciada:
        usuario = usuario.strip().lower()
        if self._fallos_por_ip.agotada(ip):
            raise AccesoBloqueado("Demasiados intentos fallidos. Espera unos minutos.")
        cuenta = await self._repo.obtener(usuario)
        if cuenta and cuenta.bloqueado_hasta and cuenta.bloqueado_hasta > datetime.now(UTC):
            raise AccesoBloqueado("La cuenta está bloqueada por intentos fallidos. Espera unos minutos.")
        # Argon2 ocupa CPU a propósito: se ejecuta fuera del bucle de eventos.
        coincide = await asyncio.to_thread(claves.verificar, clave, cuenta.clave_hash if cuenta else None)
        if cuenta is None or not coincide or not cuenta.activo:
            self._fallos_por_ip.registrar(ip)
            if cuenta is not None:
                await self._repo.registrar_fallo(usuario, umbral=INTENTOS_POR_CUENTA, minutos=MINUTOS_DE_BLOQUEO)
            log.warning("Inicio de sesión rechazado", extra={"ip": ip})
            raise CredencialesInvalidas("Usuario o contraseña incorrectos")
        await self._repo.registrar_acceso(usuario)
        log.info("Inicio de sesión", extra={"rol": cuenta.rol.value})
        return self._nueva_sesion(cuenta)

    async def cuenta_de_token(self, token: str) -> Cuenta:
        """Cuenta vigente de un token. Lanza ``SesionInvalida`` si fue desactivada o su contraseña cambió."""
        sesion = self._emisor.verificar(token)
        cuenta = await self._repo.obtener(sesion.usuario)
        if cuenta is None or not cuenta.activo or cuenta.version_sesion != sesion.version:
            raise SesionInvalida("La sesión ya no es válida")
        return cuenta

    async def cambiar_clave(self, usuario: str, actual: str, nueva: str) -> SesionIniciada:
        """Cambia la contraseña del propio usuario y devuelve una sesión nueva (las anteriores se invalidan)."""
        cuenta = await self._repo.obtener(usuario)
        if cuenta is None or not await asyncio.to_thread(claves.verificar, actual, cuenta.clave_hash):
            raise CredencialesInvalidas("La contraseña actual no es correcta")
        if nueva == actual:
            raise ErrorAcceso("La contraseña nueva debe ser distinta de la actual.")
        actualizada = await self._repo.cambiar_clave(usuario, await self._hash_valido(nueva, usuario), temporal=False)
        if actualizada is None:
            raise CuentaNoEncontrada(f"No existe la cuenta «{usuario}».")
        return self._nueva_sesion(actualizada)

    def _nueva_sesion(self, cuenta: Cuenta) -> SesionIniciada:
        token, vence = self._emisor.emitir(cuenta.usuario, cuenta.version_sesion)
        return SesionIniciada(token, vence, cuenta)

    # ------------------------------------------------------------------ administración de cuentas
    async def listar(self) -> list[Cuenta]:
        return await self._repo.listar()

    async def crear(self, usuario: str, nombre: str, rol: Rol, equipo: str | None, *, creado_por: str) -> tuple[Cuenta, str]:
        """Crea una cuenta y devuelve su contraseña temporal, que el usuario debe cambiar al entrar."""
        usuario = usuario.strip().lower()
        if not _USUARIO_VALIDO.fullmatch(usuario):
            raise ErrorAcceso("El usuario lleva de 3 a 40 caracteres: letras minúsculas, números, punto, guion o guion bajo.")
        temporal = claves.generar_temporal()
        cuenta = await self._repo.crear(
            usuario, nombre.strip(), rol, equipo, await asyncio.to_thread(claves.hashear, temporal), temporal=True, creado_por=creado_por
        )
        log.info("Cuenta creada", extra={"rol": rol.value})
        return cuenta, temporal

    async def actualizar(self, usuario: str, *, nombre: str, rol: Rol, equipo: str | None, activo: bool, autor: Usuario) -> Cuenta:
        if usuario == autor.id and (rol is not Rol.SUPERVISOR or not activo):
            raise ErrorAcceso("No puedes quitarte el rol de supervisor ni desactivar tu propia cuenta.")
        cuenta = await self._repo.actualizar(usuario, nombre=nombre.strip(), rol=rol, equipo=equipo, activo=activo)
        if cuenta is None:
            raise CuentaNoEncontrada(f"No existe la cuenta «{usuario}».")
        return cuenta

    async def restablecer_clave(self, usuario: str) -> tuple[Cuenta, str]:
        """Asigna una contraseña temporal nueva y cierra las sesiones de la cuenta."""
        temporal = claves.generar_temporal()
        cuenta = await self._repo.cambiar_clave(usuario, await asyncio.to_thread(claves.hashear, temporal), temporal=True)
        if cuenta is None:
            raise CuentaNoEncontrada(f"No existe la cuenta «{usuario}».")
        log.info("Contraseña restablecida por un supervisor")
        return cuenta, temporal

    @staticmethod
    async def _hash_valido(clave: str, usuario: str) -> str:
        try:
            claves.exigir_politica(clave, usuario)
        except claves.ClaveDebil as exc:
            raise ErrorAcceso(str(exc)) from exc
        return await asyncio.to_thread(claves.hashear, clave)


async def asegurar_supervisor_inicial(repo: RepositorioCuentas, settings: Settings) -> None:
    """Crea la primera cuenta de supervisor si la base no tiene usuarios.

    La contraseña llega en ``SUPERVISOR_INICIAL_CLAVE`` (secreto de Key Vault) y es temporal: se cambia al entrar.
    """
    if await repo.existe_alguna():
        return
    if settings.supervisor_inicial_clave is None:
        log.warning("No hay cuentas y SUPERVISOR_INICIAL_CLAVE no está configurada: créalas con `python -m app.cli usuarios crear`")
        return
    clave = settings.supervisor_inicial_clave.get_secret_value()
    await repo.crear(
        settings.supervisor_inicial, "Supervisor", Rol.SUPERVISOR, None, await asyncio.to_thread(claves.hashear, clave), temporal=True, creado_por="sistema"
    )
    log.info("Cuenta de supervisor inicial creada", extra={"usuario": settings.supervisor_inicial})
