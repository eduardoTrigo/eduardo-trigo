import json
import os
from contextlib import contextmanager
from datetime import date
from hashlib import sha256
from types import SimpleNamespace

import psycopg
import pytest
from psycopg.types.json import Jsonb
from pydantic import ValidationError

from scripts.evaluar_rag_retrieval import _adaptar, evaluar_variante
from sistema import rag_embeddings, rag_retrieval
from sistema.plant_tool_models import ErrorTool
from sistema.plant_tools import CatalogoToolsPlanta
from sistema.postgres import ConfiguracionPostgres, ErrorConexionPostgres
from sistema.rag_corpus import CITA_ALCANCE_MBP, CITAS_INSPECCION_MBP, CORPUS_PIA3, AlcanceInspeccion
from sistema.rag_embeddings import ModeloEmbedding
from sistema.rag_retrieval import (
    ConsultaManuales, RecuperadorPostgres, ResultadoManuales, _fusion_rrf, _parametros, _resultado,
)


CORPUS = "1" * 64
CONFIG = ConfiguracionPostgres("localhost", 5432, "pia3", "pia3_app", "clave-de-prueba")


@pytest.mark.parametrize(("caso", "esperado"), [
    ("equipo_y_alcance", "verificada"),
    ("otro_equipo", "indeterminada"),
    ("sin_alcance_acreditado", "indeterminada"),
    ("otra_planta", "indeterminada"),
    ("exclusion_explicita", "indeterminada"),
    ("extracto_truncado", "indeterminada"),
    ("opcional", "indeterminada"),
    ("serie_desconocida", "indeterminada"),
    ("serie_incompatible", "no_aplicable"),
    ("revision_c", "obsoleta"),
    ("metadatos_contradictorios", "inconsistente"),
    ("texto_adulterado", "inconsistente"),
])
def test_resolucion_documental_hereda_solo_alcance_acreditado(caso, esperado):
    doc, revision, tipo, seccion = "MBP-4", "4", "manual_operadora", "6.8"
    aplicabilidad = "no_aplicable" if caso == "serie_incompatible" else "indeterminada"
    vigente = caso != "revision_c"
    if caso in {"serie_desconocida", "serie_incompatible", "revision_c", "opcional"}:
        doc, revision, tipo = ("TX350-D", "D", "manual_fabricante") if vigente else ("TX350-C", "C", "manual_fabricante")
        seccion = "12.1" if caso == "opcional" else "8.8"
    texto = "Equipos | Bombas\nFirma en sensores | Vibración moderada."
    if caso == "otra_planta":
        texto += "\nEste apartado corresponde a PIA-2."
    if caso == "exclusion_explicita":
        texto += "\nEste apartado no aplica a PIA-3."
    equipo = "F-201B" if caso == "otro_equipo" else "B-101"
    datos = (doc, "Manual", tipo, seccion, "Vibración", f"{doc} §{seccion}", 5, texto, caso == "extracto_truncado",
             vigente, revision, {"estado": aplicabilidad}, 0.0)
    candidato = _resultado(datos, 1)
    if caso == "texto_adulterado":
        candidato = candidato.model_copy(update={"texto": texto + " Adulteración."})
    if caso == "metadatos_contradictorios":
        candidato = candidato.model_copy(update={"revision": "3"})
    fila = (*datos, sha256(texto.encode()).hexdigest(), True, vigente, date(2024, 1, 1), True)
    recuperador = RecuperadorPostgres(CONFIG, CORPUS_PIA3, fecha_corte=date(2025, 8, 10))
    resuelta = recuperador._resolver(candidato, fila, equipo, alcance=caso != "sin_alcance_acreditado")
    assert resuelta.estado == esperado
    assert resuelta.aplica_a(candidato) is (esperado == "verificada")
    if resuelta.alcance_heredado:
        assert resuelta.alcance_heredado.cita == "MBP-4 §1.1"


