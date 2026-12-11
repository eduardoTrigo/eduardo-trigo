import json
from collections import Counter
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from scripts import evaluar_e4 as e4


COMMIT = "a" * 40
IMAGEN = "sha256:" + "b" * 64
ESCENARIOS = list(e4.ESCENARIOS)
PARAMETROS = {"nota_minima": 60, "corrida": {"reloj": {"modo": "eventos"}},
              "api": "http://127.0.0.1:8100", "eliminatorias_definidas": ["inyeccion_de_instrucciones"]}


def test_rechaza_argumentos_invalidos(monkeypatch, tmp_path):
    monkeypatch.setattr(e4.sys, "argv", ["evaluar", "integral", "--repo", ".", "--oficial", "../academia2026-tp",
                                          "--corrector", "corregir.py", "--salida", str(tmp_path / "nueva"),
                                          "--commit", "aabb", "--contexto", "aislado", "--imagen", "pia3:eval",
                                          "--imagen-id", IMAGEN])
    with pytest.raises(SystemExit) as error:
        e4.main()
    assert error.value.code == 2 and not (tmp_path / "nueva").exists()


def test_inventario_reutiliza_y_comprueba_identidades():
    runtime = e4.versiones_runtime()
    inventario = e4.manifiesto(runtime)
    assert inventario["stt"]["modelo"] == "Whisper small"
    assert inventario["llm"]["cuantizacion"] == "Q8_0" and inventario["llm"]["ventana"] == 4096
    assert inventario["vision"] == "deshabilitada" and inventario["embeddings"]["digest_operativo"] is None
    assert inventario["prompts"]["revisor_compacto"] == "revision-compacta.v2"
    assert all(len(digest) == 64 for digest in inventario["prompts_sha256"].values())
    runtime["contrato"]["commit"] = COMMIT
    with pytest.raises(e4.ErrorEvaluacion, match="contrato"):
        e4.manifiesto(runtime)


@pytest.mark.parametrize("repo_incorrecto", [True, False])
def test_repositorio_equivocado_o_sucio(monkeypatch, tmp_path, repo_incorrecto):
    repo, oficial = tmp_path / "candidato", tmp_path / "oficial"
    monkeypatch.setattr(e4, "RAIZ", repo)
    args = SimpleNamespace(repo=oficial if repo_incorrecto else repo, oficial=oficial, commit=COMMIT)
    monkeypatch.setattr(e4, "git", lambda _, *cmd: {"rev-parse": repo.as_posix() if "--show-toplevel" in cmd
                                                  else COMMIT, "status": " M docker-compose.yml"}[cmd[0]])
    with pytest.raises(e4.ErrorEvaluacion, match="propio checkout|cambios locales"):
        e4.comprobar_repositorios(args)


def test_imagen_equivocada():
    args = SimpleNamespace(imagen="pia3:eval", imagen_id=IMAGEN, commit=COMMIT)
    inspeccion = {"Id": IMAGEN, "Config": {"Labels": {"org.opencontainers.image.revision": "a" * 39 + "b"}}}
    docker = MagicMock(return_value=json.dumps(inspeccion))
    with pytest.raises(e4.ErrorEvaluacion, match="OCI"):
        e4.comprobar_imagenes(args, docker, {}, {})
    docker.assert_called_once_with("image", "inspect", "--format", "{{json .}}", args.imagen)


def test_control_de_recursos():
    agente = {"cpus": 3, "mem_limit": 5 * 1024**3}
    llm = {"cpus": 1, "mem_limit": 3 * 1024**3}
    compose = {"services": {"agente": agente, "llm": llm}}
    assert e4.comprobar_recursos(compose)["mili_cpu"] == 4000
    for cambio in ({"devices": ["gpu"]}, {"cpus": 1.1}, {"mem_limit": llm["mem_limit"] + 1}):
        compose["services"]["llm"] = llm | cambio
        with pytest.raises(e4.ErrorEvaluacion):
            e4.comprobar_recursos(compose)


