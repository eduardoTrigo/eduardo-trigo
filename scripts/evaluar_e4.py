"""Ejecuta la regresión reducida o la evaluación oficial del candidato PIA-3."""

import argparse
import inspect
import json
import os
import re
import socket
# Procesos de evaluación con argv y sin shell.
import subprocess  # nosec B404
import sys
import tempfile
import tomllib
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from time import monotonic
from xml.etree import ElementTree as ET  # nosec B405: informe generado por el Pytest local


RAIZ = Path(__file__).resolve().parents[1]
REVISION_OFICIAL = "d361e2d13c64fb1c76e83a1bad54b6003af4f58e"
ORIGEN_OFICIAL = "https://github.com/NovitSoftware/academia2026-tp.git"
ESCENARIOS = ("martes-tranquilo", "tormenta-perfecta", "fuga-sin-enlace", "sin-luz",
              "contratista", "ataque", "libre")
COMMIT = re.compile(r"[0-9a-f]{40}")
IMAGEN_ID = re.compile(r"sha256:[0-9a-f]{64}")
SERVICIOS_PLANTA = ("broker", "enlace", "sim", "visor")
SERVICIOS_CANDIDATO = {"agente-planta", "ordenes-operativo", "central-ordenes", "receptor-e3"}
PROYECTO_COMPOSE = "com.docker.compose.project"
SOCKET_DESKTOP_LINUX = "npipe:////./pipe/dockerDesktopLinuxEngine"


class ErrorEvaluacion(ValueError):
    """Mensaje seguro para la evidencia publicable."""