@pytest.mark.parametrize("falla", [None, "otro_equipo", "otro_modelo", "fuera_del_corte", "texto_alterado"])
def test_recuperacion_de_inspeccion_exige_alcance_y_filas_conjuntas(monkeypatch, falla):
    equipo = "B-102"
    corte = date(2025, 8, 10)
    recuperador = RecuperadorPostgres(CONFIG, CORPUS_PIA3, fecha_corte=corte)
    alcance = AlcanceInspeccion(variable="vibracion", tarea="I-VIB", modelo="TX-350")
    ancla = "Planta | Bombas | Filtración | Inyección programada\nPIA-3 | 3 triplex TX-350 | FC-48 | 2.400"
    textos = (
        ancla,
        "TAG | Variable | Unidad | Alarma baja | Alarma alta | Disparo\n"
        f"{'B-103' if falla == 'otro_equipo' else equipo} | Vibración | mm/s | - | 7,1 | 11,2",
        "Código | Tarea | Detiene | Horas | Ejecutor\nI-VIB | Análisis con colector | No | 1 | contratista",
        f"Tarea | Procedimiento del fabricante\nI-VIB | {'TX-250' if falla == 'otro_modelo' else 'TX-350'} P-11",
    )
    filas = {}
    for cita, texto in zip((CITA_ALCANCE_MBP, *CITAS_INSPECCION_MBP), textos, strict=True):
        aplicabilidad = "confirmada" if cita == CITA_ALCANCE_MBP else "indeterminada"
        datos = ("MBP-4", "Manual", "manual_operadora", cita.split("§")[1], "Referencia", cita, 1,
                 texto, False, True, "4", {"estado": aplicabilidad}, 0.0)
        filas[cita] = (*datos, sha256(texto.encode()).hexdigest(), falla != "texto_alterado", True,
                       date(2025, 9, 1) if falla == "fuera_del_corte" else corte, True)
    monkeypatch.setattr(recuperador, "_leer_citas", lambda tag, citas: filas)
    resultados = recuperador.buscar_inspeccion(equipo, alcance)
    assert bool(resultados) is (falla is None)
    if resultados:
        assert tuple(item.cita for item, _ in resultados) == CITAS_INSPECCION_MBP
        assert all(resolucion.aplica_a(item) for item, resolucion in resultados)


@pytest.mark.parametrize("datos", [
    {}, {"consulta": ""}, {"consulta": " \n\t "}, {"consulta": "?"}, {"consulta": "m" * 401},
    {"consulta": "aceite\0valido"}, {"consulta": "aceite", "otro": 1},
    {"consulta": "aceite", "top_k": "2"}, {"consulta": "aceite", "top_k": 21},
    {"consulta": "aceite", "filtros": {"equipo": "B-101 OR true"}},
    {"consulta": "aceite", "filtros": {"documento": "../manual"}},
    {"consulta": "aceite", "filtros": {"modelo": "TX-350", "sql": "SELECT 1"}},
    {"consulta": "aceite", "filtros": {"vigencia": False}},
    {"consulta": "aceite", "filtros": {"aplicabilidad": "no_aplicable"}},
])
def test_argumentos_estrictos(datos):
    with pytest.raises(ValidationError):
        ConsultaManuales.model_validate(datos)


def test_catalogo_expone_tool_sin_abrir_postgres(monkeypatch):
    monkeypatch.delenv("POSTGRES_PASSWORD", raising=False)
    monkeypatch.delenv("PIA3_RAG_CORPUS_ID", raising=False)
    catalogo = CatalogoToolsPlanta()
    assert len(catalogo.catalogo()) == 8
    assert catalogo.ejecutar("consultar_stock", {"codigo": "TX-VAL-KIT"})
    with pytest.raises(ErrorTool) as error:
        catalogo.ejecutar("buscar_manuales", {"consulta": "aceite"})
    assert error.value.codigo == "configuracion_invalida"


def test_tool_delega_y_distingue_resultado_vacio():
    class Vacio:
        def buscar(self, consulta):
            assert consulta.consulta == "aceite del cárter"
            assert consulta.filtros.equipo == "B-103"
            return ResultadoManuales(modo="textual_postgresql", corpus=CORPUS, resultados=[])

    tool = CatalogoToolsPlanta(retriever=Vacio())
    assert tool.ejecutar("buscar_manuales", {
        "consulta": "  aceite del cárter  ", "filtros": {"equipo": "B-103"},
    }) == {"modo": "textual_postgresql", "corpus": CORPUS, "resultados": []}


