import os
import socket
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from threading import Event
from uuid import uuid4

import pytest
from planta_contrato import EventoSistema, OrdenSistema, TipoEvento, Topicos

from sistema.context_builder_models import Lectura
from sistema.contexto_diagnostico import CANTIDAD_CHUNKS, CORPUS_DIAGNOSTICO
from sistema.contexto_diagnostico_lecturas import LecturasDiagnostico
from sistema.ordenes.acreditacion import AcreditadorOperativo, HechosOperativos, ResultadoAcreditacion
from sistema.ordenes.configuracion_modelo import CONTROL_HISTORICO
from sistema.ordenes.diagnostico import AdaptadorDiagnostico, _cita_elegible
from sistema.ordenes.diagnostico_modelos import AnalisisMantenimiento, CausaProbable, JuicioSemantico, TrazaInferencia
from sistema.ordenes.estados import Autoridad
from sistema.ordenes.inbox import CapturaEscalado
from sistema.ordenes.laboratorio import transporte_fixture
from sistema.ordenes.modelos import ContinuidadVerificada, Hecho, Intervalo, MaterialNecesario, PrecioUSD, PropuestaOrden
from sistema.ordenes.outbox import OutboxOrdenes, RelayOrdenes
from sistema.ordenes.persistencia import RepositorioOrdenes, desde_jsonb
from sistema.ordenes.recursos import InventarioOrdenes, SaldoApertura
from sistema.ordenes.reglas_aprobacion import RiesgoEstructural
from sistema.ordenes.workflow import VERSION_WORKFLOW, WorkflowOrdenes, id_orden
from sistema.ordenes.workflow_modelos import (
    ContextoCaso, Diagnostico, EstadoWorkflow, Hallazgo, LimitesWorkflow, Preparacion, RevisionCandidato,
)
from sistema.postgres import ConfiguracionPostgres, ErrorConexionPostgres
from sistema.rag_corpus import SHA_SIMULADOR
from sistema.rag_retrieval import ConsultaManuales, FiltrosManuales, RecuperadorPostgres, ResultadoManuales


pytestmark = pytest.mark.skipif(os.getenv("PIA3_WORKFLOW_INTEGRATION") != "1", reason="Requiere PostgreSQL E2-04 aislado")


