"""Acceso a datos del pipeline (esquema ``exp``)."""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Sequence
from typing import Any

from psycopg import sql
from psycopg.types.json import Jsonb

from ..acceso.modelos import Usuario
from ..db.conexion import Pool
from .dominio import PROCESOS, REVISION, TIPOS, Estado, EstadoEvento, numero_expediente
from .valores import hoy_lima

type Fila = dict[str, Any]


def _valor(valor: Any) -> Any:
    return Jsonb(valor) if isinstance(valor, dict | list) else valor


class RepositorioExpedientes:
    def __init__(self, pool: Pool) -> None:
        self._pool = pool

    # ------------------------------------------------------------------ utilidades
    async def _fila(self, consulta: str, parametros: Iterable[Any] = ()) -> Fila | None:
        async with self._pool.connection() as conn:
            return await (await conn.execute(consulta, tuple(parametros))).fetchone()

    async def _filas(self, consulta: str, parametros: Iterable[Any] = ()) -> list[Fila]:
        async with self._pool.connection() as conn:
            return await (await conn.execute(consulta, tuple(parametros))).fetchall()

    async def _ejecutar(self, consulta: str, parametros: Iterable[Any] = ()) -> None:
        async with self._pool.connection() as conn:
            await conn.execute(consulta, tuple(parametros))

    async def _actualizar(self, tabla: str, id_: str, campos: dict[str, Any]) -> None:
        asignaciones = sql.SQL(", ").join(sql.SQL("{} = %s").format(sql.Identifier(c)) for c in campos)
        consulta = sql.SQL("UPDATE exp.{tabla} SET {asignaciones} WHERE id = %s").format(tabla=sql.Identifier(tabla), asignaciones=asignaciones)
        async with self._pool.connection() as conn:
            await conn.execute(consulta, (*(_valor(v) for v in campos.values()), id_))

    # ------------------------------------------------------------------ catálogos
    async def sincronizar_catalogos(self) -> None:
        """Copia a la base los procesos y campos definidos en ``dominio``, que es su única fuente."""
        async with self._pool.connection() as conn, conn.transaction():
            for orden, p in enumerate(PROCESOS.values(), start=1):
                await conn.execute(
                    """INSERT INTO exp.catalogo_procesos (clave, nombre, equipo, sla_horas, minutos_referencia, descripcion, orden)
                       VALUES (%s, %s, %s, %s, %s, %s, %s)
                       ON CONFLICT (clave) DO UPDATE SET nombre = EXCLUDED.nombre, equipo = EXCLUDED.equipo, sla_horas = EXCLUDED.sla_horas,
                           minutos_referencia = EXCLUDED.minutos_referencia, descripcion = EXCLUDED.descripcion, orden = EXCLUDED.orden""",
                    (p.clave, p.nombre, p.equipo, p.sla_horas, p.minutos_referencia, p.descripcion, orden),
                )
            await conn.execute("DELETE FROM exp.catalogo_campos")
            async with conn.cursor() as cur:
                await cur.executemany(
                    "INSERT INTO exp.catalogo_campos (tipo, clave, nombre_tipo, etiqueta, tipo_dato, sensible, orden) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                    [(t.clave, c.clave, t.nombre, c.etiqueta, c.tipo, c.sensible, i) for t in TIPOS.values() for i, c in enumerate(t.campos)],
                )

    # ------------------------------------------------------------------ expedientes
    async def crear_expediente(
        self, *, proceso: str, canal: str, region: str, solicitud: dict[str, Any], cliente: str | None, dni: str | None, creado_por: str
    ) -> str:
        """Crea el expediente en cola, asignado a quien lo ingresa, y devuelve su número."""
        async with self._pool.connection() as conn, conn.transaction():
            fila = await (await conn.execute("SELECT nextval('exp.secuencia_expediente') AS secuencia")).fetchone()
            assert fila is not None
            numero = numero_expediente(fila["secuencia"], hoy_lima().year)
            await conn.execute(
                """INSERT INTO exp.expedientes (id, proceso, canal, region, cliente, dni, solicitud, creado_por, asignado_a, etapa_actual, sla_vence)
                   SELECT %s, clave, %s, %s, %s, %s, %s, %s, %s, 'recepcion', now() + make_interval(hours => sla_horas)
                   FROM exp.catalogo_procesos WHERE clave = %s""",
                (numero, canal, region, cliente, dni, Jsonb(solicitud), creado_por, creado_por, proceso),
            )
        return numero

    async def expediente(self, expediente_id: str) -> Fila | None:
        return await self._fila("SELECT * FROM exp.expedientes WHERE id = %s", [expediente_id])

    async def actualizar_expediente(self, expediente_id: str, **campos: Any) -> None:
        await self._actualizar("expedientes", expediente_id, campos)

    async def tomar_para_proceso(self, expediente_id: str) -> Fila | None:
        """Marca el expediente como en proceso y suma un intento; ``None`` si no existe o ya está cerrado."""
        return await self._fila(
            """UPDATE exp.expedientes SET estado = 'procesando', intentos = intentos + 1, error = NULL, actualizado_en = now()
               WHERE id = %s AND estado <> 'cerrado' RETURNING *""",
            [expediente_id],
        )

    async def completar(self, expediente_id: str) -> None:
        """Marca el fin del pipeline."""
        await self._ejecutar("UPDATE exp.expedientes SET procesado_en = now(), error = NULL WHERE id = %s", [expediente_id])

    async def cerrar(self, expediente_id: str, *, accion: str, nota: str | None, usuario: str, minutos: float) -> bool:
        """Registra la decisión final; ``False`` si el expediente ya no admite una decisión."""
        fila = await self._fila(
            """UPDATE exp.expedientes SET estado = 'cerrado', decision_final = %s, nota_final = %s, decidido_por = %s, decidido_en = now(),
                   cerrado_en = now(), minutos_revision = minutos_revision + %s, actualizado_en = now()
               WHERE id = %s AND estado NOT IN ('recibido', 'procesando', 'cerrado') RETURNING id""",
            [accion, nota, usuario, minutos, expediente_id],
        )
        return fila is not None

    async def reabrir(self, expediente_id: str) -> bool:
        """Devuelve un expediente cerrado al estado que recomendó el sistema; ``False`` si no estaba cerrado."""
        fila = await self._fila(
            """UPDATE exp.expedientes SET estado = COALESCE(decision ->> 'estado', 'en_revision'), cerrado_en = NULL, decision_final = NULL,
                   nota_final = NULL, decidido_por = NULL, decidido_en = NULL, actualizado_en = now()
               WHERE id = %s AND estado = 'cerrado' RETURNING id""",
            [expediente_id],
        )
        return fila is not None

    async def listar(self, *, estados: Sequence[Estado] | None = None, proceso: str | None = None, texto: str | None = None, limite: int = 100) -> list[Fila]:
        """Bandeja, del más reciente al más antiguo."""
        condiciones, parametros = ["TRUE"], list[Any]()
        if estados:
            condiciones.append("e.estado = ANY(%s)")
            parametros.append([e.value for e in estados])
        if proceso:
            condiciones.append("e.proceso = %s")
            parametros.append(proceso)
        if texto:
            condiciones.append("(e.id ILIKE %s OR e.cliente ILIKE %s)")
            parametros += [f"%{texto}%"] * 2
        return await self._filas(
            f"""SELECT e.id, e.proceso, e.canal, e.estado, e.etapa_actual, e.cliente, e.resultado, e.asignado_a, e.creado_en, e.procesado_en,
                       e.cerrado_en, e.sla_vence, e.decision ->> 'titulo' AS recomendacion, e.decision ->> 'nivel' AS nivel,
                       e.error ->> 'tipo' AS tipo_error, NULLIF(e.solicitud ->> 'monto', '')::float8 AS monto,
                       (SELECT count(*) FROM exp.documentos d WHERE d.expediente_id = e.id) AS documentos,
                       (SELECT count(*) FROM exp.reglas r WHERE r.expediente_id = e.id AND r.estado = 'falla') AS fallas,
                       (SELECT count(*) FROM exp.reglas r WHERE r.expediente_id = e.id AND r.estado = 'alerta') AS alertas
                FROM exp.expedientes e WHERE {" AND ".join(condiciones)} ORDER BY e.creado_en DESC LIMIT %s""",
            [*parametros, limite],
        )

    async def detalle(self, expediente_id: str) -> Fila | None:
        """Expediente con sus documentos, campos, reglas, etapas, acciones y llamadas a modelos."""
        expediente = await self.expediente(expediente_id)
        if expediente is None:
            return None
        campos = await self.campos(expediente_id)
        return {
            **expediente,
            "documentos": [{**d, "campos": campos.get(d["id"], {})} for d in await self.documentos(expediente_id)],
            "reglas": await self._filas(
                "SELECT documento_id, grupo, regla, nombre, estado, detalle, norma FROM exp.reglas WHERE expediente_id = %s ORDER BY id", [expediente_id]
            ),
            "etapas": await self._filas(
                """SELECT etapa, intento, estado, inicio, fin, duracion_ms, proveedor, respaldo, tipo_error FROM exp.etapas
                   WHERE expediente_id = %s ORDER BY id""",
                [expediente_id],
            ),
            "acciones": await self._filas(
                "SELECT usuario_nombre, rol, accion, detalle, ts FROM exp.acciones WHERE expediente_id = %s ORDER BY id", [expediente_id]
            ),
            "llamadas": await self._filas(
                """SELECT operacion, proveedor, modelo, intento, resultado, tipo_error, estado_http, duracion_ms, espera_ms, documento_id, ts
                   FROM obs.llamadas_modelo WHERE expediente_id = %s ORDER BY id""",
                [expediente_id],
            ),
        }

    # ------------------------------------------------------------------ documentos y campos
    async def agregar_documento(self, expediente_id: str, orden: int, nombre: str, **campos: Any) -> str:
        documento_id = f"DOC-{uuid.uuid4().hex[:10].upper()}"
        columnas = {"id": documento_id, "expediente_id": expediente_id, "orden": orden, "nombre_archivo": nombre, **campos}
        consulta = sql.SQL("INSERT INTO exp.documentos ({columnas}) VALUES ({valores})").format(
            columnas=sql.SQL(", ").join(map(sql.Identifier, columnas)), valores=sql.SQL(", ").join([sql.Placeholder()] * len(columnas))
        )
        async with self._pool.connection() as conn:
            await conn.execute(consulta, tuple(_valor(v) for v in columnas.values()))
        return documento_id

    async def documento(self, documento_id: str) -> Fila | None:
        return await self._fila("SELECT * FROM exp.documentos WHERE id = %s", [documento_id])

    async def documentos(self, expediente_id: str) -> list[Fila]:
        return await self._filas("SELECT * FROM exp.documentos WHERE expediente_id = %s ORDER BY orden", [expediente_id])

    async def actualizar_documento(self, documento_id: str, **campos: Any) -> None:
        await self._actualizar("documentos", documento_id, campos)

    async def campos(self, expediente_id: str) -> dict[str, dict[str, Fila]]:
        """Campos por documento: ``{documento_id: {clave: {valor, evidencia, pagina, confianza, corregido, ...}}}``."""
        salida: dict[str, dict[str, Fila]] = {}
        for f in await self._filas("SELECT * FROM exp.campos WHERE expediente_id = %s", [expediente_id]):
            corregido = f["corregido_en"] is not None
            salida.setdefault(f["documento_id"], {})[f["clave"]] = {
                "valor": f["valor_corregido"] if corregido else f["valor"],
                "valor_original": f["valor"],
                "evidencia": f["evidencia"],
                "pagina": f["pagina"],
                "confianza": float(f["confianza"]) if f["confianza"] is not None else None,
                "corregido": corregido,
                "corregido_por": f["corregido_por"],
                "motivo_correccion": f["motivo_correccion"],
            }
        return salida

    async def guardar_campos(self, documento_id: str, expediente_id: str, campos: dict[str, Fila]) -> None:
        """Reemplaza los campos extraídos del documento."""
        async with self._pool.connection() as conn, conn.transaction(), conn.cursor() as cur:
            await cur.execute("DELETE FROM exp.campos WHERE documento_id = %s", (documento_id,))
            await cur.executemany(
                "INSERT INTO exp.campos (documento_id, expediente_id, clave, valor, evidencia, pagina, confianza) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                [(documento_id, expediente_id, clave, Jsonb(c["valor"]), c["evidencia"], c["pagina"], c["confianza"]) for clave, c in campos.items()],
            )

    async def eliminar_campos(self, documento_id: str) -> None:
        await self._ejecutar("DELETE FROM exp.campos WHERE documento_id = %s", [documento_id])

    async def corregir_campo(self, documento_id: str, clave: str, valor: Any, usuario: str, motivo: str | None) -> bool:
        """Guarda la corrección junto al valor extraído; ``False`` si el campo no existe."""
        fila = await self._fila(
            """UPDATE exp.campos SET valor_corregido = %s, corregido_por = %s, corregido_en = now(), motivo_correccion = %s
               WHERE documento_id = %s AND clave = %s RETURNING clave""",
            [Jsonb(valor), usuario, motivo, documento_id, clave],
        )
        return fila is not None

    async def reemplazar_reglas(self, expediente_id: str, reglas: list[Fila]) -> None:
        async with self._pool.connection() as conn, conn.transaction(), conn.cursor() as cur:
            await cur.execute("DELETE FROM exp.reglas WHERE expediente_id = %s", (expediente_id,))
            await cur.executemany(
                """INSERT INTO exp.reglas (expediente_id, documento_id, grupo, regla, nombre, estado, detalle, norma)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
                [(expediente_id, r["documento_id"], r["grupo"], r["id"], r["nombre"], r["estado"], r["detalle"], r["norma"]) for r in reglas],
            )

    # ------------------------------------------------------------------ trazabilidad
    async def iniciar_etapa(self, expediente_id: str, etapa: str, intento: int) -> int:
        fila = await self._fila(
            """WITH actual AS (UPDATE exp.expedientes SET etapa_actual = %s, actualizado_en = now() WHERE id = %s)
               INSERT INTO exp.etapas (expediente_id, etapa, intento, estado) VALUES (%s, %s, %s, 'en_curso') RETURNING id""",
            [etapa, expediente_id, expediente_id, etapa, intento],
        )
        assert fila is not None
        return int(fila["id"])

    async def cerrar_etapa(self, etapa_id: int, estado: str, *, proveedor: str | None = None, respaldo: bool = False, tipo_error: str | None = None) -> None:
        await self._ejecutar(
            """UPDATE exp.etapas SET estado = %s, fin = clock_timestamp(), proveedor = %s, respaldo = %s, tipo_error = %s,
                   duracion_ms = (EXTRACT(EPOCH FROM clock_timestamp() - inicio) * 1000)::int
               WHERE id = %s""",
            [estado, proveedor, respaldo, tipo_error, etapa_id],
        )

    async def evento(
        self,
        expediente_id: str,
        etapa: str,
        estado: EstadoEvento,
        mensaje: str,
        *,
        actor: str,
        detalle: dict[str, Any] | None = None,
        documento_id: str | None = None,
        duracion_ms: int | None = None,
        intento: int = 1,
    ) -> None:
        """Agrega un evento a la línea de tiempo del expediente."""
        await self._ejecutar(
            """INSERT INTO exp.eventos (expediente_id, documento_id, etapa, estado, mensaje, detalle, duracion_ms, intento, actor)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            [expediente_id, documento_id, etapa, estado, mensaje, _valor(detalle), duracion_ms, intento, actor],
        )

    async def eventos_desde(self, expediente_id: str, ultimo_id: int, limite: int = 200) -> list[Fila]:
        return await self._filas(
            """SELECT id, documento_id, etapa, estado, mensaje, detalle, duracion_ms, intento, actor, ts FROM exp.eventos
               WHERE expediente_id = %s AND id > %s ORDER BY id LIMIT %s""",
            [expediente_id, ultimo_id, limite],
        )

    async def auditar(self, expediente_id: str, usuario: Usuario, accion: str, detalle: dict[str, Any] | None = None) -> None:
        """Registra una acción humana sobre el expediente."""
        await self._ejecutar(
            "INSERT INTO exp.acciones (expediente_id, usuario, usuario_nombre, rol, accion, detalle) VALUES (%s, %s, %s, %s, %s, %s)",
            [expediente_id, usuario.id, usuario.nombre, usuario.rol.value, accion, _valor(detalle)],
        )

    async def evento_de_usuario(self, expediente_id: str, usuario: Usuario, estado: EstadoEvento, mensaje: str, **campos: Any) -> None:
        await self.evento(expediente_id, REVISION, estado, mensaje, actor=usuario.actor, **campos)

    # ------------------------------------------------------------------ indicadores
    async def resumen(self) -> Fila:
        """Indicadores de la cabecera de la bandeja."""
        por_estado = await self._filas("SELECT estado, count(*) AS cantidad FROM exp.expedientes GROUP BY estado")
        operacion = await self._fila(
            """SELECT count(*) FILTER (WHERE procesado_en IS NOT NULL) AS procesados,
                      count(*) FILTER (WHERE resultado = 'Directo') AS directos,
                      percentile_cont(0.5) WITHIN GROUP (ORDER BY EXTRACT(EPOCH FROM procesado_en - creado_en)) AS segundos_pipeline
               FROM exp.expedientes"""
        )
        return {"por_estado": {f["estado"]: f["cantidad"] for f in por_estado}, "operacion": operacion}

    async def indicadores(self, dias: int) -> Fila:
        """Indicadores de los últimos días para el tablero de la web app."""
        desde = """"Fecha" > (now() AT TIME ZONE 'America/Lima')::date - %s::int"""
        return {
            "procesos": await self._filas(
                f"""SELECT p."Proceso" AS proceso, count(e.*) AS expedientes, count(e.*) FILTER (WHERE "Cerrado") AS cerrados,
                           count(e.*) FILTER (WHERE "Resultado" NOT IN ('En proceso', 'Error')) AS procesados,
                           avg(("Resultado" = 'Directo')::int) FILTER (WHERE "Resultado" NOT IN ('En proceso', 'Error')) AS directo,
                           avg("Dentro de SLA"::int) AS sla, avg("Re-trabajo"::int) AS retrabajo,
                           avg("Minutos de revisión") FILTER (WHERE "Cerrado") AS minutos_revision, p."Minutos de referencia" AS minutos_referencia
                    FROM bi.procesos p LEFT JOIN bi.expedientes e ON e."Proceso" = p."Proceso" AND {desde}
                    GROUP BY p."Proceso", p."Minutos de referencia" ORDER BY min(p."Orden del proceso")""",
                [dias],
            ),
            "etapas": await self._filas(
                f"""SELECT "Etapa" AS etapa, count(*) AS ejecuciones, avg("Duración (s)") AS segundos, avg(("Estado" = 'Con error')::int) AS error,
                           avg("Respaldo"::int) AS respaldo
                    FROM bi.etapas WHERE {desde} GROUP BY "Etapa" ORDER BY min("Orden de la etapa")""",
                [dias],
            ),
            "motivos": await self._filas(
                f"""SELECT "Motivo de excepción" AS motivo, count(*) AS expedientes FROM bi.expedientes
                    WHERE {desde} AND "Motivo de excepción" IS NOT NULL GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT 8""",
                [dias],
            ),
            "asistente": await self._fila(
                f"""SELECT count(*) AS preguntas, percentile_cont(0.5) WITHIN GROUP (ORDER BY "Latencia (ms)") AS latencia_ms,
                           avg("Respaldo"::int) AS respaldo, avg("Fundamentación") AS fundamentacion, avg("Bloqueado"::int) AS bloqueadas,
                           sum("Costo (USD)") AS costo_usd
                    FROM bi.turnos WHERE {desde}""",
                [dias],
            ),
        }

    async def llamadas_recientes(self) -> Fila:
        """Uso y errores de los proveedores de modelos en las últimas 24 horas."""
        return {
            "proveedores": await self._filas(
                """SELECT proveedor, count(*) AS intentos, count(*) FILTER (WHERE resultado = 'ok') AS correctas,
                          count(*) FILTER (WHERE resultado = 'error') AS con_error, count(*) FILTER (WHERE resultado = 'omitido') AS omitidas,
                          avg(duracion_ms) FILTER (WHERE resultado = 'ok') AS latencia_ms
                   FROM obs.llamadas_modelo WHERE ts > now() - interval '24 hours' GROUP BY proveedor ORDER BY proveedor"""
            ),
            "errores": await self._filas(
                """SELECT proveedor, tipo_error, count(*) AS cantidad, max(ts) AS ultimo FROM obs.llamadas_modelo
                   WHERE resultado <> 'ok' AND ts > now() - interval '24 hours' GROUP BY 1, 2 ORDER BY cantidad DESC LIMIT 12"""
            ),
            "ultimas": await self._filas(
                """SELECT ts, origen, operacion, proveedor, modelo, intento, resultado, tipo_error, estado_http, duracion_ms, espera_ms, expediente_id
                   FROM obs.llamadas_modelo ORDER BY id DESC LIMIT 25"""
            ),
        }

    async def existe(self, expediente_id: str) -> bool:
        return await self._fila("SELECT 1 FROM exp.expedientes WHERE id = %s", [expediente_id]) is not None

    async def eliminar_expediente(self, expediente_id: str) -> None:
        await self._ejecutar("DELETE FROM exp.expedientes WHERE id = %s", [expediente_id])