@pytest.mark.parametrize(("excepcion", "codigo", "intentos"), [
    (ErrorConexionPostgres, "fuente_no_disponible", 1),
    (psycopg.errors.QueryCanceled, "tiempo_agotado", 1),
    (psycopg.errors.UndefinedTable, "error_retrieval", 1),
    (psycopg.errors.SerializationFailure, "fuente_no_disponible", 2),
])
def test_fallos_controlados_y_reintento_acotado(monkeypatch, excepcion, codigo, intentos):
    llamadas = []

    @contextmanager
    def fallar(config, *, timeout_sentencia_ms):
        llamadas.append(timeout_sentencia_ms)
        raise excepcion("mensaje privado del servidor")
        yield

    monkeypatch.setattr("sistema.rag_retrieval.conectar_postgres", fallar)
    with pytest.raises(ErrorTool) as error:
        RecuperadorPostgres(CONFIG, CORPUS).buscar(ConsultaManuales(consulta="cárter"))
    assert error.value.codigo == codigo
    assert "privado" not in str(error.value)
    assert len(llamadas) == intentos and all(0 < t <= 3000 for t in llamadas)


def test_espacio_sintetico_se_rechaza_antes_de_conectar(monkeypatch):
    def conectar(*args, **kwargs):
        pytest.fail("La búsqueda semántica abrió conexión para un modelo de prueba")

    monkeypatch.setattr("sistema.rag_retrieval.conectar_postgres", conectar)
    modelo = ModeloEmbedding(nombre="prueba", revision="1", dimensiones=3, ambito="prueba", configuracion={})
    with pytest.raises(ErrorTool) as error:
        RecuperadorPostgres(CONFIG, CORPUS).verificar_espacio_semantico(modelo)
    assert error.value.codigo == "espacio_no_disponible"


@pytest.fixture
def carriles_vectoriales(monkeypatch):
    class Proveedor:
        modelo = ModeloEmbedding(nombre="prueba", revision="1", dimensiones=3, ambito="prueba", configuracion={})
        max_tokens = 40

        def __init__(self):
            self.llamadas = []

        def contar_tokens(self, texto):
            return len(texto.split())

        def consultas(self, textos, *, timeout_s):
            self.llamadas.extend(textos)
            return [(len(self.llamadas), 2, 3)]

    class Base:
        def __init__(self):
            self.espacios = []
            self.carriles = []

        def execute(self, sql, parametros=None):
            if sql == rag_retrieval._ESPACIO:
                self.espacios.append(parametros)
            if sql == rag_retrieval._COSENO:
                self.carriles.append(parametros)
            return self

        def fetchone(self):
            return (701,)

        def fetchall(self):
            return []

    proveedor, db = Proveedor(), Base()

    @contextmanager
    def conectar(*args, **kwargs):
        yield db

    monkeypatch.setattr(rag_retrieval, "conectar_postgres", conectar)
    return RecuperadorPostgres(CONFIG, CORPUS, proveedor=proveedor), proveedor, db


@pytest.mark.parametrize("modo", ["semantica", "hibrida"])
def test_reutiliza_el_vector_entre_carriles_con_filtros_independientes(carriles_vectoriales, modo):
    recuperador, proveedor, db = carriles_vectoriales
    with recuperador.lote_lectura() as lector:
        catalogo = CatalogoToolsPlanta(retriever=SimpleNamespace(buscar=lector.buscar_experimental))
        for tipo, k in (("manual_fabricante", 2), ("manual_operadora", 3)):
            catalogo.ejecutar("buscar_manuales", {
                "consulta": "cavitación", "modo": modo, "top_k": k,
                "filtros": {"tipo_documento": tipo, "vigencia": "vigente", "equipo": "B-101"},
            })
    assert proveedor.llamadas == ["cavitación"]
    assert len(db.espacios) == 1
    assert [p["tipo_documento"] for p in db.carriles] == ["manual_fabricante", "manual_operadora"]
    assert all(p["equipo"] == "B-101" and p["vigencia"] == "vigente" for p in db.carriles)
    assert all(p["espacio"] == proveedor.modelo.identidad and p["dimensiones"] == 3 for p in db.carriles)
    assert [json.loads(p["vector"]) for p in db.carriles] == [[1, 2, 3], [1, 2, 3]]
    if modo == "semantica":
        assert [p["top_k"] for p in db.carriles] == [2, 3]