@pytest.mark.skipif(os.getenv("PIA3_OPERATIVO_INTEGRATION") != "1", reason="Requiere el corpus FTS en PostgreSQL aislado")
@pytest.mark.parametrize(("escenario", "nodo", "motivo"), [
    ("grave", "pendiente", "danio_estructural_grave"),
    ("incierta", "pendiente", "riesgo_estructural_no_verificado"),
    ("foto_pendiente", "pendiente", "riesgo_estructural_no_verificado"),
    ("sin_hechos", "espera_evidencia", "hechos_operativos_ausentes"),
    ("sin_admision", "espera_evidencia", "hechos_operativos_ausentes"),
    ("traza_invalida", "espera_evidencia", "hechos_operativos_ausentes"),
    ("aprobada", "aprobada", None),  # La única aprobación reserva las bombas compartidas del fixture.
])
def test_e208b_contexto_fts_y_decision_del_dominio(entorno_workflow, entrada, fuente, escenario, nodo, motivo):
    modelo = CONTROL_HISTORICO
    config = ConfiguracionPostgres.desde_entorno()
    repo = RepositorioOrdenes(config)
    control = Path(__file__).resolve().parents[2] / "scripts/datos/planta_contexto_diagnostico.json"
    foto_pendiente = escenario == "foto_pendiente"
    evento = EventoSistema(id=f"E208B-{uuid4().hex}", tipo=TipoEvento.escalado, equipo=entrada.plan.equipo,
                           ts=entrada.instante, origen="parte" if foto_pendiente else "sensor", resumen="Vibración de acople",
                           parte_id="PARTE-FOTO" if foto_pendiente else None, nota_ids=["NOTA-FOTO"] if foto_pendiente else [])
    propuesta = PropuestaOrden(equipo=evento.equipo, tareas=entrada.plan.tareas, materiales=entrada.plan.materiales)

    class MotorDoble:
        configuracion = modelo

        def inferir(self, correlacion, etapa, prompt, instrucciones, datos, contrato, plazo):
            diagnostico = contrato is AnalisisMantenimiento
            if diagnostico:
                causa = CausaProbable(equipo=evento.equipo, descripcion="Inspección de acople de ensayo",
                                      respaldo="respaldada", evidencias=(self.ref,), citas=(self.cita,))
                salida = contrato(ruta="candidato", observado=evento.equipo, causas=(causa,), motivo="Ensayo local",
                                  referencias=(self.ref,), propuesta=propuesta)
            else:
                assert contrato is JuicioSemantico
                salida = contrato(veredicto="favorable", motivo="Revisión controlada")
            return salida, TrazaInferencia(
                etapa=etapa, modelo=modelo.etiqueta, version=modelo.version_runtime, artefacto=modelo.digest,
                prompt=prompt, huella_prompt="a" * 64, tokens_estimados=100, huella_configuracion=modelo.huella,
                modelo_verificado=modelo.referencia_ollama, resultado="ok",
                estado_verificacion="sin_verificar" if escenario == "traza_invalida" and not diagnostico else "manifiesto_http",
            )

    class Adaptador(AdaptadorDiagnostico):
        def contextualizar(self, caso, evidencia, plazo):
            contexto = super().contextualizar(caso, evidencia, plazo)
            documentos = contexto.diagnostico.contexto.documentos
            citas = [d.resultado.cita for d in documentos if _cita_elegible(d, caso.observado)]
            assert citas, [(d.resultado.cita, d.resolucion) for d in documentos]
            self.modelo.cita, self.modelo.ref = citas[0], contexto.referencias[-1]
            return contexto

    class LecturasEnsayo(LecturasDiagnostico):
        def _documentos(self, corte, fecha_planta, equipos, pares, terminos, definiciones, ordenes, fallos, plazo, top_k):
            lector = RecuperadorPostgres(self.config, CORPUS_DIAGNOSTICO, plazo=plazo, revision=SHA_SIMULADOR,
                                         cantidad_chunks=CANTIDAD_CHUNKS, fecha_corte=fecha_planta)
            lote = lector.buscar(ConsultaManuales(consulta="MBP-4 §1.1", top_k=1, filtros=FiltrosManuales(
                equipo=evento.equipo, vigencia="vigente", aplicabilidad="confirmada", tipo_documento="manual_operadora",
            )))
            return (Lectura[ResultadoManuales](obtenida_en=datetime.now(timezone.utc), dato=lote),
                    lector.resolver_citas(lote, evento.equipo))

    def consultar(trabajo, plazo):
        consultas.append(trabajo.id)
        riesgo = entrada.riesgo
        if escenario == "grave":
            riesgo = riesgo.model_copy(update={"valor": RiesgoEstructural(equipo=evento.equipo, resultado="grave")})
        elif escenario == "incierta":
            riesgo = Hecho[RiesgoEstructural]()
        hechos = HechosOperativos(continuidad=entrada.continuidad, ejecutor=entrada.ejecutor, riesgo=riesgo)
        return ResultadoAcreditacion(trabajo_id=trabajo.id, revision_intento=trabajo.revision_intento,
                                     hechos=None if escenario == "sin_hechos" else hechos)

    consultas = []
    acreditador = AcreditadorOperativo(consultar, Autoridad(actor_id="lab", rol="sistema", acreditacion=fuente("identidad")),
                                      entrada.catalogo)

    def crear():
        lecturas = LecturasEnsayo(config, transporte_fixture(control))
        return WorkflowOrdenes(repo, Adaptador(lecturas, MotorDoble()), utc=lambda: entrada.instante,
                               acreditador=acreditador, modelo_acreditado=None if escenario == "sin_admision" else modelo)

    flujo = crear()
    cid = flujo.inbox.recibir(CapturaEscalado(evento=evento, revision=0))
    detalle = {"equipo": evento.equipo, "origen": evento.origen, "ts": evento.ts.isoformat(),
               "variable": "vibracion", "nota_ids": evento.nota_ids, "parte_id": evento.parte_id}
    if foto_pendiente:
        detalle["fotos"] = [{"ruta": "/media/fotos/acople.jpg", "nota_id": "NOTA-FOTO",
                            "asociacion": "nota", "estado": "pendiente"}]
    revision = CapturaEscalado(evento=evento, revision=1, evidencia={"detalle": detalle, "contexto": "registrado"})
    flujo.inbox.recibir(revision)
    flujo.procesar()
    cp = flujo.checkpoints.obtener(cid)
    estado = desde_jsonb(EstadoWorkflow, cp.estado)
    assert cp.nodo == nodo and estado.revision_agente.veredicto == "favorable"
    if foto_pendiente:
        assert estado.contexto.diagnostico.contexto.entrada_actual.caso.evidencias[0].fotos[0].estado == "pendiente"
    if motivo:
        assert motivo in (*estado.motivos_dominio, estado.motivo)
    assert len(consultas) == (0 if escenario in ("sin_admision", "traza_invalida") else 1)
    if nodo == "espera_evidencia":
        assert repo.obtener(id_orden(cid)) is None and cp.comandos_confirmados == ()
    else:
        capturados = []
        rele = RelayOrdenes(OutboxOrdenes(repo), lambda p: capturados.append(p) or "ack")
        for _ in range(3):
            if not rele.publicar_siguiente(entrada.instante):
                break
        propios = [p for p in capturados if p.reclamo.orden_id == estado.orden_id]
        assert propios and all(p.topico == Topicos.ORDENES for p in propios)
        assert all(OrdenSistema.model_validate_json(p.payload.model_dump_json(), strict=True) == p.payload for p in propios)
        assert len({p.reclamo.revision for p in propios}) == len(propios) and cp.comandos_confirmados
        orden = repo.obtener(estado.orden_id)
        assert orden.estado.value == ("Aprobada" if nodo == "aprobada" else "PendienteAprobacion")

    nuevo = crear()
    nuevo.inbox.recibir(revision)
    nuevo.procesar()
    assert nuevo.checkpoints.obtener(cid) == cp
    if nodo != "espera_evidencia":
        assert repo.obtener(estado.orden_id) == orden and not rele.publicar_siguiente(entrada.instante)


