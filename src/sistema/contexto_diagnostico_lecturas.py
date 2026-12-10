"""Lecturas acotadas para el contexto de diagnóstico del workflow."""

import json
import logging
from datetime import date, datetime, timedelta, timezone
from time import monotonic

from sistema.context_builder import ErrorContexto, construir_contexto
from sistema.context_builder_models import (
    Alcance, DatosDiagnostico, FalloFuente, Lectura, OrdenesDiagnostico, Presupuesto,
    RelacionDiagnostico, SolicitudContextoDiagnostico,
)
from sistema.contexto_diagnostico import (
    CANTIDAD_CHUNKS, CORPUS_DIAGNOSTICO, _IDENTIDADES_FABRICANTE, _fecha, consultas_documentales,
    seleccionar_evidencia, terminos_tecnicos,
)
from sistema.ordenes.contraste_causal import (
    CITAS_F07, PARES_F07, RELACIONADAS, ContrasteCausal, contrastar_local, episodio_filtro_alto,
    lectura_local_comparable, muestras_b1, resumir,
)
from sistema.ordenes.workflow_modelos import ContextoCaso, ReferenciaEvidencia
from sistema.plant_tool_http import DESTINOS
from sistema.plant_tool_models import (
    Equipo, ErrorTool, HistorialSensores, ListaMateriales, Orden, Pagina, PaginaReferencia, Stock, Tarea,
)
from sistema.plant_tools import CatalogoToolsPlanta, cargar_referencia
from sistema.rag_corpus import INSPECCION_POR_VARIABLE, SHA_SIMULADOR, AlcanceInspeccion
from sistema.rag_retrieval import RecuperadorPostgres, ResultadoManuales


logger = logging.getLogger(__name__)
_BOMBAS = {"B-101", "B-102", "B-103"}
_AGUAS_ARRIBA = {"F-201A": "presion_diferencial", "F-201B": "presion_diferencial", "TK-301": "nivel"}
_ZONA_PLANTA = timezone(timedelta(hours=-3))
_VIGENCIA_TOPOLOGIA = date(2025, 7, 1)
_MODOS_DOCUMENTALES = {"textual": "textual_postgresql", "semantica": "semantica_pgvector", "hibrida": "hibrida_rrf"}


def _indicios(entrada):
    for evidencia in entrada.evidencias:
        if evidencia.variable:
            yield evidencia.equipo, evidencia.variable, None
        for fila in evidencia.detalle.get("filas", ()):
            yield evidencia.equipo, fila.get("variable"), fila.get("observacion")
        for regla in evidencia.detalle.get("reglas", ()):
            yield evidencia.equipo, regla.get("variable_canonica"), regla.get("observacion")


def _acotar_episodio(entrada, contraste):
    if len(entrada.evidencias) != 1:
        return entrada
    e, = entrada.evidencias
    episodio = e.detalle.get("episodio")
    omisiones = set(e.omisiones) - ({"parte_sin_vinculo_al_incidente"} if contraste is not None else set())
    if e.origen != "sensor" or omisiones or e.fotos or not isinstance(episodio, dict):
        return entrada
    campos = {"ts", "nivel", "calidad", "valor_canonico", "unidad_canonica", "alarma_alta", "alarma_baja"}
    evidencia = episodio["evidencia"]
    if contraste and contraste.tipo == "filtro" and contraste.series:
        # El resumen se calcula con la serie completa antes de compactar. Conservar los puntos
        # que el reviewer usa para comprobar los extremos y la concordancia del manómetro.
        primaria = contraste.series[0]
        ventana = [(ts, muestra) for muestra in evidencia
                   if primaria.desde <= (ts := _fecha(muestra["ts"])) <= primaria.hasta]
        relevantes = {primaria.desde, primaria.hasta}
        relevantes.update(pos[0] for pos in (
            min(ventana, key=lambda par: par[1]["valor_canonico"]),
            max(ventana, key=lambda par: par[1]["valor_canonico"]),
        ))
        if contraste.local:
            instante = contraste.local.ts
            relevantes.add(max(ts for ts, _ in ventana if ts <= instante))
            relevantes.add(min(ts for ts, _ in ventana if ts >= instante))
        evidencia = [muestra for ts, muestra in ventana if ts in relevantes]
    detalle = e.detalle | {"episodio": episodio | {
        "evidencia": [{k: v for k, v in m.items() if k in campos} for m in evidencia],
    }}
    if "tendencias" in detalle:
        detalle["tendencias"] = [{
            "variable": t["variable"], "unidad": t["unidad"], "estado": t.get("estado"),
            "cobertura_verificada": t["cobertura_verificada"],
            "muestras": [{k: v for k, v in m.items() if k in {"ts", "valor"}} for m in t["muestras"]],
        } for t in detalle["tendencias"] if t["variable"] == e.variable]
    return entrada.model_copy(update={"evidencias": (e.model_copy(update={"detalle": detalle}),)})