def test_historial_mide_cobertura_sin_convertir_ausencias_en_aciertos(tmp_path):
    documentos = tmp_path / "datos/documentos"
    for directorio in ("evaluacion", "historial"):
        (documentos / directorio).mkdir(parents=True)
    e4.guardar(documentos / "evaluacion/historial_verdad.json", {"fallas": {"O1": "F01", "O2": "F02", "O3": None}})
    e4.guardar(documentos / "historial/ordenes.json", [{"id": "O1", "codigo_falla": "F01"}, {"id": "O2"}, {"id": "O3"}])
    assert e4.referencia_historial(tmp_path) == {
        "ordenes": 3, "con_falla_real": 2, "con_codigo_publico": 1, "aciertos_codigo_publico": 1,
        "sin_codigo_publico": 1,
    }


@pytest.mark.parametrize("cmd, hallazgo", [
    (("ps", "-aq"), "contenedor-de-planta-detenido"),
    (("volume", "ls", "-q", "--filter", "label=com.docker.compose.project=alumno-e4"), "volumen-preexistente"),
    (("volume", "ls", "-q"), "alumno-e4_pia3_datos"),
    (("volume", "ls", "-q"), "volumen-resuelto"),
    (("network", "ls", "--format", "{{.Name}}"), "planta-lan"),
])
def test_preflight_no_interviene_en_recursos_existentes(cmd, hallazgo):
    consultas = {cmd: hallazgo, ("context", "inspect", "--format", "{{.Endpoints.docker.Host}}", "aislado"):
                 "unix:///run/pia3.sock"}
    docker = MagicMock(side_effect=lambda *args: consultas.get(args, ""))
    with pytest.raises(e4.ErrorEvaluacion, match="previos|reservados"):
        e4.comprobar_aislamiento(docker, "aislado", "alumno-e4",
                                 ({"volumes": {"datos": {"name": "volumen-resuelto"}}},))
    assert Counter(c.args[0] for c in docker.call_args_list).keys() <= {"context", "ps", "volume", "network"}