class Dobles:
    def __init__(self, entrada, fuente, modo):
        self.entrada, self.fuente, self.modo = entrada, fuente, modo
        self.revisiones = 0
        self.contextos = 0

    def contextualizar(self, caso, evidencia, plazo):
        self.contextos += 1
        assert evidencia[0].evento.id == caso.evento_id
        if self.modo == "timeout" and self.contextos == 1:
            raise TimeoutError
        ref = caso.referencias[-1]
        hallazgos = ()
        if self.modo == "f09":
            hallazgos = (Hallazgo(tipo="f09", equipo="F-201A", referencia=ref),)
        if self.modo in ("f10", "mixto"):
            hallazgos = (Hallazgo(tipo="f10", equipo=caso.observado, referencia=ref),)
        if self.modo == "mixto":
            hallazgos += (Hallazgo(tipo="anomalia", equipo="B-101", referencia=ref),)
        return ContextoCaso(referencias=caso.referencias, hallazgos=hallazgos)

    def diagnosticar(self, caso, contexto, correccion, plazo):
        if self.modo == "invalido":
            return {"aprobada": True}
        if self.modo in ("f10", "mixto"):
            return Diagnostico(ruta="f10", observado=caso.observado, motivo="Contraste controlado",
                               referencias=contexto.referencias)
        if self.modo == "tardia" and caso.recibidas == 1:
            return Diagnostico(ruta="insuficiente", observado=caso.observado, motivo="Faltan muestras")
        raiz = "F-201A" if self.modo == "f09" else caso.observado
        codigo = "T-X-ERR" if self.modo == "codigo" or self.modo == "correctiva" and correccion else "T-B-VAL"
        repuestos = self.entrada.plan.materiales
        if self.modo == "f09":
            codigo = "T-F-CAR"
            repuestos = (MaterialNecesario(codigo="FC-CART-25", unidad="unidad", cantidad=Decimal(48)),)
        if self.modo in ("cantidad", "stock"):
            repuestos = (repuestos[0].model_copy(update={"cantidad": Decimal(100)}),)
        return Diagnostico(ruta="f09" if self.modo == "f09" else "candidato", observado=caso.observado, raiz=raiz,
                           referencias=contexto.referencias, motivo=correccion or "Hipótesis controlada",
                           propuesta=PropuestaOrden(equipo=raiz, tareas=(codigo,), materiales=repuestos))

    def revisar(self, caso, contexto, diagnostico, plazo):
        self.revisiones += 1
        return RevisionCandidato(favorable=self.modo not in ("repetido", "correctiva"), motivo="Revisión de prueba")

    def preparar(self, caso, diagnostico, identidad, plazo):
        entrada, propuesta = self.entrada, diagnostico.propuesta
        plan = entrada.plan.model_copy(update={"equipo": propuesta.equipo, "tareas": propuesta.tareas,
                                              "materiales": entrada.plan.materiales if self.modo == "cantidad" else propuesta.materiales})
        impacto = entrada.continuidad.valor
        inicio = entrada.instante + timedelta(hours=int(caso.correlation_id[-12:], 16) % 100000 + 1)
        ventana = Intervalo(desde=inicio, hasta=inicio + timedelta(hours=6))
        continuidad = Hecho[ContinuidadVerificada](valor=impacto.model_copy(update={
            "equipo": plan.equipo, "tareas": plan.tareas, "intervencion": ventana,
            "detiene_equipo": self.modo != "f09",
            "reserva": impacto.reserva.model_copy(update={"disponibilidad": ventana}),
        }), fuente=self.fuente("planta"))
        if self.modo == "continuidad":
            continuidad = Hecho[ContinuidadVerificada]()
        riesgo = Hecho[RiesgoEstructural](valor=RiesgoEstructural(
            equipo=plan.equipo, resultado="grave" if self.modo == "grave" else "descartado",
        ), fuente=self.fuente("inspeccion"))
        catalogo = entrada.catalogo
        inventario = entrada.inventario
        if self.modo in ("precio", "stock"):
            precio = None if self.modo == "precio" else PrecioUSD(importe=Decimal(1))
            catalogo = catalogo.model_copy(update={"materiales": tuple(
                m.model_copy(update={"precio": precio}) if m.codigo == "TX-VAL-KIT" else m for m in catalogo.materiales
            )})
        if self.modo == "stock":
            item, = inventario
            saldo = item.saldo.model_copy(update={"valor": item.saldo.valor.model_copy(update={"yacimiento": Decimal(100)})})
            inventario = (item.model_copy(update={"saldo": saldo}),)
        evaluacion = entrada.model_copy(update={"identidad": identidad, "plan": plan, "continuidad": continuidad,
                                                "riesgo": riesgo, "catalogo": catalogo, "inventario": inventario})
        return Preparacion(evaluacion=evaluacion, autoridad=Autoridad(actor_id="lab", rol="sistema",
                                                                      acreditacion=self.fuente("identidad")))


