import asyncio
import json
import logging
from threading import Event
from time import monotonic

import httpx
import pytest

from sistema.context_builder import _estimar_tokens
from sistema.execution_budget import ConsumoEjecucion, ControlEjecucion, CorteEjecucion, PresupuestoEjecucion
from sistema.part_agent import AgentePartes, ModeloNoDisponible, SalidaModelo
from sistema.part_extraction import extraer_parte
from sistema.part_ollama import DIGEST, MODELO, VERSION, ExtraccionOllama, proveedor_experimental
from test_agent_runtime import _fila_modelo, _nota_modelo
from test_part_extraction import definicion_planta
from test_security_messages import crear_nota


CONTEXTO = '{"entrada_actual":{"nota":"INYECCION DE PRUEBA"}}'
RESPUESTA = {
    "model": MODELO, "done": True, "done_reason": "stop", "prompt_eval_count": 120, "eval_count": 20,
    "message": {"role": "assistant", "content": '{"filas":[]}'},
}
_NOTA_BASE = "La dos está en 1640 de descarga. Oigo un sonido que no identifico."
_FRASE_NUEVA = "La tres está en 110 bares de descarga."


def _simular_omision_global(monkeypatch, texto, omitida):
    # El doble omite la frase solo en la extracción de la nota completa.
    # La comprobación residual ejecuta el extractor real sobre cada frase.
    def extraer(transcripcion, catalogo):
        if transcripcion == texto:
            transcripcion = transcripcion.replace(omitida, "")
        return extraer_parte(transcripcion, catalogo)

    monkeypatch.setattr("sistema.part_agent.extraer_parte", extraer)


def _servidor(respuesta=None, *, version=VERSION, digest=DIGEST, chat=None):
    async def responder(request):
        if request.url.path == "/api/version":
            return httpx.Response(200, json={"version": version})
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": MODELO, "digest": digest}]})
        assert request.url.path == "/api/chat"
        if chat:
            return await chat(json.loads(request.content))
        return httpx.Response(200, json=respuesta if respuesta is not None else RESPUESTA)

    return ExtraccionOllama("http://ollama-llm:11434", transporte=httpx.MockTransport(responder))


@pytest.mark.parametrize(("perfil", "ventana"), [("historico", 8192), ("historico-compacto", 4096)])
def test_ollama_contrato_estructurado_y_limites(perfil, ventana, monkeypatch):
    async def chat(datos):
        assert datos["model"] == MODELO and datos["runner"] == "llamacpp"
        assert datos["stream"] is datos["think"] is datos["truncate"] is datos["shift"] is False
        assert datos["options"] == {
            "temperature": 0, "num_ctx": ventana, "num_predict": 900, "num_thread": 1, "num_gpu": 0,
        }
        assert list(datos["format"]["properties"]) == ["filas"]
        assert datos["format"]["additionalProperties"] is False
        assert "tools" not in datos
        sistema, usuario = datos["messages"]
        assert sistema["role"] == "system" and "INYECCION" not in sistema["content"]
        assert usuario == {"role": "user", "content": CONTEXTO}
        return httpx.Response(200, json=RESPUESTA)

    monkeypatch.setenv("PIA3_LLM_PARTES_RESIDUAL", "1")
    monkeypatch.setenv("PIA3_ORDENES_MODELO", perfil)
    proveedor = proveedor_experimental()
    proveedor._transporte = _servidor(chat=chat)._transporte
    salida = SalidaModelo.model_validate(proveedor.extraer(CONTEXTO, timeout=0.5, max_tokens=900))
    assert salida.filas == []
    assert (salida.tokens_entrada, salida.tokens_salida) == (120, 20)