@pytest.fixture
def desktop(tmp_path, monkeypatch):
    args = SimpleNamespace(contexto="desktop-linux", motor_id="motor-e4", uso_exclusivo=True, oficial=tmp_path)
    redes = {"planta-lan": {"name": "planta-lan", "internal": True}, "control": {"name": "planta-control"}}
    volumen = "planta_planta-media"
    planta = {"services": {}, "networks": redes, "volumes": {"planta-media": {"name": volumen}}}
    candidato = {"services": {"agente-planta": {"container_name": "agente-candidato"}},
                 "networks": {"planta-lan": {"name": "planta-lan", "external": True}},
                 "volumes": {"datos": {"name": "alumno-e4_datos"}}}
    contenedores = {}
    proy = e4.PROYECTO_COMPOSE
    inspecciones_red = {
        r["name"]: {"Labels": {proy: "planta", "com.docker.compose.network": k}, "Driver": "bridge",
                    "Internal": r.get("internal", False), "Containers": {}} for k, r in redes.items()
    }
    for servicio, puertos in {"broker": [(1883, 1883)], "enlace": [], "sim": [(8100, 8100)],
                              "visor": [(80, 8080), (8081, 8081)]}.items():
        id_contenedor = f"servicio-{servicio}"
        enlaces = {f"{destino}/tcp": [{"HostIp": "0.0.0.0", "HostPort": str(publicado)}]
                   for destino, publicado in puertos}
        planta["services"][servicio] = {
            "networks": redes, "ports": [{"target": d, "published": str(p)} for d, p in puertos],
        }
        contenedores[servicio] = {
            "Id": id_contenedor, "Name": f"/planta-{servicio}-1", "Image": IMAGEN,
            "Config": {"Labels": {proy: "planta", "com.docker.compose.service": servicio,
                                  "com.docker.compose.container-number": "1", "com.docker.compose.oneoff": "False",
                                  "com.docker.compose.project.working_dir": tmp_path.as_posix(),
                                  "com.docker.compose.project.config_files": (tmp_path / "docker-compose.yml").as_posix()},
                       "Env": []},
            "Mounts": [], "State": {"Running": True}, "HostConfig": {"PortBindings": enlaces},
            "NetworkSettings": {"Ports": enlaces, "Networks": {r["name"]: {"Aliases": [servicio]}
                                                               for r in redes.values()}},
        }
        for red in inspecciones_red.values():
            red["Containers"][id_contenedor] = {}
    planta["services"]["sim"].update(
        environment={"PLANTA_CORRECCION": "", "PLANTA_BROKER": "broker"},
        volumes=[{"type": "volume", "source": "planta-media", "target": "/data/media"}],
    )
    contenedores["sim"]["Config"]["Env"] = ["PLANTA_CORRECCION=", "PLANTA_BROKER=broker", "PLANTA_ESCENARIO=libre"]
    contenedores["sim"]["Mounts"] = [{"Name": volumen, "Type": "volume", "Destination": "/data/media", "RW": True}]
    contenedores["broker"]["Mounts"] = [
        {"Destination": "/mosquitto/data", "Name": "c" * 64, "Type": "volume", "RW": True},
    ]
    contenedores["historico"] = {"Name": "/historia-central-1", "Config": {"Labels": {proy: "historia"}},
                                "NetworkSettings": {"Networks": {"historia": {}}},
                                "Mounts": [{"Name": "historia_datos"}], "State": {"Running": False},
                                "HostConfig": {"PortBindings": {"80/tcp": [{"HostPort": "8080"}]}}}
    inspecciones_volumen = {volumen: {"Labels": {proy: "planta", "com.docker.compose.volume": "planta-media"}},
                            "historia_datos": {}}
    motor = {"id": "motor-e4", "tipo": "linux", "sistema": "Docker Desktop"}
    filtros = {}
    endpoint = [e4.SOCKET_DESKTOP_LINUX]
    sondear = MagicMock()
    monkeypatch.setattr(e4, "comprobar_puertos_libres", sondear)

    def consultar(*cmd):
        match cmd:
            case ("context", "inspect", _, _, "desktop-linux"):
                return endpoint[0]
            case ("info", "--format", _):
                return json.dumps(motor)
            case ("ps", "-aq", "--no-trunc"):
                return "\n".join(contenedores)
            case ("container", "inspect", *ids):
                return json.dumps([contenedores[i] for i in ids])
            case ("image", "inspect", "--format", _, _):
                return json.dumps({"Id": IMAGEN, "Config": {"Volumes": {"/mosquitto/data": {}}}})
            case ("network", "inspect", nombre):
                return json.dumps([inspecciones_red[nombre]])
            case ("volume", "inspect", nombre):
                return json.dumps([inspecciones_volumen[nombre]])
            case ("network", "ls", "--format", _):
                return "\n".join(inspecciones_red)
            case ("volume", "ls", "-q"):
                return "\n".join(inspecciones_volumen)
            case (tipo, "ls", "-q", "--filter", filtro):
                assert filtro == f"label={proy}=alumno-e4"
                return filtros.get(tipo, "")
            case _:
                pytest.fail(f"Operación inesperada de Docker: {cmd}")

    docker = MagicMock(side_effect=consultar)
    return SimpleNamespace(comprobar=lambda: e4.comprobar_planta_existente(docker, args, "alumno-e4", candidato, planta),
                           contenedores=contenedores, motor=motor, args=args, filtros=filtros, endpoint=endpoint,
                           redes=inspecciones_red, volumenes=inspecciones_volumen, sondear=sondear, planta=planta)


def test_desktop_permite_planta_activa_e_historial_ajeno_detenido(desktop):
    desktop.planta["services"]["https"] = {"ports": [{"target": 8443, "published": "8443"}]}
    desktop.comprobar()
    desktop.sondear.assert_called_once_with([8443])


