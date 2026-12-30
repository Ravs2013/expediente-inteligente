"""Migraciones, permisos por rol y vistas de lectura."""

from __future__ import annotations

import re
import uuid
from collections.abc import AsyncIterator
from pathlib import Path

import psycopg
import pytest
from app.config import Settings
from app.db.conexion import Pool
from app.db.migrador import CARPETA_SQL, ErrorMigracion, migrar
from app.db.roles import aplicar_roles
from app.expedientes.valores import hoy_lima

MODELO_POWER_BI = Path(__file__).resolve().parents[4] / "analytics/powerbi/ExpedienteInteligente.SemanticModel/definition/tables"


async def test_las_migraciones_se_aplican_una_sola_vez(pool: Pool):
    assert await migrar(pool) == []


async def test_una_vista_modificada_se_vuelve_a_aplicar_y_una_version_aplicada_no_se_edita(pool: Pool, tmp_path):
    for archivo in CARPETA_SQL.glob("*.sql"):
        (tmp_path / archivo.name).write_text(archivo.read_text(encoding="utf-8"), encoding="utf-8")
    vistas = tmp_path / "R__vistas_de_lectura.sql"
    vistas.write_text(vistas.read_text(encoding="utf-8") + "\nCREATE VIEW bi.prueba AS SELECT 1 AS uno;\n", encoding="utf-8")
    assert await migrar(pool, tmp_path) == [vistas.name]

    inicial = tmp_path / "V1__esquema_inicial.sql"
    inicial.write_text("SELECT 1;", encoding="utf-8")
    with pytest.raises(ErrorMigracion, match="crea una migración nueva"):
        await migrar(pool, tmp_path)


async def test_una_migracion_con_error_no_deja_cambios_a_medias(pool: Pool, tmp_path):
    for archivo in CARPETA_SQL.glob("*.sql"):
        (tmp_path / archivo.name).write_text(archivo.read_text(encoding="utf-8"), encoding="utf-8")
    (tmp_path / "V2__con_error.sql").write_text("CREATE TABLE exp.nueva (id INT); SELECT * FROM no_existe;", encoding="utf-8")
    with pytest.raises(psycopg.errors.UndefinedTable):
        await migrar(pool, tmp_path)
    async with pool.connection() as conn:
        fila = await (await conn.execute("SELECT to_regclass('exp.nueva') AS tabla")).fetchone()
    assert fila == {"tabla": None}


# ------------------------------------------------------------------ permisos
@pytest.fixture
async def roles(pool: Pool) -> AsyncIterator[dict[str, str]]:
    """Un rol de PostgreSQL por identidad; se eliminan al terminar."""
    sufijo = uuid.uuid4().hex[:8]
    nombres = {clave: f"{clave}_{sufijo}" for clave in ("procesador", "gateway", "lector")}
    async with pool.connection() as conn:
        for nombre in nombres.values():
            await conn.execute(f'CREATE ROLE "{nombre}"')
    yield nombres
    async with pool.connection() as conn:
        for nombre in nombres.values():
            await conn.execute(f'DROP OWNED BY "{nombre}"')
            await conn.execute(f'DROP ROLE "{nombre}"')


async def _puede(pool: Pool, rol: str, consulta: str) -> bool:
    async with pool.connection() as conn:
        try:
            async with conn.transaction(force_rollback=True):
                await conn.execute(f'SET LOCAL ROLE "{rol}"')
                await conn.execute(consulta)
        except psycopg.errors.InsufficientPrivilege:
            return False
    return True


async def test_cada_identidad_accede_solo_a_lo_que_necesita(settings: Settings, pool: Pool, roles: dict[str, str]):
    lector = roles["lector"]
    configuracion = settings.model_copy(
        update={"pg_rol_procesador": roles["procesador"], "pg_rol_gateway": f"{roles['gateway']}|", "pg_lectores_bi": f"{lector}|, no_existe"}
    )
    await aplicar_roles(configuracion, pool)

    esperado = {
        "SELECT * FROM exp.expedientes": {"procesador"},
        "UPDATE exp.documentos SET orden = 1": {"procesador"},
        "SELECT * FROM mcp.expedientes": {"gateway"},
        "SELECT * FROM bi.expedientes": {"lector"},
        "SELECT * FROM acceso.usuarios": set(),
        "SELECT * FROM asistente.turnos": set(),
        "DELETE FROM obs.llamadas_modelo": set(),
    }
    for consulta, permitidos in esperado.items():
        assert {clave for clave, rol in roles.items() if await _puede(pool, rol, consulta)} == permitidos, consulta


# ------------------------------------------------------------------ vistas
async def test_las_vistas_del_gateway_no_exponen_datos_personales(pool: Pool):
    async with pool.connection() as conn:
        filas = await (await conn.execute("SELECT DISTINCT column_name FROM information_schema.columns WHERE table_schema = 'mcp'")).fetchall()
    columnas = {f["column_name"] for f in filas}
    assert not columnas & {"dni", "cliente", "nombre_archivo", "nota_final", "mensaje_texto"}


async def test_el_calendario_empieza_un_lunes_y_no_tiene_huecos(pool: Pool):
    """Las relaciones de Power BI usan el lunes de cada semana: si faltara en el calendario, esos registros no aparecerían."""
    async with pool.connection() as conn:
        fila = await (await conn.execute('SELECT min("Fecha") AS inicio, max("Fecha") AS fin, count(*) AS dias FROM bi.calendario')).fetchone()
    assert fila is not None
    assert fila["inicio"].isoweekday() == 1
    assert fila["fin"] == hoy_lima()
    assert fila["dias"] == (fila["fin"] - fila["inicio"]).days + 1 > 30


async def test_el_modelo_de_power_bi_usa_columnas_de_las_vistas(pool: Pool):
    """Cada tabla del modelo importa una vista del esquema ``bi``: un cambio en la vista no debe romper el reporte."""
    async with pool.connection() as conn:
        filas = await (await conn.execute("SELECT table_name, column_name FROM information_schema.columns WHERE table_schema = 'bi'")).fetchall()
    columnas = {(f["table_name"], f["column_name"]) for f in filas}
    tablas = list(MODELO_POWER_BI.glob("*.tmdl"))
    assert len(tablas) == len({vista for vista, _ in columnas})
    for archivo in tablas:
        texto = archivo.read_text(encoding="utf-8")
        vista = re.search(r'Item = "(\w+)"', texto)[1]
        for columna in re.findall(r"^\t\tsourceColumn: (.+)$", texto, re.M):
            assert (vista, columna) in columnas, archivo.stem