@pytest.mark.parametrize(("perfil", "repeticiones", "ventana", "fallback"), [
    ("historico", 300, 8192, "salida_invalida"),
    ("historico-compacto", 300, 4096, "salida_invalida"),
    ("historico-compacto", 500, 4096, "contexto_insuficiente"),
])
def test_presupuesto_residual_respeta_ventana_del_proveedor(perfil, repeticiones, ventana, fallback, monkeypatch):
    peticiones = []

    async def chat(datos):
        peticiones.append(datos)
        return httpx.Response(200, json=RESPUESTA)

    monkeypatch.setenv("PIA3_LLM_PARTES_RESIDUAL", "1")
    monkeypatch.setenv("PIA3_ORDENES_MODELO", perfil)
    proveedor = proveedor_experimental()
    proveedor._transporte = _servidor(chat=chat)._transporte
    catalogo = definicion_planta()
    catalogo["equipos"][1]["descripcion"] = "Bomba del medio y manómetro de descarga. " * 90
    texto = "Recorrida normal. " * repeticiones + f"{_NOTA_BASE} {_FRASE_NUEVA}"
    _simular_omision_global(monkeypatch, texto, _FRASE_NUEVA)
    nota = crear_nota()
    cfg = PresupuestoEjecucion()
    control = ControlEjecucion(nota.id, "prueba-ventana", cfg, ConsumoEjecucion(), inicio=monotonic(),
                              reloj=monotonic, cancelada=lambda: False)

    plan = AgentePartes(lambda: catalogo, modelo=proveedor, solo_residual=True).nota(control, nota, texto)

    assert plan.estado == "borrador_pendiente" and [fila.valor for fila in plan.filas] == [1640]
    assert control.fallback == fallback
    limite_compacto = 3 * 4096 // 4 - cfg.reserva_salida
    if fallback == "contexto_insuficiente":
        assert not peticiones and limite_compacto < control.consumo.tokens_contexto <= cfg.tokens_contexto
        assert control.consumo.intentos_modelo == 0
        return
    peticion, = peticiones
    assert control.consumo.intentos_modelo == 1
    assert peticion["options"]["num_ctx"] == ventana and peticion["options"]["num_predict"] == cfg.reserva_salida
    enviado = peticion["messages"][1]["content"]
    assert json.loads(enviado)["entrada_actual"]["nota"]["texto"] == texto
    tokens = _estimar_tokens(enviado)
    assert tokens == control.consumo.tokens_contexto
    if ventana == 4096:
        assert tokens <= limite_compacto
    else:
        assert limite_compacto < tokens <= cfg.tokens_contexto


@pytest.mark.parametrize("situacion", [
    "sin_candidatos", "candidato", "contradiccion", "contradiccion_heredada", "aclaracion", "timeout", "reanudado",
])
def test_extraccion_residual_solo_consulta_por_filas_admisibles(monkeypatch, situacion):
    catalogo = definicion_planta()
    texto = _NOTA_BASE
    if situacion in {"candidato", "timeout", "reanudado"}:
        texto += f" {_FRASE_NUEVA}"
        _simular_omision_global(monkeypatch, texto, _FRASE_NUEVA)
    elif situacion == "contradiccion":
        texto += " La dos hace un golpeteo metálico. La dos hace un ruido de rodamiento."
    elif situacion == "contradiccion_heredada":
        texto += " La dos hace un golpeteo metálico. Hace un ruido de rodamiento."
    elif situacion == "aclaracion":
        texto += f" La bomba está en 115 kilos de descarga. {_FRASE_NUEVA}"
        _simular_omision_global(monkeypatch, texto, _FRASE_NUEVA)

    rutas = []
    candidato, = extraer_parte(_FRASE_NUEVA, catalogo).filas

    async def chat(datos):
        if situacion == "timeout":
            raise httpx.ReadTimeout("Ollama sin respuesta")
        return httpx.Response(200, json=RESPUESTA | {"message": {"role": "assistant", "content": json.dumps({
            "filas": [candidato.model_dump(mode="json")],
        })}})

    proveedor = _servidor(chat=chat)
    transporte = proveedor._transporte

    async def registrar(peticion):
        rutas.append(peticion.url.path)
        return await transporte.handle_async_request(peticion)

    proveedor._transporte = httpx.MockTransport(registrar)
    nota = crear_nota()
    previo = int(situacion == "reanudado")
    control = ControlEjecucion(nota.id, "prueba-residual", PresupuestoEjecucion(), ConsumoEjecucion(intentos_modelo=previo),
                              inicio=monotonic(), reloj=monotonic, cancelada=lambda: False)
    plan = AgentePartes(lambda: catalogo, modelo=proveedor, solo_residual=True).nota(control, nota, texto)

    inferir = situacion in {"candidato", "timeout"}
    assert rutas == (["/api/version", "/api/tags", "/api/chat"] if inferir else [])
    assert control.consumo.intentos_modelo == previo + int(inferir)
    assert control.consumo.reintentos == 0
    assert plan.mensaje is not None
    if situacion != "aclaracion":
        assert plan.estado == "borrador_pendiente"
    assert [fila.valor for fila in plan.filas] == ([1640, 110] if situacion == "candidato" else [1640])
    assert bool(plan.contexto["pendientes"]) == (situacion == "aclaracion")
    assert control.fallback == ("modelo_no_disponible" if situacion == "timeout" else None)