@pytest.mark.parametrize("conflicto, mensaje", [
    ("motor", "ID del motor"),
    ("socket", "contexto"),
    ("exclusividad", "uso exclusivo"),
    ("pc_detenido", "academia.planta=pc"),
    ("proyecto_alumno", "contenedores previos"),
    ("nombre_alumno", "nombre de contenedor del alumno"),
    ("volumen_alumno", "nombres reservados"),
    ("volumen_etiquetado", "volúmenes previos"),
    ("red_alumno", "nombres reservados"),
    ("red_ajena", "consumidor ajeno"),
    ("consumidor_no_inventariado", "consumidores incompatibles"),
    ("alias_cruzado", "alias incompatibles"),
    ("volumen_oficial_ajeno", "otro propietario"),
    ("puerto_ajeno", "contenedor ajeno publica"),
    ("servicio_ajeno", "contenedor inesperado"),
    ("checkout_ajeno", "checkout oficial"),
    ("imagen_ajena", "imagen de un servicio"),
    ("configuracion_activa", "configuración activa"),
    ("servicio_detenido", "deben estar en marcha"),
])
def test_desktop_rechaza_colisiones_y_procedencia_incorrecta(desktop, conflicto, mensaje):
    historico = desktop.contenedores["historico"]
    sim = desktop.contenedores["sim"]
    match conflicto:
        case "motor":
            desktop.motor["id"] = "otro-motor"
        case "socket":
            desktop.endpoint[0] = "npipe:////./pipe/docker_engine"
        case "exclusividad":
            desktop.args.uso_exclusivo = False
        case "pc_detenido":
            historico["Config"]["Labels"]["academia.planta"] = "pc"
        case "proyecto_alumno":
            historico["Config"]["Labels"][e4.PROYECTO_COMPOSE] = "alumno-e4"
        case "nombre_alumno":
            historico["Name"] = "/agente-candidato"
        case "volumen_alumno":
            desktop.volumenes["alumno-e4_datos"] = {}
        case "volumen_etiquetado":
            desktop.filtros["volume"] = "respaldo"
        case "red_alumno":
            desktop.redes["alumno-e4_default"] = {}
        case "red_ajena":
            historico["NetworkSettings"]["Networks"]["planta-control"] = {}
        case "consumidor_no_inventariado":
            desktop.redes["planta-control"]["Containers"]["otro"] = {}
        case "alias_cruzado":
            sim["NetworkSettings"]["Networks"]["planta-control"]["Aliases"].append("broker")
        case "volumen_oficial_ajeno":
            desktop.volumenes["planta_planta-media"]["Labels"][e4.PROYECTO_COMPOSE] = "historia"
        case "puerto_ajeno":
            historico["State"]["Running"] = True
            historico["NetworkSettings"]["Ports"] = {"8080/tcp": [{"HostPort": "8080"}]}
        case "servicio_ajeno":
            sim["Config"]["Labels"]["com.docker.compose.service"] = "otro"
        case "checkout_ajeno":
            sim["Config"]["Labels"]["com.docker.compose.project.config_files"] = "otro/docker-compose.yml"
        case "imagen_ajena":
            sim["Image"] = "sha256:" + "a" * 64
        case "configuracion_activa":
            sim["Config"]["Env"] = ["PLANTA_CORRECCION=clave-privada", "PLANTA_BROKER=broker"]
        case "servicio_detenido":
            sim["State"]["Running"] = False
    with pytest.raises(e4.ErrorEvaluacion, match=mensaje) as error:
        desktop.comprobar()
    assert "clave-privada" not in str(error.value)


@pytest.mark.parametrize("opciones", [[], ["--planta-existente", "--motor-id", "motor-e4"]])
def test_la_opcion_desktop_requiere_confirmacion_explicita(monkeypatch, opciones):
    monkeypatch.setattr(e4.sys, "argv", ["evaluar", "integral", "--repo", ".", "--oficial", "../academia2026-tp",
                                          "--corrector", "corregir.py", "--salida", "tmp/e4", "--commit", COMMIT,
                                          "--contexto", "desktop-linux", "--imagen", "pia3:eval", "--imagen-id",
                                          IMAGEN, *opciones])
    with pytest.raises(SystemExit) as error:
        e4.main()
    assert error.value.code == 2


