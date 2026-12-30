"""Administración desde la línea de comandos."""

from __future__ import annotations

import re

import pytest
from app import cli
from app.acceso.repositorio import CuentaDuplicada
from app.config import Settings


@pytest.fixture(autouse=True)
def _configuracion(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "get_settings", lambda: settings)


async def _ejecutar(*argumentos: str) -> None:
    await cli.principal(cli._argumentos().parse_args(argumentos))


async def test_migrar_y_administrar_cuentas(capsys: pytest.CaptureFixture[str]):
    await _ejecutar("migrar")
    assert "V1__esquema_inicial.sql" in capsys.readouterr().out
    await _ejecutar("migrar")
    assert "No hay migraciones pendientes" in capsys.readouterr().out

    await _ejecutar("usuarios", "crear", "ana", "Ana Analista", "analista")
    assert re.search(r"temporal de ana: \w{4}-\w{4}-\w{4}-\w{4}", capsys.readouterr().out)
    with pytest.raises(CuentaDuplicada):
        await _ejecutar("usuarios", "crear", "ana", "Ana Analista", "analista")
    await _ejecutar("usuarios", "restablecer", "ana")
    await _ejecutar("usuarios", "listar")
    assert re.search(r"ana\s+analista\s+activa\s+Ana Analista", capsys.readouterr().out)
