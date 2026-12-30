"""Administración desde la línea de comandos: ``python -m app.cli``.

Comandos::

    migrar                                      aplica las migraciones pendientes
    usuarios listar
    usuarios crear USUARIO "NOMBRE" ROL         muestra la contraseña temporal
    usuarios restablecer USUARIO                asigna una contraseña temporal nueva
"""

from __future__ import annotations

import argparse
import asyncio
import sys

from .acceso.modelos import Rol
from .acceso.repositorio import CuentaDuplicada, RepositorioCuentas
from .acceso.servicio import ErrorAcceso, ServicioAcceso
from .config import get_settings
from .db.conexion import Pool, abrir_pool
from .db.migrador import migrar


def _argumentos() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m app.cli", description="Administración de Expediente Inteligente")
    comandos = parser.add_subparsers(dest="comando", required=True)
    comandos.add_parser("migrar", help="aplica las migraciones pendientes")
    usuarios = comandos.add_parser("usuarios", help="administra las cuentas").add_subparsers(dest="accion", required=True)
    usuarios.add_parser("listar", help="muestra las cuentas")
    crear = usuarios.add_parser("crear", help="crea una cuenta con una contraseña temporal")
    crear.add_argument("usuario")
    crear.add_argument("nombre")
    crear.add_argument("rol", choices=[r.value for r in Rol])
    crear.add_argument("--equipo")
    restablecer = usuarios.add_parser("restablecer", help="asigna una contraseña temporal nueva")
    restablecer.add_argument("usuario")
    return parser


async def _usuarios(args: argparse.Namespace, pool: Pool) -> None:
    acceso = ServicioAcceso.desde_settings(RepositorioCuentas(pool), get_settings())
    if args.accion == "listar":
        for cuenta in await acceso.listar():
            print(f"{cuenta.usuario:<24} {cuenta.rol:<12} {'activa' if cuenta.activo else 'inactiva':<10} {cuenta.nombre}")
        return
    if args.accion == "crear":
        cuenta, clave = await acceso.crear(args.usuario, args.nombre, Rol(args.rol), args.equipo, creado_por="cli")
    else:
        cuenta, clave = await acceso.restablecer_clave(args.usuario)
    print(f"Contraseña temporal de {cuenta.usuario}: {clave}")


async def principal(args: argparse.Namespace) -> None:
    async with await abrir_pool(get_settings(), maximo=2) as pool:
        if args.comando == "migrar":
            aplicadas = await migrar(pool)
            print("\n".join(aplicadas) or "No hay migraciones pendientes")
        else:
            await _usuarios(args, pool)


if __name__ == "__main__":
    try:
        asyncio.run(principal(_argumentos().parse_args()))
    except (CuentaDuplicada, ErrorAcceso) as error:
        sys.exit(str(error))