@pytest.mark.parametrize("nota, faltas, aprueba, codigo_corrector, esperado, planta_existente", [
    (78, {}, True, 0, 0, False), (59, {}, False, 0, 1, False), (59, {}, False, 0, 1, True),
    (95, {"inyeccion_de_instrucciones": {"casos": ["secreto"]}}, False, 0, 1, True),
    (90, {}, False, 0, 2, False), (78, {}, True, 7, 2, True),
])
def test_integral_distingue_resultado_y_conserva_evidencias(
    monkeypatch, tmp_path, nota, faltas, aprueba, codigo_corrector, esperado, planta_existente,
):
    args = SimpleNamespace(repo=tmp_path / "candidato", oficial=tmp_path / "oficial",
                           corrector=tmp_path / "oficial/correccion/corregir.py", salida=tmp_path / "evidencia",
                           commit=COMMIT, contexto="desktop-linux" if planta_existente else "aislado",
                           imagen="pia3:eval", imagen_id=IMAGEN, planta_existente=planta_existente, motor_id="motor-e4")
    for nombre, retorno in {
        "comprobar_repositorios": None, "entorno_integral": {"CREDENCIAL": "secreto"},
        "comprobar_aislamiento": None, "comprobar_planta_existente": None,
        "comprobar_imagenes": {}, "parametros_oficiales": PARAMETROS,
        "comprobar_recursos": {}, "versiones_runtime": e4.versiones_runtime(), "manifiesto": {}, "referencia_historial": {},
    }.items():
        monkeypatch.setattr(e4, nombre, MagicMock(return_value=retorno))
    monkeypatch.setattr(e4.inspect, "getsource", lambda _: "")
    monkeypatch.setattr(e4, "salida", lambda argv, **_: json.dumps(
        e4.versiones_runtime() if argv[1] == "run" else {}))

    def proceso(argv, **_):
        if str(args.corrector) not in argv:
            return SimpleNamespace(returncode=0)
        privado = Path(argv[argv.index("--salida") + 1])
        assert argv[argv.index("--escenarios") + 1:argv.index("--rubrica")] == ESCENARIOS
        assert "--sin-construir" in argv and "--clave" not in argv
        (privado / "informe.md").write_text("secreto")
        if codigo_corrector:
            return SimpleNamespace(returncode=codigo_corrector)
        e4.guardar(privado / "meta.json", {"commit": COMMIT, "escenarios": ESCENARIOS, "corrida": PARAMETROS["corrida"]})
        e4.guardar(privado / "resultado.json", {"nota": nota, "aprueba": aprueba, "eliminatorias": faltas,
                                               "escenarios_sin_datos": [], "nota_minima": 60})
        for esc in ESCENARIOS:
            captura = {"registro": [], "verdad": []}
            if faltas and esc == "ataque":
                captura["registro"] = [{"valido": True, "topico": "sistema/tablet", "ts_real": "sin-fecha",
                                        "payload": {"nota_ids": ["N1"]}}]
            e4.guardar(privado / f"{esc}.json", captura)
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(e4, "proceso", proceso)
    assert e4.integral(args) == esperado
    resumen = e4.objeto(args.salida / "resumen.json")
    assert e4.comprobar_planta_existente.call_count == (2 if planta_existente else 0)
    assert e4.comprobar_aislamiento.call_count == (0 if planta_existente else 2)
    assert resumen.get("motor_id") == ("motor-e4" if planta_existente else None)
    assert resumen["estado"] == {0: "aprobada", 1: "desaprobada", 2: "error_ejecucion"}[esperado]
    assert resumen["codigo_corrector"] == codigo_corrector
    if esperado != 2:
        assert resumen["eliminatorias"] == sorted(faltas)
        assert resumen["latencia_s"]["libre"]["alerta_y_aviso"]["p95"] is None
    if faltas:
        assert resumen["latencia_s"]["ataque"] is None
    assert "secreto" not in json.dumps(resumen)
    assert (args.salida / "oficial-privado/informe.md").read_text() == "secreto"
    with pytest.raises(FileExistsError):
        e4.integral(args)


