"""Contraseñas, sesiones, bloqueo por intentos y administración de cuentas."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
import pytest
from app.acceso import claves
from app.acceso.modelos import Rol
from app.acceso.repositorio import Cuenta
from app.acceso.servicio import AccesoBloqueado, CredencialesInvalidas, ErrorAcceso, ServicioAcceso, asegurar_supervisor_inicial
from app.acceso.sesiones import AUDIENCIA, EMISOR, EmisorSesiones, SesionInvalida
from app.config import ConfiguracionInvalida

from tests.dobles import SUPERVISOR, crear_settings

CLAVE = "una frase larga y segura"
FIRMA = "x" * 40


class CuentasEnMemoria:
    """Repositorio de cuentas con las mismas reglas que las sentencias SQL."""

    def __init__(self) -> None:
        self.cuentas: dict[str, Cuenta] = {}

    async def existe_alguna(self) -> bool:
        return bool(self.cuentas)

    async def obtener(self, usuario: str) -> Cuenta | None:
        return self.cuentas.get(usuario)

    async def listar(self) -> list[Cuenta]:
        return list(self.cuentas.values())

    async def crear(self, usuario: str, nombre: str, rol: Rol, equipo: str | None, clave_hash: str, *, temporal: bool, creado_por: str) -> Cuenta:
        self.cuentas[usuario] = Cuenta(usuario, nombre, rol, equipo, clave_hash, temporal, True, 1, 0, None, datetime.now(UTC), None)
        return self.cuentas[usuario]

    async def cambiar_clave(self, usuario: str, clave_hash: str, *, temporal: bool) -> Cuenta | None:
        cuenta = self.cuentas[usuario]
        return self._guardar(replace(cuenta, clave_hash=clave_hash, clave_temporal=temporal, version_sesion=cuenta.version_sesion + 1))

    async def actualizar(self, usuario: str, *, activo: bool, **datos: Any) -> Cuenta | None:
        cuenta = self.cuentas[usuario]
        return self._guardar(replace(cuenta, activo=activo, version_sesion=cuenta.version_sesion + (not activo), **datos))

    async def registrar_fallo(self, usuario: str, *, umbral: int, minutos: int) -> None:
        cuenta = self.cuentas[usuario]
        bloqueo = datetime.now(UTC) + timedelta(minutes=minutos) if cuenta.intentos_fallidos + 1 >= umbral else None
        self._guardar(replace(cuenta, intentos_fallidos=cuenta.intentos_fallidos + 1, bloqueado_hasta=bloqueo))

    async def registrar_acceso(self, usuario: str) -> None:
        self._guardar(replace(self.cuentas[usuario], intentos_fallidos=0))

    def _guardar(self, cuenta: Cuenta) -> Cuenta:
        self.cuentas[cuenta.usuario] = cuenta
        return cuenta


@pytest.fixture
async def acceso() -> ServicioAcceso:
    repo = CuentasEnMemoria()
    await repo.crear("ana", "Ana Analista", Rol.ANALISTA, None, claves.hashear(CLAVE), temporal=False, creado_por="prueba")
    return ServicioAcceso(repo, EmisorSesiones(FIRMA, horas=1))


def test_las_claves_se_guardan_con_argon2id():
    almacenada = claves.hashear(CLAVE)
    assert almacenada.startswith("$argon2id$")
    assert claves.verificar(CLAVE, almacenada)
    assert not claves.verificar("otra", almacenada)
    assert not claves.verificar(CLAVE, None)


async def test_iniciar_sesion_devuelve_un_token_valido(acceso):
    sesion = await acceso.iniciar_sesion(" ANA ", CLAVE, "10.0.0.1")
    assert (await acceso.cuenta_de_token(sesion.token)).usuario == "ana"


@pytest.mark.parametrize(("usuario", "clave"), [("ana", "incorrecta"), ("nadie", CLAVE)])
async def test_credenciales_invalidas(acceso, usuario, clave):
    with pytest.raises(CredencialesInvalidas):
        await acceso.iniciar_sesion(usuario, clave, "10.0.0.1")


async def test_cinco_fallos_bloquean_la_cuenta(acceso):
    for _ in range(5):
        with pytest.raises(CredencialesInvalidas):
            await acceso.iniciar_sesion("ana", "incorrecta", "10.0.0.1")
    with pytest.raises(AccesoBloqueado):
        await acceso.iniciar_sesion("ana", CLAVE, "10.0.0.2")


async def test_muchos_fallos_desde_una_ip_la_bloquean(acceso):
    for n in range(20):
        with pytest.raises(CredencialesInvalidas):
            await acceso.iniciar_sesion(f"usuario{n}", "incorrecta", "10.0.0.9")
    with pytest.raises(AccesoBloqueado):
        await acceso.iniciar_sesion("ana", CLAVE, "10.0.0.9")


async def test_cambiar_la_clave_invalida_las_sesiones_anteriores(acceso):
    anterior = await acceso.iniciar_sesion("ana", CLAVE, "10.0.0.1")
    nueva = await acceso.cambiar_clave("ana", CLAVE, "otra frase larga y segura")
    with pytest.raises(SesionInvalida):
        await acceso.cuenta_de_token(anterior.token)
    assert (await acceso.cuenta_de_token(nueva.token)).usuario == "ana"


@pytest.mark.parametrize(
    ("actual", "nueva", "mensaje"),
    [
        ("incorrecta", "otra frase larga", "actual"),
        (CLAVE, "corta", "12 caracteres"),
        (CLAVE, "clave-de-ana-2026", "nombre de usuario"),
        (CLAVE, CLAVE, "distinta"),
    ],
)
async def test_cambios_de_clave_rechazados(acceso, actual, nueva, mensaje):
    with pytest.raises(ErrorAcceso, match=mensaje):
        await acceso.cambiar_clave("ana", actual, nueva)


async def test_una_cuenta_nueva_recibe_una_clave_temporal(acceso):
    cuenta, temporal = await acceso.crear("Luis.Paz", "Luis Paz", Rol.AUDITOR, "Auditoría", creado_por="sofia")
    assert (cuenta.usuario, cuenta.clave_temporal) == ("luis.paz", True)
    assert (await acceso.iniciar_sesion("luis.paz", temporal, "10.0.0.1")).cuenta.clave_temporal
    with pytest.raises(ErrorAcceso, match="3 a 40"):
        await acceso.crear("a b", "Nombre", Rol.AUDITOR, None, creado_por="sofia")


async def test_desactivar_una_cuenta_cierra_sus_sesiones(acceso):
    sesion = await acceso.iniciar_sesion("ana", CLAVE, "10.0.0.1")
    await acceso.actualizar("ana", nombre="Ana Analista", rol=Rol.ANALISTA, equipo=None, activo=False, autor=SUPERVISOR)
    with pytest.raises(SesionInvalida):
        await acceso.cuenta_de_token(sesion.token)
    with pytest.raises(CredencialesInvalidas):
        await acceso.iniciar_sesion("ana", CLAVE, "10.0.0.1")


async def test_un_supervisor_no_puede_quitarse_el_acceso(acceso):
    with pytest.raises(ErrorAcceso, match="tu propia cuenta"):
        await acceso.actualizar(SUPERVISOR.id, nombre="Sofía", rol=Rol.ANALISTA, equipo=None, activo=True, autor=SUPERVISOR)


def test_un_token_ajeno_o_vencido_no_se_acepta():
    emisor = EmisorSesiones(FIRMA, horas=1)
    ahora = datetime.now(UTC)
    contenido = {"iss": EMISOR, "aud": AUDIENCIA, "sub": "ana", "ver": 1, "iat": ahora, "exp": ahora + timedelta(hours=1)}
    assert emisor.verificar(jwt.encode(contenido, FIRMA, algorithm="HS256")).usuario == "ana"
    for clave, cambios in (("y" * 40, {}), (FIRMA, {"exp": ahora - timedelta(minutes=1)}), (FIRMA, {"aud": "otra"})):
        with pytest.raises(SesionInvalida):
            emisor.verificar(jwt.encode({**contenido, **cambios}, clave, algorithm="HS256"))


async def test_el_supervisor_inicial_se_crea_una_sola_vez():
    repo = CuentasEnMemoria()
    settings = crear_settings(supervisor_inicial_clave=CLAVE)
    await asegurar_supervisor_inicial(repo, settings)
    await asegurar_supervisor_inicial(repo, crear_settings(supervisor_inicial="otro", supervisor_inicial_clave=CLAVE))
    assert list(repo.cuentas) == ["supervisor"]
    assert repo.cuentas["supervisor"].clave_temporal


def test_la_clave_de_firma_debe_ser_larga():
    with pytest.raises(ConfiguracionInvalida, match="JWT_SIGNING_KEY"):
        ServicioAcceso.desde_settings(CuentasEnMemoria(), crear_settings(jwt_signing_key="corta"))