def test_el_vector_depende_del_texto_exacto_y_no_sale_del_lote(carriles_vectoriales):
    recuperador, proveedor, db = carriles_vectoriales
    consulta = ConsultaManuales(consulta="cavitación", modo="semantica")
    with recuperador.lote_lectura() as lector:
        lector.buscar_experimental(consulta)
        lector.buscar_experimental(consulta.model_copy(update={"consulta": "Cavitación"}))
    with recuperador.lote_lectura() as lector:
        lector.buscar_experimental(consulta)
    assert proveedor.llamadas == ["cavitación", "Cavitación", "cavitación"]
    assert [json.loads(p["vector"])[0] for p in db.carriles] == [1, 2, 3]


@pytest.mark.parametrize("cambio", [{"revision": "2"}, {"configuracion": {"prefijo": "otro"}}, {"dimensiones": 4}])
def test_el_vector_del_lote_no_se_reutiliza_si_cambia_el_proveedor(carriles_vectoriales, cambio):
    recuperador, proveedor, db = carriles_vectoriales
    consulta = ConsultaManuales(consulta="cavitación", modo="semantica")
    with recuperador.lote_lectura() as lector:
        lector.buscar_experimental(consulta)
        proveedor.modelo = proveedor.modelo.model_copy(update=cambio)
        with pytest.raises(ErrorTool) as error:
            lector.buscar_experimental(consulta)
    assert error.value.codigo == "embedding_no_disponible"
    assert proveedor.llamadas == ["cavitación"]
    assert len(db.carriles) == 1


@pytest.mark.parametrize("etapa", ["embedding", "sql"])
def test_un_resultado_tardio_no_causa_ranking_ni_fallback_fuera_del_plazo(carriles_vectoriales, monkeypatch, etapa):
    recuperador, proveedor, db = carriles_vectoriales
    ahora = 10.0
    recuperador._plazo = 10.85
    monkeypatch.setattr(rag_embeddings, "monotonic", lambda: ahora)
    monkeypatch.setattr(rag_retrieval, "monotonic", lambda: ahora)

    def embed(textos, *, timeout_s):
        nonlocal ahora
        assert 0 < timeout_s <= 0.85
        if etapa == "embedding":
            ahora = 10.9
        return [(1, 2, 3)]

    execute = db.execute

    def sql(sentencia, parametros=None):
        nonlocal ahora
        if sentencia == rag_retrieval._COSENO:
            ahora = 10.9
        return execute(sentencia, parametros)

    def fallback(*args, **kwargs):
        pytest.fail("Se inició el fallback con el plazo agotado")

    monkeypatch.setattr(proveedor, "consultas", embed)
    monkeypatch.setattr(db, "execute", sql)
    monkeypatch.setattr(recuperador, "_buscar", fallback)
    consulta = ConsultaManuales(consulta="cavitación", modo="semantica", fallback_textual=True)
    with pytest.raises(ErrorTool) as error, recuperador.lote_lectura() as lector:
        lector.buscar_experimental(consulta)
    assert error.value.codigo == "tiempo_agotado"
    assert len(db.carriles) == (1 if etapa == "sql" else 0)


def test_vector_con_dimension_invalida_no_entra_en_el_lote(carriles_vectoriales, monkeypatch):
    recuperador, proveedor, db = carriles_vectoriales
    consulta = ConsultaManuales(consulta="cavitación", modo="semantica")
    consultas = proveedor.consultas
    with recuperador.lote_lectura() as lector:
        monkeypatch.setattr(proveedor, "consultas", lambda *_, **__: [(1, 2)])
        with pytest.raises(ErrorTool) as error:
            lector.buscar_experimental(consulta)
        assert error.value.codigo == "embedding_no_disponible"
        assert not db.carriles
        monkeypatch.setattr(proveedor, "consultas", consultas)
        lector.buscar_experimental(consulta)
    assert proveedor.llamadas == ["cavitación"] and len(db.carriles) == 1