@pytest.fixture
def entorno_workflow(entrada, fuente, kit):
    config = ConfiguracionPostgres.desde_entorno()
    if config.host != "127.0.0.1" or not config.base.startswith("pia3_i51_") or config.usuario.endswith("_admin"):
        pytest.fail("El ensayo requiere base y rol aislados")
    repo = RepositorioOrdenes(config)
    InventarioOrdenes(repo).registrar_apertura(SaldoApertura(
        codigo=kit.codigo, unidad=kit.unidad, almacen="yacimiento", cantidad=Decimal(60),
        fuente=fuente("inventario"), autorizacion="LAB-I51",
    ))

    def crear(modo, **opciones):
        doble = Dobles(entrada, fuente, modo)
        flujo = WorkflowOrdenes(repo, doble, **opciones)
        evento = EventoSistema(id=f"EV-{uuid4().hex}", equipo="B-102", origen="sensor", tipo=TipoEvento.escalado,
                               ts=entrada.instante, resumen="Evento de laboratorio")
        captura = CapturaEscalado(evento=evento, revision=0)
        cid = flujo.inbox.recibir(captura)
        return repo, doble, flujo, cid, captura

    return crear


def alcanzar(flujo, cid, *nodos):
    for _ in range(25):
        checkpoint = flujo.avanzar(cid)
        if checkpoint.nodo in nodos:
            return checkpoint
    pytest.fail(f"El caso quedó en {checkpoint.nodo}")