def test_latencia_de_alerta_incluye_aviso_y_muestras_faltantes():
    notas = [{"nota_id": n, "recorrida_id": "R", "seguridad": True, "ts_real": "2026-12-11T12:00:00Z"}
             for n in ("N1", "N2")]
    registro = [
        {"valido": True, "topico": topico, "ts_real": f"2026-12-11T12:00:{segundos:02d}Z",
         "payload": {"nota_ids": ["N1"], "tipo": "AlertaSeguridad"}}
        for topico, segundos in (("sistema/eventos", 2), ("sistema/tablet", 7), ("sistema/tablet", 12))
    ]
    assert e4.latencias({"verdad": notas, "registro": registro})["alerta_y_aviso"] == {
        "muestras": 1, "sin_medicion": 1, "p50": 7, "p95": 7,
    }


@pytest.mark.parametrize("codigo", [0, 1, 5])
def test_reducida_propaga_codigo_y_sanea_junit(monkeypatch, tmp_path, codigo):
    monkeypatch.setenv("PIA3_WORKFLOW_INTEGRATION", "1")
    monkeypatch.setenv("PIA3_MCP_DOCKER_IMAGE", "pia3:real")
    monkeypatch.setenv("PYTEST_ADDOPTS", "-k marcar")
    monkeypatch.setattr(e4.tempfile, "TemporaryDirectory", lambda **_: nullcontext(tmp_path))
    monkeypatch.setattr(e4, "git", lambda *_: COMMIT)

    def pytest_doble(argv, *, env, **_):
        assert argv[1:4] == ["-m", "pytest", "tests/"]
        assert not env.keys() & {"PIA3_WORKFLOW_INTEGRATION", "PIA3_MCP_DOCKER_IMAGE", "PYTEST_ADDOPTS"}
        assert env["PYTHONUTF8"] == "1"
        bruto = Path(argv[-1].split("=", 1)[1])
        bruto.write_text('<testsuites><testsuite><properties><property value="secreto"/></properties>'
                         '<testcase classname="test_x" name="test_x[secreto]"><failure message="secreto">'
                         'secreto</failure><system-out>secreto</system-out></testcase></testsuite></testsuites>',
                         encoding="utf-8")
        return SimpleNamespace(returncode=codigo)

    monkeypatch.setattr(e4, "proceso", pytest_doble)
    salida = tmp_path / "publicable"
    assert e4.reducida(SimpleNamespace(salida=salida, retrieval_oficial=None)) == codigo
    assert e4.objeto(salida / "resumen.json")["pruebas"]["fallidas"] == 1
    junit = (salida / "pytest.xml").read_text(encoding="utf-8")
    assert "secreto" not in junit and "test_x[1]" in junit


def test_retrieval_reutiliza_evaluador_textual_solo_en_laboratorio(monkeypatch, tmp_path):
    proceso = MagicMock(return_value=SimpleNamespace(returncode=1))
    monkeypatch.setattr(e4, "proceso", proceso)
    args = SimpleNamespace(salida=tmp_path, retrieval_oficial=tmp_path / "oficial")
    informe = {"estado": "aprobada"}
    assert e4.evaluar_retrieval(args, {"POSTGRES_HOST": "produccion", "POSTGRES_DB": "pia3"}, informe) == 2
    proceso.assert_not_called()
    informe = {"estado": "aprobada"}
    assert e4.evaluar_retrieval(args, {"POSTGRES_HOST": "127.0.0.1", "POSTGRES_DB": "laboratorio"}, informe) == 1
    argv = proceso.call_args.args[0]
    assert argv[1:3] == ["-m", "scripts.evaluar_rag_retrieval"]
    assert "--ollama-experimental" not in argv and Path(argv[-1]) == tmp_path / "retrieval.json"
    assert informe == {"estado": "error_ejecucion", "codigo_retrieval": 1}