def test_rrf_fusiona_por_id_con_puntajes_por_posicion_y_empates_estables():
    def fila(cita, puntaje):
        return (None, None, None, None, None, cita, puntaje)

    fusion = _fusion_rrf(
        [fila("C", 90000), fila("B", 1)],
        [fila("A", 0.9), fila("B", 0.7)],
    )
    assert [f[5] for f in fusion] == ["B", "A", "C"]
    assert [f[-1] for f in fusion] == [2 / 62, 1 / 61, 1 / 61]
    assert _fusion_rrf([], [fila("B", 0.3)]) == [fila("B", 1 / 61)]


def test_tool_expone_modo_textual_en_fallback_explicito(monkeypatch):
    recuperador = RecuperadorPostgres(CONFIG, CORPUS)
    textual = ResultadoManuales(modo="textual_postgresql", corpus=CORPUS, resultados=[])
    monkeypatch.setattr(recuperador, "_buscar", lambda *_, **__: textual)
    tool = CatalogoToolsPlanta(retriever=recuperador)
    with pytest.raises(ErrorTool, match="espacio"):
        tool.ejecutar("buscar_manuales", {"consulta": "bomba", "modo": "hibrida"})
    resultado = tool.ejecutar("buscar_manuales", {
        "consulta": "bomba", "modo": "hibrida", "fallback_textual": True,
    })
    assert resultado == {"modo": "textual_postgresql", "corpus": CORPUS,
                         "resultados": [], "motivo_fallback": "espacio_no_disponible"}


def test_adaptador_del_evaluador_deduplica_y_separa_orden_de_distractores():
    llamadas = []
    suite = [{"pregunta": "prueba", "distractores": ["TX350-C §A"], "relevantes": ["TX350-D §A"]}]

    def oficial(buscar, preguntas, ks):
        assert ks == (1, 3, 5, 10) and preguntas == suite
        assert buscar("prueba", 20) == ["TX350-C §A", "TX350-D §A"]
        return {"preguntas": [{
            "id": "prueba", "tipo": "prueba", "mrr": 0.0, "hit@10": 0,
            **{f"distractor@{k}": 0 for k in ks},
        }], "por_tipo": {"prueba": {}}}

    def buscar(pregunta, k):
        llamadas.append((pregunta, k))
        return ["TX350-C §A", "TX350-C §A", "TX350-D §A"]

    informe = evaluar_variante(oficial, buscar, suite)
    assert llamadas == [("prueba", 20)]
    assert informe["rev_C_antes_D"] == 1 and informe["rev_C_sin_D"] == 0
    assert informe["rev_C_distractora_antes_D_relevante"] == 1
    assert informe["por_tipo"]["prueba"]["distractor@5"] == 0
    assert informe["sin_acierto_20"] == ["prueba"]


def test_adaptador_transmite_consulta_y_k():
    class Resultado:
        resultados = []

    def buscar(consulta):
        assert consulta.consulta == "consulta de prueba" and consulta.top_k == 20
        return Resultado()

    assert _adaptar(buscar)("consulta de prueba", 20) == []


def test_parametros_conservan_cita_al_final_de_oracion_y_orden():
    consulta = ConsultaManuales(consulta="Ver TX350-D §A.1. Comparar historial OT-24-0001.")
    parametros = _parametros(consulta, CORPUS, 701)
    assert parametros["citas"] == ["historial ot-24-0001", "tx350-d §a.1"]


@pytest.fixture
def recuperador():
    if os.getenv("PIA3_RETRIEVAL_INTEGRATION") != "1":
        pytest.skip("Requiere PostgreSQL aislado con el corpus oficial ingresado")
    return RecuperadorPostgres.desde_entorno()


def _buscar(recuperador, consulta, *, top=5, **filtros):
    return recuperador.buscar(ConsultaManuales.model_validate({
        "consulta": consulta, "top_k": top, "filtros": filtros,
    })).resultados


def test_consulta_real_con_filtros_combinados_y_orden_estable(recuperador):
    filtros = dict(equipo="B-101", fabricante="trimax industrial", modelo="TX-350",
                   documento="TX350-D", tipo_documento="manual_fabricante", vigencia="vigente")
    resultados = _buscar(recuperador, "TX350-D §A.1 aceite del cárter", top=3, **filtros)
    assert len(resultados) == 3 and len({r.cita for r in resultados}) == 3
    assert resultados[0].cita == "TX350-D §A.1"
    assert resultados[0].seccion == "A.1" and resultados[0].pagina is not None
    assert all(r.vigente and r.revision == "D" and r.documento == "TX350-D" for r in resultados)
    assert [r.posicion for r in resultados] == [1, 2, 3]
    assert resultados == _buscar(recuperador, "TX350-D §A.1 aceite del cárter", top=3, **filtros)