@pytest.mark.parametrize(("modo", "nodo", "estado_orden", "motivo"), [
    ("normal", "aprobada", "Aprobada", "aprobacion_confirmada"),
    ("f09", "pendiente", "PendienteAprobacion", "revision_humana_confirmada"),
    ("f10", "sin_orden", None, "f10_corroborada"),
    ("mixto", "espera_evidencia", None, "f10_no_aislada_o_no_corroborada"),
    ("invalido", "espera_evidencia", None, "entrada_invalida"),
    ("repetido", "espera_evidencia", None, "diagnostico_repetido"),
    ("correctiva", "espera_evidencia", None, "revision_correctiva_agotada"),
    ("cantidad", "espera_evidencia", None, "acreditacion_incompatible"),
    ("codigo", "espera_evidencia", "Borrador", "borrador_no_publicable"),
    ("continuidad", "espera_evidencia", "Borrador", "borrador_no_publicable"),
    ("precio", "pendiente", "PendienteAprobacion", "revision_humana_confirmada"),
    ("grave", "pendiente", "PendienteAprobacion", "revision_humana_confirmada"),
    ("stock", "pendiente", "PendienteAprobacion", "revision_humana_confirmada"),
])
def test_workflow_efectos_postgresql(entorno_workflow, modo, nodo, estado_orden, motivo):
    repo, doble, flujo, cid, captura = entorno_workflow(modo)
    checkpoint = alcanzar(flujo, cid, nodo)
    assert checkpoint.thread_id == cid and checkpoint.estado["motivo"] == motivo
    orden = repo.obtener(id_orden(cid))
    assert (orden.estado.value if orden else None) == estado_orden
    if modo == "f09":
        assert orden.identidad.equipo_observado == "B-102" and orden.plan.equipo == "F-201A"
    if nodo == "pendiente":
        assert orden.motivo and checkpoint.espera == "planificador" and len(checkpoint.comandos_confirmados) == 2
        assert checkpoint.estado["motivos_dominio"]
    if modo == "stock":
        assert orden.evaluacion.costo_repuestos_usd == Decimal(100)
        assert checkpoint.estado["motivos_dominio"] == ["sin_stock_yacimiento"]
    if nodo == "aprobada":
        assert orden.liberacion.plan == orden.plan and orden.evaluacion_aprobacion.costo_repuestos_usd == Decimal(1900)
    if estado_orden == "Borrador":
        assert checkpoint.estado["motivos_dominio"]
    if modo in ("repetido", "correctiva"):
        assert doble.revisiones == (1 if modo == "repetido" else 2)
    with repo.transaccion() as db:
        publicaciones = db.execute("SELECT payload->>'estado' FROM ordenes.outbox WHERE orden_id = %s ORDER BY revision",
                                  (id_orden(cid),)).fetchall()
        assert publicaciones == ([('Borrador',), (estado_orden,)] if nodo in ("aprobada", "pendiente") else [])
        materiales = db.execute("SELECT count(*) FROM ordenes.reserva_material WHERE orden_id = %s", (id_orden(cid),))
        assert materiales.fetchone() == (int(nodo == "aprobada"),)
    assert flujo.inbox.recibir(captura) == cid and flujo.avanzar(cid) == checkpoint


@pytest.mark.parametrize("corte", ["borrador", "decidir", "revision"])
def test_corte_despues_commit_y_replay(entorno_workflow, monkeypatch, corte):
    repo, doble, flujo, cid, _ = entorno_workflow("grave" if corte == "revision" else "normal")
    preparado = alcanzar(flujo, cid, corte)
    if corte == "borrador":
        objeto, metodo = repo, "guardar_borrador"
    else:
        objeto, metodo = flujo.servicio, "ejecutar"
    original = getattr(objeto, metodo)

    def cortar(*args):
        original(*args)
        raise SystemExit("Corte simulado entre commits")

    with monkeypatch.context() as parche:
        parche.setattr(objeto, metodo, cortar)
        with pytest.raises(SystemExit, match="Corte simulado"):
            flujo.avanzar(cid)
    nuevo = WorkflowOrdenes(repo, doble)
    incompleto = nuevo.checkpoints.obtener(cid)
    assert incompleto.nodo == corte and incompleto.intentos == 1
    clave = "preparacion" if corte == "borrador" else "solicitud"
    assert incompleto.estado[clave] == preparado.estado[clave]

    def repetir(*args):
        pytest.fail("El efecto confirmado volvió a ejecutarse")

    with monkeypatch.context() as parche:
        parche.setattr(repo if corte == "borrador" else nuevo.servicio, metodo, repetir)
        assert nuevo.avanzar(cid).intentos == 0
    final = alcanzar(nuevo, cid, "pendiente" if corte == "revision" else "aprobada")
    assert final.estado["pasos"] >= incompleto.estado["pasos"]
    with repo.transaccion() as db:
        assert db.execute("SELECT count(*) FROM ordenes.revision WHERE orden_id = %s", (id_orden(cid),)).fetchone() == (2,)