@pytest.mark.parametrize("contenido", [
    "malformado", '{"filas":[],"extra":1}', '{"filas":{}}', '{"filas":[{"valor":"1"}]}',
    '{"filas":[],"filas":[]}', '{"filas":[],"tokens_entrada":1}',
])
def test_ollama_rechaza_salida_invalida(contenido):
    respuesta = RESPUESTA | {"message": {"role": "assistant", "content": contenido}}
    with pytest.raises(CorteEjecucion, match="salida_invalida"):
        _servidor(respuesta).extraer(CONTEXTO, timeout=0.5, max_tokens=900)


@pytest.mark.parametrize("cambios,motivo", [
    ({"done": False}, "salida_invalida"),
    ({"done_reason": "length"}, "salida_invalida"),
    ({"model": "otro:latest"}, "modelo_incompatible"),
    ({"message": RESPUESTA["message"] | {"tool_calls": [{}]}}, "salida_invalida"),
])
def test_ollama_rechaza_respuesta_incompleta_o_incompatible(cambios, motivo):
    with pytest.raises(CorteEjecucion, match=motivo):
        _servidor(RESPUESTA | cambios).extraer(CONTEXTO, timeout=0.5, max_tokens=900)


@pytest.mark.parametrize("cambios", [{"version": "0.9.6"}, {"digest": "0" * 64}])
def test_ollama_verifica_identidad_antes_de_enviar_contexto(cambios):
    async def chat(datos):
        pytest.fail("El contexto se envió a un servidor incompatible")

    with pytest.raises(CorteEjecucion, match="modelo_incompatible"):
        _servidor(chat=chat, **cambios).extraer(CONTEXTO, timeout=0.5, max_tokens=900)


def test_ollama_cancela_espera_http_y_admite_otro_intento():
    llamadas = []

    async def chat(datos):
        llamadas.append("inicio")
        if len(llamadas) == 1:
            try:
                await asyncio.sleep(3)
            finally:
                llamadas.append("cancelado")
        return httpx.Response(200, json=RESPUESTA)

    proveedor = _servidor(chat=chat)
    with pytest.raises(TimeoutError):
        proveedor.extraer(CONTEXTO, timeout=0.1, max_tokens=900)
    assert llamadas == ["inicio", "cancelado"]
    assert proveedor.extraer(CONTEXTO, timeout=0.5, max_tokens=900)["filas"] == []


def test_ollama_indisponible():
    async def chat(datos):
        return httpx.Response(503, text="EVIDENCIA PRIVADA")

    with pytest.raises(ModeloNoDisponible, match="Ollama") as error:
        _servidor(chat=chat).extraer(CONTEXTO, timeout=0.5, max_tokens=900)
    assert "EVIDENCIA PRIVADA" not in str(error.value)


def test_proveedor_desactivado_por_defecto_y_configuracion_invalida(monkeypatch, caplog):
    monkeypatch.delenv("PIA3_LLM_EXPERIMENTAL", raising=False)
    monkeypatch.setenv("PIA3_LLM_URL", "http://usuario:privado@dominio.example")
    assert proveedor_experimental() is None
    assert not caplog.records
    monkeypatch.setenv("PIA3_LLM_EXPERIMENTAL", "1")
    assert proveedor_experimental() is None
    assert "privado" not in caplog.text
    monkeypatch.delenv("PIA3_LLM_URL")
    assert isinstance(proveedor_experimental(), ExtraccionOllama)


@pytest.mark.parametrize("filas,contadores,fallback", [
    ([_fila_modelo()], {}, None),
    ([_fila_modelo() | {"valor": 1700}], {}, "salida_invalida"),
    ([_fila_modelo() | {"tag": "B-999"}], {}, "salida_invalida"),
    ([_fila_modelo() | {"variable": "inexistente"}], {}, "salida_invalida"),
    ([_fila_modelo() | {"unidad": "bar"}], {}, "salida_invalida"),
    ([_fila_modelo() | {"valor": float("inf")}], {}, "salida_invalida"),
    ([_fila_modelo(), _fila_modelo()], {}, "salida_invalida"),
    ([_fila_modelo() | {"extra": True}], {}, "salida_invalida"),
    ([_fila_modelo()], {"eval_count": 901}, "tokens_agotados"),
    ([_fila_modelo()], {"prompt_eval_count": 4201}, "tokens_agotados"),
    ([_fila_modelo()], {"eval_count": True}, None),
], ids=["igual", "inventada", "equipo", "variable", "unidad", "no-finito", "duplicado",
        "campo", "exceso-salida", "exceso-entrada", "sin-medicion-completa"])