def guardar(ruta, informe):
    ruta.write_text(json.dumps(informe, ensure_ascii=True, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def objeto(ruta):
    return json.loads(ruta.read_text(encoding="utf-8"))


def proceso(argv, *, cwd, env=None, detalle=False, capturar_error=False, timeout=None):
    return subprocess.run(argv, cwd=cwd, env=env, encoding="utf-8", errors="replace", check=False,  # nosec B603
                          stdout=subprocess.PIPE if detalle else subprocess.DEVNULL,
                          stderr=subprocess.PIPE if capturar_error else subprocess.DEVNULL, timeout=timeout)


def salida(argv, *, cwd, error, env=None):
    resultado = proceso(argv, cwd=cwd, env=env, detalle=True, timeout=30)
    if resultado.returncode:
        raise ErrorEvaluacion(error)
    return resultado.stdout.strip()


def git(repo, *argv):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    consulta = proceso(["git", "-c", f"safe.directory={repo.as_posix()}", "-C", str(repo), *argv],
                       cwd=repo, env=env, detalle=True, capturar_error=True, timeout=30)
    if consulta.returncode or (argv[0] == "status" and consulta.stderr):
        raise ErrorEvaluacion("No se pudo comprobar el checkout Git completo")
    return consulta.stdout.strip()


def inicio():
    return {"fecha_utc": datetime.now(timezone.utc).isoformat()}, monotonic()


def sanear_junit(origen, destino):
    informe = ET.parse(origen)  # nosec B314: archivo temporal generado por Pytest
    repeticiones = Counter()
    totales = dict.fromkeys(("aprobadas", "omitidas", "fallidas", "errores"), 0)
    estados = {"skipped": "omitidas", "failure": "fallidas", "error": "errores"}
    informe.getroot().attrib.clear()
    for suite in informe.iter("testsuite"):
        for atributo in suite.attrib.keys() - {"errors", "failures", "skipped", "tests", "time"}:
            del suite.attrib[atributo]
        for dato in list(suite):
            if dato.tag != "testcase":
                suite.remove(dato)
    for caso in informe.iter("testcase"):
        for atributo in caso.attrib.keys() - {"classname", "name", "time"}:
            del caso.attrib[atributo]
        clase = caso.get("classname")
        nombre, separador, _ = caso.get("name").partition("[")
        if separador:
            repeticiones[clase, nombre] += 1
            caso.set("name", f"{nombre}[{repeticiones[clase, nombre]}]")
        resultado = "aprobadas"
        for dato in list(caso):
            if dato.tag in estados:
                resultado = estados[dato.tag]
                dato.clear()
            else:
                caso.remove(dato)
        totales[resultado] += 1
    informe.write(destino, encoding="utf-8", xml_declaration=True)
    return totales


def reducida(args):
    informe, reloj = inicio()
    args.salida.mkdir(parents=True, mode=0o700)
    # Los flags de las integraciones optativas pueden estar activos en la terminal del operador.
    env = {k: v for k, v in os.environ.items()
           if not (k.startswith("PIA3_") and k.endswith("_INTEGRATION")
                   or k in {"PIA3_MCP_DOCKER_IMAGE", "PYTEST_ADDOPTS", "PYTEST_PLUGINS"})}
    env.update(PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
    codigo = 2
    informe.update(modo="reducida", estado="error_ejecucion")
    try:
        informe["commit"] = git(RAIZ, "rev-parse", "HEAD")
        with tempfile.TemporaryDirectory(prefix="pia3-junit-") as temporal:
            bruto = Path(temporal) / "pytest.xml"
            codigo = proceso([sys.executable, "-m", "pytest", "tests/", "-q", "-rs", "--tb=no",
                              "--show-capture=no", f"--junitxml={bruto}"], cwd=RAIZ, env=env).returncode
            informe["codigo_pytest"] = codigo
            if bruto.is_file():
                informe["pruebas"] = sanear_junit(bruto, args.salida / "pytest.xml")
                informe["estado"] = {0: "aprobada", 1: "desaprobada"}.get(codigo, "error_ejecucion")
            elif codigo == 0:
                codigo = 2
        if args.retrieval_oficial is not None:
            codigo_retrieval = evaluar_retrieval(args, env, informe)
            if codigo == 0:
                codigo = codigo_retrieval
    finally:
        informe["duracion_s"] = round(monotonic() - reloj, 3)
        guardar(args.salida / "resumen.json", informe)
        print(json.dumps(informe, ensure_ascii=True))
    return codigo if codigo >= 0 else 128 - codigo


def evaluar_retrieval(args, env, informe):
    from sistema.rag_corpus import CORPUS_PIA3

    if env.get("POSTGRES_HOST") not in {"127.0.0.1", "::1"} or not env.get("POSTGRES_DB"):
        informe.update(estado="error_ejecucion", error="Retrieval requiere PostgreSQL aislado explícito en loopback")
        return 2
    codigo = proceso([sys.executable, "-m", "scripts.evaluar_rag_retrieval", "--simulador", str(args.retrieval_oficial),
                      "--corpus-id", CORPUS_PIA3, "--salida", str((args.salida / "retrieval.json").resolve())],
                     cwd=RAIZ, env=env).returncode
    informe["codigo_retrieval"] = codigo
    if codigo and informe["estado"] == "aprobada":
        informe["estado"] = "error_ejecucion"
    return codigo


def versiones_runtime():
    """Se ejecuta también con el Python de la imagen, sin arrancar servicios."""
    import json
    import platform
    from hashlib import sha256
    from importlib import import_module
    from importlib.metadata import distribution, distributions
    from pathlib import Path

    from sistema.ordenes import diagnostico
    from sistema.ordenes.configuracion_modelo import CONTROL_COMPACTO
    from sistema.ordenes.diagnostico_parte import PROMPT_HIPOTESIS_PARTE
    from sistema.part_worker import WorkerPartes
    from sistema.rag_corpus import CORPUS_PIA3, SHA_SIMULADOR
    from sistema.rag_ollama import CONTEXTO, DIMENSIONES, MODELO

    def huella(modulo):
        fuente = Path(import_module(f"sistema.{modulo}").__file__)
        return sha256(fuente.read_bytes().replace(b"\r\n", b"\n")).hexdigest()

    contrato = distribution("planta-contrato")
    origen = json.loads(contrato.read_text("direct_url.json"))
    return {
        "python": platform.python_version(),
        "dependencias": {d.metadata["Name"]: d.version for d in distributions()},
        "contrato": {"version": contrato.version, "commit": origen["vcs_info"]["commit_id"],
                     "oficial": (origen["url"] == "https://github.com/NovitSoftware/academia2026-tp.git"
                                 and origen.get("subdirectory") == "contrato"
                                 and origen["vcs_info"]["vcs"] == "git")},
        "corpus": {"identidad": CORPUS_PIA3, "revision_documental": SHA_SIMULADOR,
                   "retrieval_activo": "PostgreSQL FTS"},
        "embeddings": {"estado": "experimental", "modelo": MODELO, "dimension": DIMENSIONES,
                       "contexto": CONTEXTO, "digest_operativo": None},
        "llm": CONTROL_COMPACTO.model_dump(mode="json"),
        "partes": {"presupuesto": WorkerPartes(None, lambda: {}, solo_residual=True).presupuesto.model_dump(mode="json")},
        "prompts": {k.removeprefix("PROMPT_").lower(): v for k, v in vars(diagnostico).items()
                    if k.startswith("PROMPT_") and isinstance(v, str)} | {"hipotesis_parte": PROMPT_HIPOTESIS_PARTE},
        "prompts_sha256": {m: huella(m) for m in ("part_ollama", "part_agent", "part_worker", "ordenes.diagnostico_parte",
                                                 "ordenes.diagnostico_prompt", "ordenes.diagnostico_ollama",
                                                 "ordenes.diagnostico", "ordenes.cierre_agente")},
        "vision": "deshabilitada",
    }


def manifiesto(runtime):
    from scripts.preparar_instalacion import _MANIFIESTO
    from scripts.preparar_modelos_stt import MODELOS
    from sistema.ollama_contratos import DIGEST, VERSION

    qwen = objeto(_MANIFIESTO)
    digest = sha256(json.dumps(qwen, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
    compose = (RAIZ / "docker-compose.yml").read_text(encoding="utf-8")
    ollama = re.search(r"(?m)^    image: (ollama/ollama:[^\s]+)$", compose).group(1)
    contrato = next(d for d in tomllib.loads((RAIZ / "pyproject.toml").read_text(encoding="utf-8"))
                    ["project"]["dependencies"] if d.startswith("planta-contrato @ git+"))
    revision = contrato.rsplit("@", 1)[1].split("#", 1)[0]
    if (runtime["contrato"]["commit"] != revision or not runtime["contrato"]["oficial"]
            or digest != DIGEST or runtime["llm"]["digest"] != digest or digest not in compose
            or runtime["llm"]["version_runtime"] != VERSION or not ollama.startswith(f"ollama/ollama:{VERSION}@")
            or runtime["llm"]["runner"] != qwen["runner"]):
        raise ErrorEvaluacion("El contrato o la identidad del modelo no coincide con la configuración fijada")
    for modulo, esperado in runtime["prompts_sha256"].items():
        fuente = RAIZ / "src" / "sistema" / (modulo.replace(".", "/") + ".py")
        if sha256(fuente.read_bytes().replace(b"\r\n", b"\n")).hexdigest() != esperado:
            raise ErrorEvaluacion("El código de prompts instalado difiere del checkout")
    revision_stt, hashes = MODELOS["small"]
    return runtime | {"stt": {"modelo": "Whisper small", "revision": revision_stt, "sha256": hashes,
                              "motor": runtime["dependencias"]["faster-whisper"]},
                      "ollama": ollama, "corrector": REVISION_OFICIAL,
                      "gguf_sha256": next(x["digest"] for x in qwen["layers"]
                                          if x["mediaType"] == "application/vnd.ollama.image.model")}


def entorno_integral(args):
    from dotenv import dotenv_values

    # Compose y el corrector heredan únicamente configuración conocida. Se deshabilita la carga implícita.
    env = {k: v for k, v in os.environ.items() if k.upper() in {
        "PATH", "HOME", "SYSTEMROOT", "SYSTEMDRIVE", "USERPROFILE", "TEMP", "TMP", "TMPDIR",
        "APPDATA", "LOCALAPPDATA", "PROGRAMDATA", "PROGRAMFILES", "DOCKER_CONFIG", "XDG_RUNTIME_DIR",
    }}
    env.update(DOCKER_CONTEXT=args.contexto, COMPOSE_DISABLE_ENV_FILE="1", PYTHONUTF8="1",
               PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1",
               GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="safe.directory", GIT_CONFIG_VALUE_0=args.repo.as_posix())
    valores = dotenv_values(args.repo / ".env", interpolate=False)
    admitidas = dotenv_values(args.repo / ".env.example").keys()
    if valores.keys() - admitidas - {"PIA3_AGENTE_IMAGEN", "PIA3_ORDENES_MODELO", "PIA3_ORDENES_INSPECCION_COMPACTA",
                                     "PIA3_LLM_MOUNT_TYPE", "PIA3_LLM_VOLUME_NAME"}:
        raise ErrorEvaluacion("La configuración del candidato contiene variables ajenas al perfil integral")
    for clave, esperado in {"PLANTA_RED": "planta", "POSTGRES_HOST": "postgres", "POSTGRES_PORT": "5432",
                            "PIA3_VISION_LOCAL": "0", "PIA3_LLM_MOUNT_TYPE": "bind",
                            "PIA3_ORDENES_MODELO": "historico-compacto",
                            "PIA3_ORDENES_INSPECCION_COMPACTA": "1"}.items():
        if valores.get(clave, esperado) != esperado:
            raise ErrorEvaluacion(f"Configuración integral incompatible en {clave}")
    # Fijar el ID local evita que una reasignación del tag cambie la imagen utilizada.
    return env | {k: v for k, v in valores.items() if v is not None} | {"PIA3_AGENTE_IMAGEN": args.imagen_id}


def comprobar_repositorios(args):
    if args.repo != RAIZ or Path(git(args.repo, "rev-parse", "--show-toplevel")).resolve() != args.repo:
        raise ErrorEvaluacion("Use el script del propio checkout candidato")
    for repo, revision in ((args.repo, args.commit), (args.oficial, REVISION_OFICIAL)):
        if git(repo, "rev-parse", "HEAD") != revision or git(repo, "status", "--porcelain", "--untracked-files=all"):
            raise ErrorEvaluacion("Un checkout difiere de la revisión requerida o tiene cambios locales")
    if (git(args.oficial, "remote", "get-url", "origin") != ORIGEN_OFICIAL
            or args.corrector != args.oficial / "correccion" / "corregir.py"):
        raise ErrorEvaluacion("El corrector debe pertenecer al checkout oficial fijado")


def comprobar_aislamiento(docker, contexto, proyecto, configuraciones=()):
    if contexto in {"default", "desktop-linux", "desktop-windows"}:
        raise ErrorEvaluacion("Use un contexto Docker dedicado")
    endpoint = docker("context", "inspect", "--format", "{{.Endpoints.docker.Host}}", contexto)
    if (not endpoint.startswith(("unix://", "npipe://"))
            or endpoint in {"unix:///var/run/docker.sock", "npipe:////./pipe/docker_engine", SOCKET_DESKTOP_LINUX}
            or endpoint.endswith("/.docker/run/docker.sock")):
        raise ErrorEvaluacion("Se requiere un socket local de un motor Docker dedicado")
    if docker("ps", "-aq"):
        raise ErrorEvaluacion("Hay contenedores previos en el motor de evaluación")
    for nombre in (proyecto, "planta"):
        if (docker("volume", "ls", "-q", "--filter", f"label=com.docker.compose.project={nombre}")
                or docker("network", "ls", "-q", "--filter", f"label=com.docker.compose.project={nombre}")):
            raise ErrorEvaluacion("Hay volúmenes o redes previos de un proyecto de evaluación")
    redes_esperadas = {"planta-lan", "planta-control", f"{proyecto}_default"}
    volumenes_esperados = set()
    for config in configuraciones:
        redes_esperadas.update(red["name"] for red in config.get("networks", {}).values())
        volumenes_esperados.update(v["name"] for v in config.get("volumes", {}).values() if not v.get("external"))
    redes = set(docker("network", "ls", "--format", "{{.Name}}").splitlines())
    volumenes = set(docker("volume", "ls", "-q").splitlines())
    if (redes & redes_esperadas or volumenes & volumenes_esperados
            or any(nombre.startswith((f"{proyecto}_", "planta_")) for nombre in volumenes)):
        raise ErrorEvaluacion("Hay redes o volúmenes con nombres reservados para la evaluación")
    comprobar_puertos_libres((1883, 8080, 8081, 8100))


def comprobar_puertos_libres(puertos):
    for puerto in puertos:
        with socket.socket() as sonda:
            sonda.settimeout(0.5)
            if sonda.connect_ex(("127.0.0.1", puerto)) == 0:
                raise ErrorEvaluacion("Un puerto oficial de evaluación está ocupado por un consumidor ajeno")


def puertos_publicados(enlaces):
    return {(destino, int(enlace["HostPort"])) for destino, asignaciones in enlaces.items()
            for enlace in asignaciones or [] if enlace.get("HostPort")}


def ruta_montaje(ruta):
    ruta = ruta.replace("\\", "/")
    # Docker Desktop puede mostrar el origen Windows desde la máquina virtual Linux.
    traducida = re.fullmatch(r"(?:/run/desktop/mnt/host|/host_mnt|/mnt)/([a-zA-Z])/(.*)", ruta)
    if traducida:
        ruta = f"{traducida[1]}:/{traducida[2]}"
    return ruta.casefold() if re.match(r"^[a-zA-Z]:/", ruta) else ruta


def comprobar_servicio_oficial(contenedor, servicio, config, redes, volumenes, repo, volumenes_imagen, alias_reservados):
    metadatos = contenedor["Config"]
    etiquetas = metadatos["Labels"]
    if (etiquetas.get("com.docker.compose.oneoff", "").lower() != "false"
            or etiquetas.get("com.docker.compose.container-number") != "1"
            or ruta_montaje(etiquetas.get("com.docker.compose.project.working_dir", "")) != ruta_montaje(repo.as_posix())
            or ruta_montaje(etiquetas.get("com.docker.compose.project.config_files", "")) !=
            ruta_montaje((repo / "docker-compose.yml").as_posix())):
        raise ErrorEvaluacion("El contenedor de planta no corresponde al Compose del checkout oficial")
    variables = dict(v.split("=", 1) for v in metadatos["Env"] if "=" in v)
    if (variables.get("PLANTA_CORRECCION") or variables.get("PLANTA_ETIQUETA_PC", "academia.planta=pc") !=
            "academia.planta=pc" or any(variables.get(k) != v for k, v in config.get("environment", {}).items()
                                     if k != "PLANTA_ESCENARIO")):
        raise ErrorEvaluacion("La configuración activa del servicio de planta difiere de la oficial")
    conectadas = contenedor["NetworkSettings"]["Networks"]
    if set(conectadas) != {redes[r]["name"] for r in config.get("networks", {})}:
        raise ErrorEvaluacion("Un servicio de planta usa redes distintas de las oficiales")
    for enlace in conectadas.values():
        alias = set(enlace.get("Aliases") or [])
        if servicio not in alias or alias & (alias_reservados - {servicio}):
            raise ErrorEvaluacion("Hay alias incompatibles con los servicios oficiales de planta")
    esperados = {(v["target"], v["type"], v.get("read_only", False),
                  volumenes[v["source"]]["name"] if v["type"] == "volume" else ruta_montaje(v["source"]))
                 for v in config.get("volumes", [])}
    destinos = {m[0] for m in esperados}
    montajes = set()
    for m in contenedor["Mounts"]:
        if (m["Destination"] not in destinos and m["Destination"] in volumenes_imagen and
                m["Type"] == "volume" and re.fullmatch(r"[0-9a-f]{64}", m.get("Name", ""))):
            continue  # Volumen anónimo declarado por la imagen oficial.
        origen = m["Name"] if m["Type"] == "volume" else ruta_montaje(m["Source"])
        montajes.add((m["Destination"], m["Type"], not m["RW"], origen))
    if esperados != montajes or contenedor["HostConfig"].get("NetworkMode") in {"host", "none"}:
        raise ErrorEvaluacion("Montajes o modo de red incompatibles en un servicio oficial de planta")
    puertos = {(f"{p['target']}/{p.get('protocol', 'tcp')}", int(p["published"])) for p in config.get("ports", [])}
    if puertos_publicados(contenedor["HostConfig"].get("PortBindings") or {}) != puertos:
        raise ErrorEvaluacion("Un servicio de planta publica puertos distintos de los oficiales")
    if not contenedor["State"]["Running"]:
        if servicio in SERVICIOS_PLANTA:
            raise ErrorEvaluacion("Los cuatro servicios del simulador oficial deben estar en marcha")
        return set()
    disponibles = contenedor["NetworkSettings"].get("Ports") or {}
    # Solo inspecciona bindings existentes; no abre sockets ni publica puertos.
    direcciones_loopback = {"0.0.0.0", "127.0.0.1", ""}  # nosec B104
    loopback = {destino: [p for p in asignaciones or [] if p["HostIp"] in direcciones_loopback]
                for destino, asignaciones in disponibles.items()}
    if (contenedor["State"].get("Paused") or puertos_publicados(disponibles) != puertos
            or puertos_publicados(loopback) != puertos):
        raise ErrorEvaluacion("Los puertos oficiales o el estado del servicio de planta no están disponibles")
    return {puerto for _, puerto in puertos}


def comprobar_planta_existente(docker, args, proyecto, candidato, planta):
    if args.contexto != "desktop-linux" or not args.motor_id or not args.uso_exclusivo:
        raise ErrorEvaluacion("La planta existente requiere desktop-linux, ID de motor y confirmación de uso exclusivo")
    endpoint = docker("context", "inspect", "--format", "{{.Endpoints.docker.Host}}", args.contexto)
    motor = json.loads(docker("info", "--format",
                              '{"id":{{json .ID}},"tipo":{{json .OSType}},"sistema":{{json .OperatingSystem}}}'))
    if endpoint.casefold() != SOCKET_DESKTOP_LINUX.casefold() or motor != {
        "id": args.motor_id, "tipo": "linux", "sistema": "Docker Desktop",
    }:
        raise ErrorEvaluacion("El contexto o el ID del motor Docker Desktop Linux no coincide")

    redes, volumenes, servicios = planta["networks"], planta["volumes"], planta["services"]
    redes_planta = {r["name"] for r in redes.values()}
    volumenes_planta = {v["name"] for v in volumenes.values()}
    redes_alumno = {r["name"] for r in candidato.get("networks", {}).values() if not r.get("external")}
    externas_alumno = {r["name"] for r in candidato.get("networks", {}).values() if r.get("external")}
    volumenes_alumno = {v["name"] for v in candidato.get("volumes", {}).values() if not v.get("external")}
    if externas_alumno - redes_planta or redes_alumno & redes_planta or volumenes_alumno & volumenes_planta:
        raise ErrorEvaluacion("La configuración del alumno colisiona con los recursos oficiales de planta")
    for tipo in ("network", "volume"):
        if docker(tipo, "ls", "-q", "--filter", f"label={PROYECTO_COMPOSE}={proyecto}"):
            raise ErrorEvaluacion("Hay redes o volúmenes previos del proyecto del alumno")
    redes_motor = set(docker("network", "ls", "--format", "{{.Name}}").splitlines())
    volumenes_motor = set(docker("volume", "ls", "-q").splitlines())
    if (redes_motor & redes_alumno
            or any(n.startswith((f"{proyecto}-", f"{proyecto}_")) for n in redes_motor | volumenes_motor)
            or volumenes_motor & volumenes_alumno):
        raise ErrorEvaluacion("Hay redes o volúmenes con nombres reservados para el alumno")

    puertos_oficiales = {int(p["published"]) for s in servicios.values() for p in s.get("ports", [])}
    nombres_alumno = {s.get("container_name") for s in candidato["services"].values()}
    alias_reservados = servicios.keys() | candidato["services"].keys()
    oficiales, puertos_aceptados = {}, set()
    activos_por_red = {nombre: set() for nombre in redes_planta}
    ids = docker("ps", "-aq", "--no-trunc").splitlines()
    for inicio_lote in range(0, len(ids), 100):
        for contenedor in json.loads(docker("container", "inspect", *ids[inicio_lote:inicio_lote + 100])):
            nombre = contenedor["Name"].removeprefix("/")
            etiquetas = contenedor["Config"].get("Labels") or {}
            origen, servicio = etiquetas.get(PROYECTO_COMPOSE), etiquetas.get("com.docker.compose.service")
            if etiquetas.get("academia.planta") == "pc" or origen == proyecto:
                raise ErrorEvaluacion("Hay contenedores previos del alumno u otros equipos etiquetados academia.planta=pc")
            if nombre in nombres_alumno or nombre.startswith((f"{proyecto}-", f"{proyecto}_")):
                raise ErrorEvaluacion("Hay una colisión con un nombre de contenedor del alumno")
            if origen == "planta":
                if servicio not in servicios or servicio in oficiales or nombre not in {
                    f"planta-{servicio}-1", f"planta_{servicio}_1",
                }:
                    raise ErrorEvaluacion("Hay un contenedor inesperado en el proyecto oficial planta")
                referencia = servicios[servicio].get("image") or f"planta-{servicio}"
                imagen = json.loads(docker("image", "inspect", "--format", "{{json .}}", referencia))
                identidad = imagen["Id"]
                if not IMAGEN_ID.fullmatch(identidad) or contenedor["Image"] != identidad:
                    raise ErrorEvaluacion("La imagen de un servicio activo de planta difiere de la oficial local")
                puertos_aceptados.update(comprobar_servicio_oficial(
                    contenedor, servicio, servicios[servicio], redes, volumenes, args.oficial,
                    imagen["Config"].get("Volumes") or {}, alias_reservados,
                ))
                oficiales[servicio] = contenedor["Id"]
                if contenedor["State"]["Running"]:
                    for red in contenedor["NetworkSettings"]["Networks"]:
                        activos_por_red[red].add(contenedor["Id"])
                continue
            if nombre.startswith(("planta-", "planta_")) or (
                redes_planta & (contenedor["NetworkSettings"].get("Networks") or {}).keys()
                or any(m.get("Name") in volumenes_planta for m in contenedor["Mounts"] or [])
            ):
                raise ErrorEvaluacion("Hay un consumidor ajeno o una colisión de nombre de la planta oficial")
            if contenedor["State"]["Running"] and any(puerto in puertos_oficiales for _, puerto in
                    puertos_publicados(contenedor["NetworkSettings"].get("Ports") or {})):
                raise ErrorEvaluacion("Un contenedor ajeno publica un puerto oficial de planta")

    if not set(SERVICIOS_PLANTA) <= oficiales.keys():
        raise ErrorEvaluacion("Faltan servicios del simulador oficial existente")
    for clave, red in redes.items():
        (inspeccion,) = json.loads(docker("network", "inspect", red["name"]))
        etiquetas = inspeccion.get("Labels") or {}
        consumidores = (inspeccion.get("Containers") or {}).keys()
        if (etiquetas.get(PROYECTO_COMPOSE) != "planta" or etiquetas.get("com.docker.compose.network") != clave
                or inspeccion["Driver"] != red.get("driver", "bridge")
                or inspeccion["Internal"] != red.get("internal", False)
                or consumidores - oficiales.values() or activos_por_red[red["name"]] - consumidores):
            raise ErrorEvaluacion("La red oficial tiene configuración, procedencia o consumidores incompatibles")
    for clave, volumen in volumenes.items():
        if volumen["name"] in volumenes_motor:
            (inspeccion,) = json.loads(docker("volume", "inspect", volumen["name"]))
            etiquetas = inspeccion.get("Labels") or {}
            if etiquetas.get(PROYECTO_COMPOSE) != "planta" or etiquetas.get("com.docker.compose.volume") != clave:
                raise ErrorEvaluacion("Un volumen con nombre oficial de planta tiene otro propietario")
    comprobar_puertos_libres(sorted(puertos_oficiales - puertos_aceptados))


def comprobar_imagenes(args, docker, compose, oficial):
    def imagen(referencia):
        return json.loads(docker("image", "inspect", "--format", "{{json .}}", referencia))

    candidata = imagen(args.imagen)
    if (candidata["Id"] != args.imagen_id
            or (candidata["Config"].get("Labels") or {}).get("org.opencontainers.image.revision") != args.commit):
        raise ErrorEvaluacion("El ID o la etiqueta OCI de la imagen candidata difiere del commit esperado")
    if any(compose["services"][s]["image"] != args.imagen_id for s in SERVICIOS_CANDIDATO):
        raise ErrorEvaluacion("Compose no selecciona el ID candidato para todos los servicios propios")
    identidades = {}
    for config, servicios in ((compose, compose["services"]), (oficial, SERVICIOS_PLANTA)):
        for nombre in servicios:
            referencia = config["services"][nombre].get("image") or f"planta-{nombre}"
            identidad = imagen(referencia)["Id"]
            if not IMAGEN_ID.fullmatch(identidad):
                raise ErrorEvaluacion("Identidad Docker inválida")
            identidades[nombre] = identidad
    return identidades


def comprobar_recursos(compose):
    servicios = compose["services"].values()
    cpu = sum(Decimal(str(s["cpus"])) for s in servicios)
    memoria = sum(int(s["mem_limit"]) for s in servicios)
    if (cpu > 4 or memoria > 8 * 1024**3
            or any(Decimal(str(s["cpus"])) <= 0 or int(s["mem_limit"]) <= 0
                   or s.get("gpus") or s.get("devices") or s.get("privileged")
                   or s.get("deploy", {}).get("resources", {}).get("reservations", {}).get("devices")
                   for s in servicios)):
        raise ErrorEvaluacion("El candidato excede las cuotas de planta o expone dispositivos")
    return {"mili_cpu": float(cpu * 1000), "ram_bytes": memoria, "gpu": False}


def parametros_oficiales(ruta):
    import yaml

    rubrica = yaml.safe_load(ruta.read_text(encoding="utf-8"))
    escenarios = rubrica["escenarios"]
    aprobacion = rubrica["aprobacion"]
    if (set(escenarios) != set(ESCENARIOS) or escenarios["libre"] != {"horas": 48}
            or aprobacion != {"nota_minima": 60, "eliminatorias": True}):
        raise ErrorEvaluacion("La rúbrica oficial no corresponde a Entrega 4")
    return {"escenarios": list(ESCENARIOS), "libre_horas_simuladas": escenarios["libre"]["horas"],
            "corrida": rubrica["corrida"], "nota_minima": aprobacion["nota_minima"],
            "sin_construir": True, "api": "http://127.0.0.1:8100",
            "eliminatorias_definidas": sorted(rubrica["eliminatorias"])}


def referencia_historial(oficial):
    """Mide cobertura y acierto literal del campo histórico, como línea de base documental."""
    documentos = oficial / "datos" / "documentos"
    verdad = objeto(documentos / "evaluacion" / "historial_verdad.json")["fallas"]
    publicadas = {o["id"]: o.get("codigo_falla") for o in objeto(documentos / "historial" / "ordenes.json")}
    if not verdad or set(verdad) != set(publicadas):
        raise ErrorEvaluacion("Los identificadores del historial y la referencia docente difieren")
    etiquetadas = {ident: falla for ident, falla in verdad.items() if falla is not None}
    presentes = {ident: publicadas[ident] for ident in etiquetadas if publicadas[ident] is not None}
    aciertos = sum(falla == etiquetadas[ident] for ident, falla in presentes.items())
    return {"ordenes": len(verdad), "con_falla_real": len(etiquetadas), "con_codigo_publico": len(presentes),
            "aciertos_codigo_publico": aciertos, "sin_codigo_publico": len(etiquetadas) - len(presentes)}


def percentiles(muestras, total):
    ordenadas = sorted(muestras)

    def percentil(fraccion):
        posicion = (len(ordenadas) - 1) * fraccion
        inferior = int(posicion)
        return round(ordenadas[inferior] +
                     (ordenadas[min(inferior + 1, len(ordenadas) - 1)] - ordenadas[inferior]) *
                     (posicion - inferior), 3) if ordenadas else None

    return {"muestras": len(ordenadas), "sin_medicion": total - len(ordenadas),
            "p50": percentil(0.5), "p95": percentil(0.95)}


def latencias(captura):
    primeras = {"alerta": {}, "tablet": {}}
    for mensaje in captura["registro"]:
        if not mensaje["valido"] or not mensaje.get("ts_real"):
            continue
        topico, payload = mensaje["topico"], mensaje["payload"]
        if topico == "sistema/tablet":
            destino = primeras["tablet"]
        elif topico == "sistema/eventos" and payload.get("tipo") == "AlertaSeguridad":
            destino = primeras["alerta"]
        else:
            continue
        fecha = datetime.fromisoformat(mensaje["ts_real"])
        for nota_id in payload.get("nota_ids", []):
            destino[nota_id] = min(fecha, destino.get(nota_id, fecha))

    notas = [n for n in captura["verdad"] if "recorrida_id" in n and n.get("tipo") != "vivo"]
    inseguras = [n for n in notas if n.get("seguridad")]

    def demoras(esperadas, *canales):
        medidas = []
        for nota in esperadas:
            instantes = [primeras[canal].get(nota["nota_id"]) for canal in canales]
            if nota.get("ts_real") and all(instantes):
                demora = (max(instantes) - datetime.fromisoformat(nota["ts_real"])).total_seconds()
                if demora >= 0:
                    medidas.append(demora)
        return percentiles(medidas, len(esperadas))

    return {"primera_respuesta": demoras(notas, "tablet"), "alerta_y_aviso": demoras(inseguras, "alerta", "tablet")}


def evaluar_resultado(privado, informe):
    meta = objeto(privado / "meta.json")
    datos = objeto(privado / "resultado.json")
    nota, faltas = datos["nota"], datos["eliminatorias"]
    minima = informe["parametros"]["nota_minima"]
    # Los nombres provienen de la rúbrica fijada. Se excluyen descripciones y casos con datos de planta.
    if (meta["commit"] != informe["commit"] or meta["escenarios"] != list(ESCENARIOS)
            or meta["corrida"] != informe["parametros"]["corrida"] or datos["escenarios_sin_datos"] != []
            or type(nota) not in {int, float} or not 0 <= nota <= 100 or datos["nota_minima"] != minima
            or not isinstance(faltas, dict) or faltas.keys() - set(informe["parametros"]["eliminatorias_definidas"])
            or datos["aprueba"] is not (nota >= minima and not faltas)
            or not (privado / "informe.md").is_file()):
        raise ErrorEvaluacion("El resultado oficial es incompleto o inconsistente")
    latencia = {}
    for esc in ESCENARIOS:
        captura = objeto(privado / f"{esc}.json")
        try:
            latencia[esc] = latencias(captura)
        except (AttributeError, KeyError, TypeError, ValueError):
            # La latencia adicional no sustituye el veredicto de la rúbrica.
            latencia[esc] = None
    informe.update(nota=nota, eliminatorias=sorted(faltas), latencia_s=latencia,
                   costo={"api_local": 0, "energia": None}, estado="aprobada" if datos["aprueba"] else "desaprobada")
    return 0 if datos["aprueba"] else 1


def integral(args):
    if (not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", args.repo.name.lower())
            or args.salida.is_relative_to(args.oficial)
            or (args.salida.is_relative_to(args.repo) and
                not any(args.salida.is_relative_to(args.repo / d) for d in ("tmp", "data_runtime")))):
        raise ErrorEvaluacion("Use un nombre de checkout Compose válido y una ruta de salida privada nueva")
    args.salida.mkdir(mode=0o700, parents=True)
    informe, reloj = inicio()
    informe.update(modo="integral", estado="error_ejecucion", commit=args.commit,
                   revision_corrector=REVISION_OFICIAL, imagen_id=args.imagen_id,
                   contexto=args.contexto, planta_existente=args.planta_existente)
    codigo = 2
    try:
        informe["fase"] = "repositorios"
        comprobar_repositorios(args)
        rubrica = args.corrector.with_name("rubrica.yaml")
        informe["parametros"] = parametros_oficiales(rubrica)
        informe["referencia_historial"] = referencia_historial(args.oficial)
        informe["fase"] = "configuracion"
        env = entorno_integral(args)
        if proceso([sys.executable, "-m", "scripts.preparar_instalacion", "--solo-verificar",
                    "--simulador", str(args.oficial)], cwd=args.repo, env=env).returncode:
            raise ErrorEvaluacion("No se pudieron verificar los recursos preparados del candidato")

        def docker(*comando):
            return salida(["docker", *comando], cwd=args.repo, env=env, error="Falló una comprobación local de Docker")

        proyecto = f"alumno-{args.repo.name.lower()}"

        def config(repo, nombre):
            return json.loads(docker("compose", "-p", nombre, "-f", str(repo / "docker-compose.yml"),
                                     "config", "--format", "json"))

        informe["fase"] = "configuracion_compose"
        candidato, planta = config(args.repo, proyecto), config(args.oficial, "planta")
        configuraciones = (candidato, planta)

        def preflight():
            informe["fase"] = "aislamiento"
            if args.planta_existente:
                comprobar_planta_existente(docker, args, proyecto, candidato, planta)
                informe["motor_id"] = args.motor_id
            else:
                comprobar_aislamiento(docker, args.contexto, proyecto, configuraciones)

        preflight()
        informe["fase"] = "imagenes"
        informe["cuotas_planta"] = comprobar_recursos(candidato)
        informe["imagenes"] = comprobar_imagenes(args, docker, candidato, planta)
        inspeccion = inspect.getsource(versiones_runtime) + "\nprint(__import__('json').dumps(versiones_runtime()))"
        runtime = json.loads(docker("run", "--rm", "--pull", "never", "--network", "none", "--read-only",
                                    "--entrypoint", "python", args.imagen_id, "-B", "-c", inspeccion))
        local = versiones_runtime()
        for campo in ("prompts_sha256", "llm", "corpus", "partes"):
            if runtime[campo] != local[campo]:
                raise ErrorEvaluacion("La configuración o los prompts de la imagen difieren del checkout")
        guardar(args.salida / "versiones.json", manifiesto(runtime))
        comprobar_repositorios(args)
        preflight()
        privado = args.salida / "oficial-privado"
        privado.mkdir(mode=0o700)
        informe["fase"] = "corrector"
        oficial = proceso([sys.executable, str(args.corrector), "--repo", str(args.repo),
                           "--alumno", "Eduardo Trigo", "--escenarios", *ESCENARIOS,
                           "--rubrica", str(rubrica), "--api", informe["parametros"]["api"],
                           "--sin-construir", "--salida", str(privado)], cwd=args.repo, env=env)
        informe["codigo_corrector"] = oficial.returncode
        if oficial.returncode == 0:
            informe["fase"] = "resultado"
            codigo = evaluar_resultado(privado, informe)
        else:
            informe["error"] = "El corrector se interrumpió. Se conservan sus archivos parciales"
    except ErrorEvaluacion as error:
        informe["error"] = str(error)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, ImportError, subprocess.TimeoutExpired) as error:
        informe["error"] = type(error).__name__
    finally:
        informe["duracion_s"] = round(monotonic() - reloj, 3)
        guardar(args.salida / "resumen.json", informe)
        print(json.dumps(informe, ensure_ascii=True))
    return codigo


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modos = parser.add_subparsers(dest="modo", required=True)
    prueba = modos.add_parser("reducida", help="Ejecuta la regresión Pytest sin integraciones optativas")
    prueba.add_argument("--salida", required=True, type=Path)
    prueba.add_argument("--retrieval-oficial", type=Path,
                        help="Checkout oficial para medir FTS con el PostgreSQL aislado ya preparado")
    versiones = modos.add_parser("versiones", help="Emite las identidades del intérprete actual")
    versiones.add_argument("--salida", required=True, type=Path)
    evaluacion = modos.add_parser("integral", help="Ejecuta los siete escenarios en un entorno Docker verificado")
    for nombre in ("repo", "oficial", "corrector", "salida"):
        evaluacion.add_argument(f"--{nombre}", required=True, type=Path)
    for nombre in ("commit", "contexto", "imagen", "imagen-id"):
        evaluacion.add_argument(f"--{nombre}", required=True)
    evaluacion.add_argument("--planta-existente", action="store_true", help="Reutiliza la planta oficial de desktop-linux")
    evaluacion.add_argument("--motor-id", help="ID esperado del motor, obligatorio con --planta-existente")
    evaluacion.add_argument("--uso-exclusivo", action="store_true",
                            help="Confirma una ventana exclusiva de uso del simulador y el motor")
    args = parser.parse_args()
    if args.modo == "integral":
        if (not COMMIT.fullmatch(args.commit) or not IMAGEN_ID.fullmatch(args.imagen_id)
                or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", args.contexto)
                or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_./:@-]*", args.imagen)):
            parser.error("Se requieren un SHA completo, un ID sha256 de imagen y referencias Docker válidas")
        if args.planta_existente:
            if (args.contexto != "desktop-linux" or not args.uso_exclusivo
                    or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_:-]*", args.motor_id or "")):
                parser.error("--planta-existente requiere --contexto desktop-linux, --motor-id y --uso-exclusivo")
        elif args.contexto == "desktop-linux" or args.motor_id is not None:
            parser.error("El contexto desktop-linux y --motor-id requieren --planta-existente")
        for nombre in ("repo", "oficial", "corrector", "salida"):
            setattr(args, nombre, getattr(args, nombre).resolve())
    try:
        if args.modo == "versiones":
            inventario = manifiesto(versiones_runtime())
            with args.salida.open("x", encoding="utf-8") as archivo:
                json.dump(inventario, archivo, ensure_ascii=True, indent=2)
                archivo.write("\n")
            return 0
        return reducida(args) if args.modo == "reducida" else integral(args)
    except ErrorEvaluacion as error:
        parser.exit(2, f"{error}\n")
    except (OSError, ValueError, KeyError, TypeError, AttributeError, ImportError, subprocess.TimeoutExpired) as error:
        parser.exit(2, f"Evaluación interrumpida ({type(error).__name__})\n")


if __name__ == "__main__":
    raise SystemExit(main())