def test_evidencia_tardia_reanuda_y_preserva_presupuesto(entorno_workflow):
    repo, doble, flujo, cid, captura = entorno_workflow("tardia")
    assert flujo.checkpoints.obtener(cid) is None
    assert cid in flujo.inbox.incidentes_listos(VERSION_WORKFLOW, limite=100)
    espera = alcanzar(flujo, cid, "espera_evidencia")
    assert cid not in flujo.inbox.incidentes_listos(VERSION_WORKFLOW, limite=100)
    flujo.inbox.recibir(captura)
    assert flujo.avanzar(cid) == espera
    nueva = captura.model_copy(update={"revision": 3, "evidencia": {"muestras": 4}})
    assert flujo.inbox.recibir(nueva) == flujo.inbox.recibir(nueva) == cid
    assert cid in flujo.inbox.incidentes_listos(VERSION_WORKFLOW, limite=100)
    relanzado = WorkflowOrdenes(repo, doble)
    despierta = relanzado.avanzar(cid)
    assert despierta.estado["pasos"] == espera.estado["pasos"] and despierta.deadline == espera.deadline
    final = alcanzar(relanzado, cid, "aprobada")
    assert final.estado["caso"]["recibidas"] == 2
    assert final.estado["pasos"] > espera.estado["pasos"]


def test_un_ejecutor_confirma_el_efecto_y_el_otro_no_reclama(entorno_workflow, monkeypatch):
    repo, doble, primero, cid, _ = entorno_workflow("normal")
    preparado = alcanzar(primero, cid, "decidir")
    activo, continuar = Event(), Event()
    confirmar = primero.servicio.ejecutar

    def demorar(solicitud):
        activo.set()
        assert continuar.wait(timeout=10)
        return confirmar(solicitud)

    monkeypatch.setattr(primero.servicio, "ejecutar", demorar)
    segundo = WorkflowOrdenes(RepositorioOrdenes(repo.config), doble)
    with ThreadPoolExecutor(max_workers=1) as pool:
        futuro = pool.submit(primero.avanzar, cid)
        try:
            assert activo.wait(timeout=10)
            assert segundo.avanzar(cid) is None
        finally:
            continuar.set()
        assert futuro.result(timeout=15).nodo == "aprobada"
    assert segundo.avanzar(cid).comandos_confirmados == (preparado.estado["solicitud"]["comando"]["id"],)


def test_presupuesto_de_pasos_tamano_y_reintento(entorno_workflow):
    repo, doble, flujo, cid, _ = entorno_workflow("normal", limites=LimitesWorkflow(pasos=1))
    alcanzar(flujo, cid, "diagnostico")
    reiniciado = WorkflowOrdenes(repo, doble)
    agotado = reiniciado.avanzar(cid)
    assert agotado.estado["motivo"] == "presupuesto_agotado" and repo.obtener(id_orden(cid)) is None

    repo, _, flujo, cid, _ = entorno_workflow("normal", limites=LimitesWorkflow(checkpoint_bytes=4096))
    acotado = alcanzar(flujo, cid, "bloqueado")
    assert acotado.estado["motivo"] == "checkpoint_excede_limite" and repo.obtener(id_orden(cid)) is None

    repo, doble, flujo, cid, _ = entorno_workflow("timeout")
    assert flujo.avanzar(cid).nodo == "contexto"
    corte = flujo.avanzar(cid)
    assert corte.nodo == "contexto" and corte.intentos == 1
    assert corte.estado["activo_ms"] == 3000
    recuperado = WorkflowOrdenes(repo, doble).avanzar(cid)
    assert recuperado.nodo == "diagnostico" and recuperado.estado["activo_ms"] >= 3000