def _raiz_candidata(entrada, pares, terminos, fecha_planta):
    observado = entrada.equipo_observado
    if fecha_planta < _VIGENCIA_TOPOLOGIA or observado not in _BOMBAS or (
        (observado, "presion_succion") not in pares and "cavitación succión" not in terminos
    ):
        return None
    otro = next((tag for tag, variable in pares if _AGUAS_ARRIBA.get(tag) == variable), "F-201B")
    return RelacionDiagnostico(observado=observado, candidato=otro, fuente="MBP-4 §2.1 · Proceso")


def _estado(error):
    if error.codigo in {"corpus_no_disponible", "fuente_no_disponible", "espacio_no_disponible",
                        "embedding_no_disponible"}:
        return "no_disponible"
    return "tiempo_agotado" if error.codigo in {"tiempo_agotado", "tiempo_embedding_agotado"} else "invalida"


class _BusquedaExperimental:
    def __init__(self, lector):
        self.buscar = lector.buscar_experimental


class LecturasDiagnostico:
    def __init__(self, config, transport, *, presupuesto=Presupuesto(), evidencia_visual=(),
                 modo_documental="textual", proveedor_embedding=None, destino_planta="http://sim:8100",
                 inspeccion_compacta=False):
        if destino_planta not in DESTINOS:
            raise ValueError("Destino de tools no autorizado")
        if (modo_documental not in _MODOS_DOCUMENTALES or
                modo_documental != "textual" and (
                    proveedor_embedding is None or proveedor_embedding.modelo.ambito != "prueba"
                )):
            raise ValueError("La lectura vectorial de diagnóstico requiere un proveedor experimental")
        self.config, self.transport, self.presupuesto = config, transport, presupuesto
        self.destino_planta = destino_planta
        self.evidencia_visual = tuple(evidencia_visual)
        self.modo_documental, self.proveedor_embedding = modo_documental, proveedor_embedding
        self.inspeccion_compacta = inspeccion_compacta

    def contextualizar(self, caso, evidencia, plazo, *, resultados_visuales=()) -> ContextoCaso:
        entrada = seleccionar_evidencia(caso, evidencia)
        principal = episodio_filtro_alto(entrada)
        if principal is not None:
            causal = self._obtener_filtro(entrada, principal, plazo - 0.08)
            contraste_filtro = causal[1]
            if (self.inspeccion_compacta and contraste_filtro.local and contraste_filtro.series
                    and contraste_filtro.local.homologado < contraste_filtro.series[0].minima):
                instrumental = self._obtener_causal(entrada, plazo - 0.08)
                if instrumental and instrumental[1].candidato:
                    causal = instrumental
        else:
            causal = self._obtener_causal(entrada, plazo - 0.08) if self.inspeccion_compacta else None
        solicitud, contraste = causal if causal else (self.obtener(entrada, plazo - 0.08), None)
        if self.inspeccion_compacta or principal is not None:
            solicitud = solicitud.model_copy(update={"caso": _acotar_episodio(solicitud.caso, contraste)})
        if resultados_visuales:
            datos = solicitud.datos.model_copy(update={"evidencia_visual": resultados_visuales})
            solicitud = solicitud.model_copy(update={"datos": datos})
        ensamblado = construir_contexto(solicitud)
        referencias = tuple(ReferenciaEvidencia(evento_id=e.evento_id, revision=r)
                            for e in entrada.evidencias for r in e.revisiones)
        logger.info("contexto_diagnostico correlation_id=%s evidencias=%d tokens=%d bytes=%d",
                    caso.correlation_id, len(entrada.evidencias), ensamblado.uso.tokens, ensamblado.uso.bytes_serializados)
        return ContextoCaso(referencias=referencias, diagnostico=ensamblado, contraste=contraste)

    def _lector(self, fallos, plazo):
        def leer(fuente, argumentos, modelo):
            limite = min(plazo, monotonic() + 0.45)
            catalogo = CatalogoToolsPlanta(self.destino_planta, transport=self.transport, plazo=limite)
            try:
                if monotonic() >= limite:
                    raise ErrorTool("tiempo_agotado", "Presupuesto de consulta agotado")
                bruto = catalogo.ejecutar(fuente, argumentos)
                dato = modelo.model_validate_json(json.dumps(bruto))
                return Lectura(obtenida_en=datetime.now(timezone.utc), dato=dato)
            except ErrorTool as error:
                fallos.append(FalloFuente(fuente=fuente, estado=_estado(error)))
            except (TypeError, ValueError):
                fallos.append(FalloFuente(fuente=fuente, estado="invalida"))
            return None
        return leer

    def _obtener_filtro(self, entrada, principal, plazo):
        equipo, variable = principal.equipo, principal.variable
        pares = ((equipo, variable), *PARES_F07)
        equipos = tuple(tag for tag, _ in pares)
        fallos = []
        leer = self._lector(fallos, plazo)
        definiciones = leer("consultar_equipos", {"limite": 15}, Pagina[Equipo])
        fichas = {item.tag: item for item in definiciones.dato.items if item.tag in equipos} if definiciones else {}
        sensores = {(s.tag, s.variable): s for ficha in fichas.values() for s in ficha.sensores}
        muestras = muestras_b1(principal)
        desde = max(principal.ts - timedelta(minutes=3), min((t for t, _, _ in muestras if t), default=principal.ts))
        tolerancia = timedelta(seconds=60)
        primaria = resumir(sensores.get((equipo, variable)), muestras, desde, principal.ts, tolerancia=tolerancia)
        local = lectura_local_comparable(principal, fichas.get(equipo), primaria, muestras, admitir_escalada=True)
        series = {(equipo, variable): primaria} if primaria else {}
        documentos, citas = None, ()
        if primaria and primaria.estado == "alta" and local and local.homologado > primaria.alta:
            for tag, var in PARES_F07:
                lectura = leer("consultar_historial_sensores", {
                    "tag": tag, "variable": var, "desde": primaria.desde, "hasta": primaria.hasta, "limite": 240,
                }, HistorialSensores)
                if lectura and (lectura.dato.tag, lectura.dato.variable) == (tag, var) and not lectura.dato.truncado:
                    resumen = resumir(sensores.get((tag, var)), tuple((m.ts, m.valor, lectura.dato.unidad)
                                      for m in lectura.dato.items), primaria.desde, primaria.hasta, tolerancia=tolerancia)
                    if resumen:
                        series[tag, var] = resumen
            fecha = entrada.corte.astimezone(_ZONA_PLANTA).date()
            documentos, citas = self._secciones_causales(fecha, ((equipo, CITAS_F07),), fallos, plazo)
        contraste = ContrasteCausal(
            tipo="filtro", referencia=ReferenciaEvidencia(evento_id=principal.evento_id, revision=principal.revision),
            series=tuple(series.values()), local=local,
            faltantes=tuple(f"{tag} {var}" for tag, var in pares if (tag, var) not in series),
        )
        return SolicitudContextoDiagnostico(
            caso=entrada, alcance=Alcance(equipos=(equipo,), variables=(variable,)),
            datos=DatosDiagnostico(equipos=definiciones, documentos=documentos, citas=citas,
                                   fallos=tuple(fallos), evidencia_visual=self.evidencia_visual),
            evaluado_en=datetime.now(timezone.utc),
            # Las series secundarias quedan en el contraste tipado. Reservar espacio para las cinco secciones.
            presupuesto=self.presupuesto.model_copy(update={"tope_documentos": 3200}),
        ), contraste

    def _obtener_causal(self, entrada, plazo):
        principal = next((e for e in entrada.evidencias if e.evento_id == entrada.evento_id and e.origen == "sensor"), None)
        if principal is None:
            return None
        observado, variable, corte = principal.equipo, principal.variable, entrada.corte
        fecha = corte.astimezone(_ZONA_PLANTA).date()
        succion = (observado in _BOMBAS and variable == "presion_succion"
                   and fecha >= _VIGENCIA_TOPOLOGIA)
        datos_locales = principal.detalle.get("lectura_local_confirmada", {})
        instante_local = _fecha(datos_locales.get("ts"))
        instrumento = (variable in RELACIONADAS and instante_local is not None
                       and principal.ts - timedelta(minutes=3) <= instante_local <= principal.ts)
        if not succion and not instrumento:
            return None
        filtros = tuple(tag for tag, variables in cargar_referencia().equipos.items()
                        if "presion_diferencial" in variables) if succion else ()
        fallos = []
        leer = self._lector(fallos, plazo)
        pares = ([(tag, "presion_diferencial") for tag in filtros] +
                 [(observado, "vibracion"), ("FT-401", "caudal")] if succion else
                 [(tag or observado, var) for var, tag in RELACIONADAS[variable]])
        equipos = tuple(dict.fromkeys((observado, *(tag for tag, _ in pares))))
        definiciones = {}
        for tag in equipos:
            lectura = leer("consultar_equipos", {"tag": tag, "limite": 1}, Pagina[Equipo])
            if lectura and len(lectura.dato.items) == 1 and lectura.dato.items[0].tag == tag:
                definiciones[tag] = lectura

        def sensor(tag, var):
            lectura = definiciones.get(tag)
            return next((s for s in lectura.dato.items[0].sensores
                         if (s.tag, s.variable) == (tag, var)), None) if lectura else None

        muestras = muestras_b1(principal)
        desde = max((principal.ts - timedelta(minutes=3)),
                    min((t for t, _, _ in muestras if t is not None), default=principal.ts))
        primaria = resumir(sensor(observado, variable), muestras, desde, principal.ts)
        local = None
        if instrumento:
            definicion = definiciones[observado].dato.items[0] if observado in definiciones else None
            local = contrastar_local(principal, definicion, primaria, muestras)
        series = {}
        lecturas_historian = []
        if primaria and (succion or local):
            series[(observado, variable)] = primaria
            for tag, var in pares:
                lectura = leer("consultar_historial_sensores", {
                    "tag": tag, "variable": var, "desde": primaria.desde, "hasta": primaria.hasta, "limite": 12,
                }, HistorialSensores)
                if lectura and (lectura.dato.tag, lectura.dato.variable) == (tag, var) and not lectura.dato.truncado:
                    resumen = resumir(sensor(tag, var), tuple((m.ts, m.valor, lectura.dato.unidad)
                                     for m in lectura.dato.items), primaria.desde, primaria.hasta)
                    if resumen:
                        series[tag, var] = resumen
                        lecturas_historian.append(lectura)
        faltantes = tuple(f"{tag} {var}" for tag, var in ((observado, variable), *pares) if (tag, var) not in series)
        candidato = None
        raiz = None
        if succion and len(filtros) == 2 and not faltantes and primaria.estado == "baja":
            activos = [tag for tag in filtros if series[tag, "presion_diferencial"].estado == "alta"
                       and definiciones[tag].dato.items[0].tipo == "filtro"]
            if len(activos) == 1 and all(series[tag, "presion_diferencial"].estado == "normal"
                                        for tag in filtros if tag not in activos):
                candidato = activos[0]
                raiz = RelacionDiagnostico(observado=observado, candidato=candidato, fuente="MBP-4 §2.1 · Proceso")
        if instrumento and local and not faltantes and all(series[par].estado == "normal" for par in pares):
            candidato = observado
        secciones = [(observado, ("MBP-4 §6.11",) if succion else ("MBP-4 §6.12",))]
        if raiz:
            secciones.append((raiz.candidato, ("MBP-4 §6.9",)))
        documentos, citas = self._secciones_causales(fecha, secciones, fallos, plazo)
        contraste = ContrasteCausal(
            tipo="succion" if succion else "instrumento",
            referencia=ReferenciaEvidencia(evento_id=principal.evento_id, revision=principal.revision),
            series=tuple(series.values()), local=local, candidato=candidato, faltantes=faltantes,
        )
        return SolicitudContextoDiagnostico(
            caso=entrada.model_copy(update={"raiz_candidata": raiz}),
            alcance=Alcance(equipos=equipos, variables=tuple(dict.fromkeys((variable, *(v for _, v in pares))))),
            datos=DatosDiagnostico(equipos=definiciones.get(observado),
                                   equipos_relacionados=(definiciones[raiz.candidato],) if raiz else (),
                                   historian=tuple(lecturas_historian), documentos=documentos, citas=citas,
                                   fallos=tuple(fallos), evidencia_visual=self.evidencia_visual),
            evaluado_en=datetime.now(timezone.utc), presupuesto=self.presupuesto,
        ), contraste

    def _secciones_causales(self, fecha, secciones, fallos, plazo):
        try:
            recuperador = RecuperadorPostgres(
                self.config, CORPUS_DIAGNOSTICO, plazo=min(plazo, monotonic() + 0.85),
                revision=SHA_SIMULADOR, cantidad_chunks=CANTIDAD_CHUNKS, fecha_corte=fecha,
            )
            with recuperador.lote_lectura() as lector:
                items = tuple(par for tag, citas in secciones for par in lector.buscar_secciones(tag, citas))
        except ErrorTool as error:
            fallos.append(FalloFuente(fuente="buscar_manuales", estado=_estado(error)))
            return None, ()
        if not items:
            return None, ()
        documentos, citas = zip(*items, strict=True)
        return Lectura[ResultadoManuales](obtenida_en=datetime.now(timezone.utc), dato=ResultadoManuales(
            corpus=CORPUS_DIAGNOSTICO, modo="textual_postgresql", resultados=[
                d.model_copy(update={"posicion": i}) for i, d in enumerate(documentos, 1)
            ],
        )), citas

    def obtener(self, entrada, plazo, *, top_k=4):
        observado, corte = entrada.equipo_observado, entrada.corte
        try:
            fecha_planta = corte.astimezone(_ZONA_PLANTA).date()
            desde_ordenes = corte - timedelta(days=180)
            desde_muestras = corte - timedelta(minutes=10)
        except OverflowError:
            raise ErrorContexto("entrada_temporal_invalida") from None
        oficial = cargar_referencia()
        indicios = tuple(_indicios(entrada))
        terminos = terminos_tecnicos(texto for _, _, texto in indicios if isinstance(texto, str))
        pares = tuple(sorted({(tag, variable) for tag, variable, _ in indicios
                             if isinstance(variable, str) and variable in oficial.equipos.get(tag, {})}))
        raiz = _raiz_candidata(entrada, pares, terminos, fecha_planta)
        equipos = (observado, raiz.candidato) if raiz else (observado,)
        entrada = entrada.model_copy(update={"raiz_candidata": raiz})
        if raiz and _AGUAS_ARRIBA[raiz.candidato] in oficial.equipos.get(raiz.candidato, {}):
            pares = tuple(dict.fromkeys((*pares, (raiz.candidato, _AGUAS_ARRIBA[raiz.candidato]))))
        pares = tuple(par for par in pares if par[0] in equipos)
        cubiertos = {
            (e.equipo, t["variable"])
            for e in entrada.evidencias if e.ts == corte
            for t in e.detalle.get("tendencias", ())
            if t.get("cobertura_verificada") is True and _fecha(t.get("hasta")) == corte
            and (desde_tendencia := _fecha(t.get("desde"))) is not None and desde_tendencia <= desde_muestras
            and t.get("unidad") == oficial.equipos.get(e.equipo, {}).get(t["variable"])
        }
        fallos = []

        leer = self._lector(fallos, plazo)

        definiciones = tuple(
            leer("consultar_equipos", {"tag": tag, "limite": 1}, Pagina[Equipo]) for tag in equipos
        )
        # La página oficial no repite el filtro. Se agrega al envelope de procedencia al validar la lectura.
        ordenes = self._ordenes(leer, equipos, desde_ordenes, corte)
        documentos, citas = self._documentos(corte, fecha_planta, equipos, pares, terminos, definiciones, ordenes,
                                            fallos, plazo, top_k)
        pendientes = [par for par in pares if par not in cubiertos]
        if raiz:
            pendientes.sort(key=lambda par: (par[0] == observado, par[1] != "presion_succion"))
        historian = tuple(filter(None, (
            leer("consultar_historial_sensores",
                 {"tag": tag, "variable": var, "desde": desde_muestras, "hasta": corte, "limite": 12},
                 HistorialSensores) for tag, var in pendientes[:2]
        )))
        if len(pendientes) > 2:
            entrada = entrada.model_copy(update={
                "incertidumbres": (*entrada.incertidumbres, "series_opcionales_omitidas_por_tope"),
            })
        if not pares and not terminos:
            entrada = entrada.model_copy(update={
                "incertidumbres": (*entrada.incertidumbres, "consulta_documental_sin_indicios"),
            })
        referencias = any(t.startswith(("acople", "empaquetadura", "cartuchos", "retén")) for t in terminos)
        materiales = tareas = stock = None
        codigos = ()
        if referencias:
            materiales = leer("consultar_lista_materiales", {"equipo": observado, "limite": 3}, ListaMateriales)
            tareas = leer("consultar_catalogo_tareas", {"equipo": observado, "limite": 2}, PaginaReferencia[Tarea])
            oficiales = {m.codigo for m in oficial.repuestos}
            codigo = next((r.codigo for p in ordenes if p.dato.equipo == observado
                           for o in p.dato.items if self._orden_al_corte(o, corte)
                           for r in o.repuestos or () if r.codigo in oficiales), None)
            if codigo:
                stock = leer("consultar_stock", {"codigo": codigo}, Stock)
                codigos = (codigo,)
        datos = DatosDiagnostico(
            equipos=definiciones[0], equipos_relacionados=tuple(filter(None, definiciones[1:])),
            historiales_ordenes=ordenes, historian=historian, documentos=documentos, citas=citas, fallos=tuple(fallos),
            materiales=(materiales,) if materiales else (), tareas=tareas, stock=(stock,) if stock else (),
            referencias_aplicables=referencias, historian_cubierto_por_b1=bool(pares and not pendientes),
            evidencia_visual=self.evidencia_visual,
        )
        return SolicitudContextoDiagnostico(
            caso=entrada, alcance=Alcance(equipos=equipos, variables=tuple(dict.fromkeys(v for _, v in pares)),
                                        incluir_ordenes=True, codigos=codigos),
            datos=datos, evaluado_en=datetime.now(timezone.utc), presupuesto=self.presupuesto,
        )

    @staticmethod
    def _ordenes(leer, equipos, desde, corte):
        paginas = []
        for tag in equipos:
            filtros = {"equipo": tag, "desde": desde, "hasta": corte}
            lectura = leer("consultar_historial_ordenes", filtros | {"limite": 3}, Pagina[Orden])
            if lectura:
                paginas.append(Lectura[OrdenesDiagnostico](
                    obtenida_en=lectura.obtenida_en,
                    dato=OrdenesDiagnostico(items=lectura.dato.items, total=lectura.dato.total,
                                           truncado=lectura.dato.truncado, **filtros),
                ))
        return tuple(paginas)

    @staticmethod
    def _orden_al_corte(orden, corte):
        return all(f is None or f <= corte for f in (orden.fecha, orden.fecha_inicio, orden.fecha_cierre, orden.fecha_aviso))

    def _documentos(self, corte, fecha_planta, equipos, pares, terminos, definiciones, ordenes, fallos, plazo, top_k):
        documentos, resoluciones = [], []
        obtenida_en = None
        plazo_documental = min(plazo, monotonic() + 0.85)
        for equipo, lectura in zip(equipos, definiciones, strict=True):
            definicion = lectura.dato.items[0] if lectura and lectura.dato.items else None
            variables = tuple(v for tag, v in pares if tag == equipo)
            antecedentes = (o.descripcion for p in ordenes if p.dato.equipo == equipo
                            for o in p.dato.items if o.descripcion and self._orden_al_corte(o, corte))
            try:
                consultas = consultas_documentales(equipo, variables, terminos, definicion=definicion,
                                                   antecedentes=antecedentes, top_k=top_k)
                if not consultas:
                    continue
                recuperador = RecuperadorPostgres(
                    self.config, CORPUS_DIAGNOSTICO, plazo=plazo_documental,
                    revision=SHA_SIMULADOR, cantidad_chunks=CANTIDAD_CHUNKS,
                    fecha_corte=fecha_planta, proveedor=self.proveedor_embedding,
                )
                with recuperador.lote_lectura() as lector:
                    variable = variables[0] if len(variables) == 1 else None
                    tarea = INSPECCION_POR_VARIABLE.get(variable)
                    inspeccion = ()
                    rodamiento = (
                        self.inspeccion_compacta
                        and self.modo_documental == "textual"
                        and equipo in _BOMBAS
                        and "desgaste rodamiento vibraci\u00f3n" in terminos
                    )
                    golpeteo = (self.inspeccion_compacta and self.modo_documental == "textual"
                                 and equipo in _BOMBAS and "golpeteo metálico válvulas pulsación" in terminos
                                 and not rodamiento)
                    if golpeteo:
                        inspeccion = lector.buscar_secciones(equipo, ("MBP-4 §6.4",))
                    elif rodamiento:
                        inspeccion = lector.buscar_secciones(
                            equipo, ("MBP-4 \u00a76.5",),
                        )
                    elif (self.inspeccion_compacta and not terminos and self.modo_documental == "textual" and tarea and definicion
                            and definicion.tag == equipo
                            and (definicion.fabricante, definicion.modelo) == _IDENTIDADES_FABRICANTE.get(equipo)):
                        inspeccion = lector.buscar_inspeccion(
                            equipo, AlcanceInspeccion(variable=variable, tarea=tarea, modelo=definicion.modelo),
                        )
                    if inspeccion:
                        items, verificadas = zip(*inspeccion, strict=True)
                    else:
                        lote = self._buscar_lote(lector, consultas)
                        items, verificadas = lote.resultados, lector.resolver_citas(lote, equipo)
                obtenida_en = datetime.now(timezone.utc)
                documentos.extend(items)
                resoluciones.extend(verificadas)
            except ErrorTool as error:
                fallos.append(FalloFuente(fuente="buscar_manuales", estado=_estado(error)))
            except (TypeError, ValueError):
                fallos.append(FalloFuente(fuente="buscar_manuales", estado="invalida"))
        lote = None
        if obtenida_en:
            lote = Lectura[ResultadoManuales](obtenida_en=obtenida_en, dato=ResultadoManuales(
                corpus=CORPUS_DIAGNOSTICO, modo=_MODOS_DOCUMENTALES[self.modo_documental], resultados=documentos,
            ))
        return lote, tuple(resoluciones)

    def _buscar_lote(self, lector, consultas):
        modo = self.modo_documental
        efectivo = _MODOS_DOCUMENTALES[modo]
        buscador = lector if modo == "textual" else _BusquedaExperimental(lector)
        catalogo = CatalogoToolsPlanta(retriever=buscador)
        resultados = []
        for consulta in consultas:
            bruto = catalogo.ejecutar("buscar_manuales", consulta.model_dump() | {"modo": modo})
            paginas = ResultadoManuales.model_validate_json(json.dumps(bruto))
            if paginas.corpus != CORPUS_DIAGNOSTICO or paginas.modo != efectivo or paginas.motivo_fallback is not None:
                raise ErrorTool("respuesta_invalida", "El corpus o el modo de lectura no coincide")
            resultados.extend(paginas.resultados)
        candidatos = sorted(resultados, key=lambda item: item.posicion)
        return ResultadoManuales(corpus=CORPUS_DIAGNOSTICO, modo=efectivo, resultados=[
            item.model_copy(update={"posicion": rank}) for rank, item in enumerate(candidatos, 1)
        ])