def test_vigencia_aplicabilidad_alcance_general_e_historial(recuperador):
    assert all(r.vigente is not False for r in _buscar(recuperador, "TX350-C §3.2"))
    obsoletos = _buscar(recuperador, "TX350-C §3.2", vigencia="obsoleta", documento="TX350-C")
    assert obsoletos[0].cita == "TX350-C §3.2" and obsoletos[0].vigente is False
    comparacion = _buscar(recuperador, "FC48-3 §2.1 FC-24 FC-96", equipo="F-201A", aplicabilidad="confirmada")
    assert comparacion[0].cita == "FC48-3 §2.1"
    assert comparacion[0].aplicabilidad.referencias == ("FC-24", "FC-96")
    aplicables = _buscar(recuperador, "MBP-4 §17.1", equipo="B-102", documento="MBP-4", top=20)
    assert aplicables and all(not r.cita.startswith("MBP-4 §17") for r in aplicables)
    generales = _buscar(recuperador, "MBP-4 §6.1", equipo="F-201B")
    assert generales[0].cita == "MBP-4 §6.1" and generales[0].aplicabilidad.estado == "indeterminada"
    ot = _buscar(recuperador, "OT-24-0001", equipo="B-101", tipo_documento="historial")[0]
    assert ot.cita == "historial OT-24-0001" and ot.pagina is None and ot.vigente is None
    assert not _buscar(recuperador, "OT-24-0001", tipo_documento="historial", vigencia="vigente")


@pytest.mark.parametrize("codigo", ["FC-T02", "TX-T07", "F10"])
def test_mapa_oficial_de_codigos_y_texto_de_repuestos(recuperador, codigo):
    mapa = _buscar(recuperador, codigo, top=1, documento="MBP-4")
    assert mapa[0].cita == "MBP-4 §6.1" and codigo in mapa[0].texto
    repuesto = _buscar(recuperador, "TX-VAL-KIT", tipo_documento="manual_fabricante")
    assert any("TX-VAL-KIT" in fila.texto for fila in repuesto)


def test_corpus_inexistente_y_conexion_de_solo_lectura(recuperador):
    config = ConfiguracionPostgres.desde_entorno()
    with pytest.raises(ErrorTool) as error:
        _buscar(RecuperadorPostgres(config, "f" * 64), "aceite")
    assert error.value.codigo == "corpus_no_disponible"
    with recuperador._lectura() as db:
        assert db.execute("SHOW transaction_read_only").fetchone() == ("on",)
        assert db.execute("SHOW statement_timeout").fetchone() == ("2500ms",)
    assert not _buscar(recuperador, "zzinexistenteqx")


def test_espacio_operativo_incompleto_e_identidad_incompatible(recuperador):
    from sistema.postgres import conectar_postgres

    modelo = ModeloEmbedding(nombre="solo-metadatos-prueba", revision="1", dimensiones=3,
                             ambito="operativo", configuracion={})
    config = ConfiguracionPostgres.desde_entorno()
    with conectar_postgres(config) as db:
        class LectorEnTransaccion(RecuperadorPostgres):
            @contextmanager
            def _lectura(self):
                yield db

        db.execute(
            """
            INSERT INTO rag.indice (corpus_id, espacio, ambito, dimensiones, modelo)
            VALUES (%s, %s, %s, %s, %s) ON CONFLICT (corpus_id, espacio) DO NOTHING
            """, (recuperador.corpus, modelo.identidad, modelo.ambito, modelo.dimensiones,
                  Jsonb(modelo.model_dump(mode="json"))),
        )
        lector = LectorEnTransaccion(config, recuperador.corpus)
        for esperado in (modelo, modelo.model_copy(update={"revision": "2"})):
            with pytest.raises(ErrorTool) as error:
                lector.verificar_espacio_semantico(esperado)
            assert error.value.codigo == "espacio_no_disponible"
        db.rollback()