def test_postgres_no_disponible_no_cambia_checkpoint(entorno_workflow):
    repo, doble, flujo, cid, _ = entorno_workflow("normal")
    preparado = alcanzar(flujo, cid, "decidir")
    with socket.socket() as reserva:
        reserva.bind(("127.0.0.1", 0))
        config = replace(repo.config, puerto=reserva.getsockname()[1])
        offline = WorkflowOrdenes(RepositorioOrdenes(config), doble)
        with pytest.raises(ErrorConexionPostgres):
            offline.avanzar(cid)
    assert flujo.checkpoints.obtener(cid) == preparado
    assert flujo.avanzar(cid).nodo == "aprobada"
    assert desde_jsonb(EstadoWorkflow, flujo.checkpoints.obtener(cid).estado).orden_id == id_orden(cid)


def test_corte_real_de_proceso_despues_de_confirmar(entorno_workflow):
    repo, doble, flujo, cid, _ = entorno_workflow("normal", limites=LimitesWorkflow(pasos=6))
    preparado = alcanzar(flujo, cid, "decidir")
    codigo = """
import os
import sys
from sistema.ordenes.persistencia import RepositorioOrdenes
from sistema.ordenes.workflow import WorkflowOrdenes
from sistema.postgres import ConfiguracionPostgres
w = WorkflowOrdenes(RepositorioOrdenes(ConfiguracionPostgres.desde_entorno()), object())
ejecutar = w.servicio.ejecutar
def interrumpir(solicitud):
    ejecutar(solicitud)
    os._exit(51)
w.servicio.ejecutar = interrumpir
w.avanzar(sys.argv[1])
"""
    proceso = subprocess.run([sys.executable, "-B", "-c", codigo, cid], timeout=25, capture_output=True, check=False)
    assert proceso.returncode == 51, proceso.stderr.decode(errors="replace")
    assert repo.obtener(id_orden(cid)).estado.value == "Aprobada"
    nuevo = WorkflowOrdenes(repo, doble)
    antes = nuevo.checkpoints.obtener(cid)
    assert antes.estado["solicitud"] == preparado.estado["solicitud"] and antes.estado["pasos"] == 6
    assert nuevo.avanzar(cid).comandos_confirmados == (preparado.estado["solicitud"]["comando"]["id"],)


def test_reanudar_borrador_usa_otra_revision_y_eventos_independientes_no_se_fusionan(entorno_workflow):
    repo, doble, flujo, cid, captura = entorno_workflow("continuidad")
    espera = alcanzar(flujo, cid, "espera_evidencia")
    original = repo.obtener(id_orden(cid))
    assert original.identidad.revision == 0 and original.plan is None
    contratag = captura.evento.model_copy(update={"id": f"EV-{uuid4().hex}"})
    otro = flujo.inbox.recibir(CapturaEscalado(evento=contratag, revision=0))
    assert otro != cid and flujo.avanzar(otro).estado["caso"]["evento_id"] == contratag.id
    flujo.inbox.recibir(captura.model_copy(update={"revision": 8, "evidencia": {"datos": "confirmados"}}))
    doble.modo = "normal"
    confirmado = alcanzar(flujo, cid, "aprobada")
    final = repo.obtener(id_orden(cid))
    assert final.identidad.id == original.identidad.id and final.identidad.revision == 2
    assert confirmado.estado["pasos"] > espera.estado["pasos"]
    flujo.inbox.recibir(captura.model_copy(update={"revision": 9, "evidencia": {"seguimiento": True}}))
    assert flujo.avanzar(cid) == confirmado


def test_f10_solo_cierra_la_evidencia_actual_y_reabre_ante_otra_anomalia(entorno_workflow):
    repo, doble, flujo, cid, captura = entorno_workflow("f10")
    final = alcanzar(flujo, cid, "sin_orden")
    assert repo.obtener(id_orden(cid)) is None
    assert flujo.avanzar(cid) == final
    flujo.inbox.recibir(captura.model_copy(update={"revision": 4, "evidencia": {"anomalia_coexistente": True}}))
    doble.modo = "mixto"
    assert cid in flujo.inbox.incidentes_listos(VERSION_WORKFLOW, limite=100)
    reabierto = alcanzar(flujo, cid, "espera_evidencia")
    assert reabierto.estado["motivo"] == "f10_no_aislada_o_no_corroborada"
    assert reabierto.estado["pasos"] > final.estado["pasos"]