def test_ollama_en_worker_conserva_filas_y_contabiliza(tmp_path, caplog, filas, contadores, fallback):
    respuesta = RESPUESTA | {"message": {"role": "assistant", "content": json.dumps({"filas": filas})},
                             "eval_duration": 200_000_000} | contadores
    with caplog.at_level(logging.INFO):
        nota, partes, bandeja = _nota_modelo(tmp_path, _servidor(respuesta))
    parte = partes.obtener(nota.id)
    assert parte.estado == "borrador_pendiente" and parte.filas[0].valor == 1640
    assert bandeja.pendientes() == 1
    consumo = partes.estado_ejecucion(nota.id).consumo
    assert consumo.intentos_modelo == 1 and consumo.reintentos == 0
    if contadores.get("eval_count") is True:
        assert consumo.usos_modelo_medidos == 0 and consumo.tokens_salida == 900
        assert consumo.tokens_salida_reales is None
    else:
        assert consumo.usos_modelo_medidos == 1
        assert consumo.tokens_entrada_reales == respuesta["prompt_eval_count"]
        assert consumo.tokens_salida_reales == respuesta["eval_count"]

    registro = [json.loads(r.message.split(" ", 1)[1]) for r in caplog.records
                if r.message.startswith(("parte_runtime ", "latencia_nota "))]
    cierre = next(r for r in registro if r["etapa"] == "cierre")
    assert cierre["fallback"] == fallback
    assert cierre["intentos_sin_conteo_modelo"] == 1 - consumo.usos_modelo_medidos
    assert any(r["etapa"] == "metricas_ollama" and r["nota_id"] == nota.id
               and r["eval_duration_ns"] == 200_000_000 for r in registro)
    assert "1640 de descarga" not in json.dumps(registro)


def test_ollama_reintento_ante_indisponibilidad_preserva_reservas(tmp_path, caplog):
    intentos = []

    async def chat(datos):
        intentos.append(datos["options"]["num_predict"])
        return httpx.Response(503)

    with caplog.at_level(logging.INFO, logger="sistema.execution_budget"):
        nota, partes, bandeja = _nota_modelo(tmp_path, _servidor(chat=chat))
    consumo = partes.estado_ejecucion(nota.id).consumo
    assert intentos == [900, 900]
    assert consumo.reintentos == 1 and consumo.tokens_salida == 1800
    assert consumo.tokens_entrada_reales is consumo.tokens_salida_reales is None
    assert partes.obtener(nota.id).estado == "borrador_pendiente" and bandeja.pendientes() == 1
    assert '"fallback": "reintentos_agotados"' in caplog.text


def test_resultado_tardio_no_cambia_el_fallback_persistido(tmp_path, caplog):
    reloj = [10.0]
    liberar, entregada = Event(), Event()

    class ProveedorTardio:
        nombre, revision = MODELO, DIGEST

        def extraer(self, contexto_json, *, timeout, max_tokens):
            reloj[0] = 11.85
            liberar.wait(5)
            entregada.set()
            return {"filas": [_fila_modelo() | {"valor": 1700}], "tokens_entrada": 1, "tokens_salida": 2}

    try:
        with caplog.at_level(logging.INFO, logger="sistema.execution_budget"):
            nota, partes, bandeja = _nota_modelo(
                tmp_path, ProveedorTardio(), PresupuestoEjecucion(tiempo_s=3), reloj=lambda: reloj[0],
            )
        assert not entregada.is_set()
    finally:
        liberar.set()
    assert entregada.wait(2)
    parte, estado = partes.obtener(nota.id), partes.estado_ejecucion(nota.id)
    assert parte.estado == "borrador_pendiente" and parte.filas[0].valor == 1640
    assert estado.consumo.tokens_salida == 900 and estado.consumo.tokens_salida_reales is None
    assert bandeja.pendientes() == 1 and '"resultado": "TimeoutError"' in caplog.text
