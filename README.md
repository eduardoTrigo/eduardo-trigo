# PIA-3 — Sistema de Agentes IA

Trabajo Práctico Integrador — Academia Novit 2026  
**Curso:** Desarrollo de Agentes IA y Software Agéntico  
**Autor:** Eduardo Trigo

## Descripción

Desarrollo de un sistema de agentes IA para asistir en la operación y mantenimiento de la planta simulada de inyección de agua PIA-3.

El sistema permitirá interpretar partes de recorrida por voz, detectar anomalías operativas, emitir alertas de seguridad y consultar información técnica mediante herramientas y recuperación documental (RAG).

## Tecnologías

- Python 3.11+
- LangChain
- Pydantic
- MQTT
- Model Context Protocol (MCP)
- PostgreSQL 16 + pgvector
- Docker Compose
- pytest

## Repositorio oficial

Simulador y contratos de integración:

https://github.com/NovitSoftware/academia2026-tp

## Estructura inicial

```text
src/sistema/    Código principal
tests/          Pruebas automatizadas
docs/           Documentación técnica
evaluacion/     Evaluación y métricas
```

## Instalación local

Crear y activar un entorno virtual en Windows (Git Bash):

```bash
py -3.12 -m venv .venv
source .venv/Scripts/activate
```

Instalar el proyecto y sus dependencias de prueba con las versiones de CI:

```bash
python -m pip install -c requirements/ci-constraints.txt pip
python -m pip install --build-constraint requirements/ci-constraints.txt \
  -c requirements/runtime-constraints.txt -c requirements/ci-constraints.txt -e ".[dev]"
```

Comprobar el contrato oficial:

```bash
python -c "from planta_contrato import EstadoSistema; print('Contrato Novit instalado correctamente')"
```

## Integración continua

Los PR a `main` y los push a esa rama validan Pytest con el corpus oficial, Ruff, Bandit, pip-audit, Gitleaks y Docker Compose. La CI usa Python 3.12 y conserva informes técnicos temporales. Las integraciones con servicios y la evaluación oficial se ejecutan de forma explícita en entornos aislados. [Controles, instalación reproducible y comandos locales](docs/DEVSECOPS.md)

## Estado de Entrega 1

El agente recibe recorridas por MQTT, transcribe audio en la planta, detecta condiciones de seguridad, procesa partes y clasifica partes confirmados y desvíos de sensores con reglas B1. SQLite conserva las notas, los partes, las decisiones y la outbox. PostgreSQL permite recuperar la memoria conversacional por nota.

El perfil estándar usa Whisper `small` preparado localmente, procesamiento determinista para partes y seguridad, y FTS para consultas documentales cuando se carga el corpus. `base` queda como alternativa. Qwen y el espacio semántico de BGE-M3 se evaluaron como experimentos. [Informe técnico](INFORME.md) · [Evaluación final](docs/EVALUACION_FINAL_ENTREGA1.md) · [Matriz de requisitos](docs/TRAZABILIDAD_ENTREGA1.md) · [Guía de demostración](docs/GUIA_DEMO_ENTREGA1.md)

## Arquitectura

El agente y PostgreSQL se ejecutan en planta. STT, seguridad y los modelos que se seleccionen para Entrega 2 se ejecutan localmente bajo 4 CPU, 8 GB y sin GPU. El workflow de órdenes, el diagnóstico y el reviewer tienen recorridos de laboratorio. E2-07A incorpora un proveedor visual local experimental con identidad por digest y un arnés de evaluación. Su aceptación con fotografías y la integración operativa E2-08B están pendientes. [Plan E2](docs/PLAN_ENTREGA2.md) · [EA-001](docs/ACLARACIONES_ACADEMICAS.md) · [Validación visual](docs/VALIDACION_VISION_LOCAL.md)

### Reproducir la evaluación de Entrega 2

En el motor Docker descartable del corrector, prepará credenciales separadas de
administración y aplicación para PostgreSQL y el archivo local de huellas de la
Central. Para una base existente, verificá las migraciones `001` a `004` y aplicá
las faltantes al volumen de evaluación antes de arrancar. Configurá
`PIA3_ORDENES_CONFIG_DIR` con el directorio de credenciales y
`PIA3_ORDENES_CORPUS` con el ZIP oficial verificado. Conservá los montajes de
Whisper small y Qwen3.5 2B Q8_0 preparados, incluido el manifiesto de Ollama por
digest. La acreditación lee APIs públicas y el catálogo, y la continuidad de una
bomba se vuelve a comprobar al liberar. Para I-VAL, la unidad de suministro
documentada para juntas de tapa es TX-VAL-KIT. La cantidad efectivamente usada
se concilia en el cierre.

Desde PowerShell en el checkout del alumno, con las credenciales ya configuradas:

```powershell
$repo = (Get-Location).Path
$salida = Join-Path (Split-Path $repo -Parent) ('Evaluacion-E2-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
$env:COMPOSE_PROFILES = 'ordenes,llm-experimental'
$env:PIA3_PUBLICAR_ORDENES = '1'
$env:PIA3_CIERRES = '1'
$env:PIA3_LLM_PARTES_RESIDUAL = '1'
$env:PIA3_LLM_EXPERIMENTAL = '1'
Push-Location ..\academia2026-tp
try {
    python correccion/corregir.py --repo $repo --escenarios tormenta-perfecta contratista --rapida 1800 --gracia 60 --salida $salida
} finally {
    Pop-Location
}
```

El modo residual reserva Qwen para lecturas sin resolver y conserva las filas
fundamentadas si el modelo no completa la nota. Los borradores parciales lo
indican en la tablet. `PIA3_PUBLICAR_ORDENES` habilita el relay aunque
`PIA3_CIERRES` esté desactivado. Para probar la extracción de un cierre por voz,
la bandera `PIA3_LLM_EXPERIMENTAL=1` habilita el extractor local de cierre.
En esta configuración, el proveedor de partes queda reservado a segmentos
residuales y el de cierre actúa sobre notas asociadas a órdenes aprobadas.

### Central de órdenes en el laboratorio del #75

El estado y las decisiones se consultan dentro de la red aislada. Para el
laboratorio B-101 conservado, ejecutá estos comandos desde PowerShell. Usá IDs
de responsables reales del ensayo y tres Bearer distintos de 64 dígitos
hexadecimales, generados y guardados en tu gestor local. La inicialización
pide los Bearer sin eco y escribe un archivo nuevo con huellas y roles de
24 horas. Cada responsable introduce su propia credencial.

```powershell
$lab = "pia3-i75-inspeccion-7fbc55aa-ordenes-1"
docker exec -it $lab python -m sistema.ordenes.central --inicializar-credenciales --credenciales /tmp/central-i75.json
docker exec -d $lab python -m sistema.ordenes.central --credenciales /tmp/central-i75.json --sqlite-cierres /app/data_runtime/cierres.sqlite3
docker exec -it $lab python -i
```

En la sesión Python que abre el último comando:

```python
from getpass import getpass
from uuid import uuid4
import httpx
url = "http://127.0.0.1:8183/api/ordenes/OT-ab1bd986bf1b533cb72378e99fa3341a"
cliente = httpx.Client(headers={"Authorization": "Bearer " + getpass("Bearer del rol: ")})
detalle = cliente.get(url).raise_for_status().json()
print(detalle)
```

Usá `POST <url>/evidencias` con `id` único, `revision_esperada` del detalle y
`referencia` real. Planificación agrega `ejecutor` con `tipo` y `nombre` de
la asignación y `confirma_sin_repuestos: true` solo después de verificar el
alcance. Inspección agrega `riesgo` con `grave` o `descartado` según la
inspección documentada. Cada rol abre su sesión autenticada. Por ejemplo, el
inspector envía su propio resultado con estos comandos en esa sesión:

```python
rev = detalle["orden"]["identidad"]["revision"]
referencia = input("Referencia de la inspección documentada: ")
riesgo = input("Resultado documentado (grave o descartado): ")
print(cliente.post(url + "/evidencias", json={"id": uuid4().hex, "revision_esperada": rev, "referencia": referencia, "riesgo": riesgo}).raise_for_status().json())
```

Tras los aportes, avanzá el cursor con este comando:

```powershell
docker exec $lab python -m sistema.ordenes.operativo --sqlite /app/data_runtime/seguridad.sqlite3 --modelo-config historico-compacto --inspeccion-compacta --reanudar INC-4f7ab82e15d658f48f264121341a35d9
```

Para decidir, Planificación vuelve a consultar la orden y usa
`POST <url>/decisiones` con `comando_id` único, `correlation_id`,
`revision_esperada`, `accion` y `motivo`. Para aprobar esta inspección,
la orden necesita un plan completo y el cuerpo incluye
`confirmacion_revision_inspeccion` con la huella del detalle. La Central
puede devolver un bloqueo si las fuentes, la revisión o los recursos cambiaron.
[Contrato de aprobación](docs/SPEC_APROBACION_ORDENES.md)

## Ejecución con Docker

La solución se ejecuta junto al simulador oficial PIA-3 de Academia Novit 2026.

Se requiere Docker con Compose v2, Git, Python 3.12 para preparación y pruebas, las credenciales PostgreSQL de la instalación y los pesos STT preparados. El build aplica las constraints operativas Linux e instala el contrato desde la revisión Git declarada en `pyproject.toml`. [Dependencias y build](docs/DEVSECOPS.md#dependencias-y-herramientas)

### 1. Levantar el simulador oficial

Desde la carpeta `academia2026-tp`:

```bash
docker compose up -d
```

### 2. Preparar `.env` y levantar el sistema

Desde la carpeta `Eduardo-Trigo`, crea `.env` si aún no existe.

```bash
test -e .env || cp .env.example .env
```

Completa `POSTGRES_ADMIN_PASSWORD` y `POSTGRES_PASSWORD` en `.env` con dos contraseñas aleatorias distintas generadas por un gestor de contraseñas. Usa comillas simples si contienen `$`. El archivo está excluido de Git. [Plantilla `.env.example`](.env.example)

Prepara los pesos STT en el host, desde el repositorio del agente, antes de iniciar Docker Compose.

- **Primera instalación.** Ejecuta `python scripts/preparar_modelos_stt.py --descargar` para preparar los archivos faltantes y verificar su SHA-256.
- **Pesos ya preparados.** Ejecuta `python scripts/preparar_modelos_stt.py` sin `--descargar` para verificar su integridad.

El Compose principal selecciona `small` y monta `data_runtime/modelos_stt` en solo lectura. El agente carga `small-536b066` y funciona offline. Para usar otro directorio padre, configura `PIA3_STT_MODELOS_DIR`. Si indicas al script un `--destino` alternativo, configura esa misma ruta en `PIA3_STT_MODELOS_DIR` para Compose. `PIA3_STT_MODELO=base` selecciona la alternativa preparada. [Descarga previa, verificación y uso con el corrector](docs/VALIDACION_STT_SEGURIDAD.md#preparación-y-corrector-oficial)

| Variables | Uso |
| --- | --- |
| `POSTGRES_ADMIN_USER`, `POSTGRES_ADMIN_PASSWORD` | Administración e inicialización. |
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `POSTGRES_HOST`, `POSTGRES_PORT` | Conexión de aplicación. Los valores predeterminados de Compose apuntan al servicio `postgres`. |
| `PIA3_STT_MODELO`, `PIA3_STT_MODELOS_DIR` | Modelo preparado y directorio padre de sus archivos. |
| `PIA3_RAG_CORPUS_ID` | Identidad que devuelve la ingesta en PostgreSQL. |
| `PIA3_ENLACE_DESTINO`, `PIA3_LLM_EXPERIMENTAL` | Destino del sondeo por proxy y bandera del adaptador de laboratorio, desactivada por defecto. |

Con las credenciales definidas, el arranque estándar inicia el agente y PostgreSQL. Si el volumen de PostgreSQL ya existía antes del Issue #17, aplica primero la migración de memoria. [Migración 002](#migración-y-consulta-de-memoria-conversacional)

```bash
docker compose config --quiet
docker compose up -d --build
```

### Proxy del build y del agente

Compose asigna `HTTP_PROXY=http://enlace:3128` y `HTTPS_PROXY=http://enlace:3128` al proceso del agente en `planta-lan`. El hostname `enlace` se resuelve dentro de esa red. El entorno de compilación usa acceso directo o un proxy del host accesible desde el builder. Si aparece `lookup enlace` durante el build, retira de tu `.env` las entradas heredadas del proxy interno y desexporta las variables `HTTP_PROXY` y `HTTPS_PROXY` de la sesión si apuntan a `enlace`. Conserva el proxy de runtime en Compose. El `.env` de Compose sirve para interpolación y configurarlo ahí no configura por sí solo el proxy de Docker. [Docker CLI y proxy](https://docs.docker.com/engine/cli/proxy/) · [Interpolación de Compose](https://docs.docker.com/compose/how-tos/environment-variables/variable-interpolation/)

La verificación del Issue #19 cubrió la resolución de Compose y el build del Dockerfile con acceso directo en una etiqueta de prueba. Las configuraciones con proxy corporativo requieren una conexión disponible desde su propio builder.

El monitor comprueba el enlace externo a través de `HTTPS_PROXY`. En Compose, `PIA3_ENLACE_DESTINO` permite elegir el destino de comprobación en formato `host:puerto` y toma `example.com:443` por defecto. El agente solo abre y cierra un túnel TCP. Un sondeo fallido o vencido se refleja como `enlace_ok=false`. Los servicios de planta siguen usando la LAN. El contador público representa transferencias externas y el despliegue actual carece de destinos de sincronización externos. [Continuidad y diagnóstico](docs/SPEC_CONTINUIDAD_OPERATIVA.md)

### 3. Verificar el estado

```bash
docker compose ps
```

### 4. Consultar los logs

```bash
docker compose logs -f agente-planta
```

Para salir de los logs sin detener el contenedor, utilizar `Ctrl + C`.

### 5. Detener nuestros servicios

Desde `Eduardo-Trigo`:

```bash
docker compose stop agente-planta postgres
```

### Servicios del simulador

- Visor 3D: http://localhost:8080
- Plano 2D: http://localhost:8081
- API Swagger: http://localhost:8100/docs
- Broker MQTT desde Windows: localhost:1883
- Broker MQTT desde Docker: broker:1883
- PostgreSQL solo en la red de planta: postgres:5432

## Pruebas y evaluación de Entrega 1

Para la suite habitual, prepara el ZIP del corpus oficial con el exportador y configura `PIA3_RAG_CORPUS` antes de ejecutar `python -m pytest tests/ -q -rs`. Las integraciones optativas necesitan sus propios servicios, credenciales y banderas. La CI prepara el corpus, corre las pruebas y publica informes saneados. [Comandos y grupos de pruebas](docs/DEVSECOPS.md#corpus-y-suite-habitual)

El corrector de Entrega 1 ejecuta exclusivamente `martes-tranquilo` y `fuga-sin-enlace` en un laboratorio con proyectos, redes y volúmenes propios. El corrector reinicia los volúmenes de su alumno entre escenarios. La evaluación final detalla el protocolo, puntaje y límites. [Reproducción de la evaluación](docs/EVALUACION_FINAL_ENTREGA1.md#reproducción)

Los tiempos de seguridad se midieron para el S1 oficial y la cobertura de voz real S2–S4 permanece limitada. El indicador de pendientes externos requiere una fuente y destino de transferencias para demostrar acumulación y vaciado. [Limitaciones y trazabilidad](docs/TRAZABILIDAD_ENTREGA1.md)

## Tools de consulta de planta

`CatalogoToolsPlanta.catalogo()` devuelve el nombre, la descripción y los esquemas JSON de entrada y salida de cada tool. `ejecutar()` devuelve los resultados estructurados o lanza `ErrorTool` con un código estable. Desde un consumidor asíncrono, usa `asyncio.to_thread` para ejecutar consultas HTTP. [Contratos, fuentes y límites](docs/SPEC_TOOLS_PLANTA.md)

Con el simulador activo, los ejemplos locales consultan equipos y el stock de referencia. Desde el contenedor, usa el destino predeterminado `http://sim:8100`.

```bash
python -c 'from sistema.plant_tools import CatalogoToolsPlanta; c = CatalogoToolsPlanta("http://127.0.0.1:8100"); print(c.ejecutar("consultar_equipos", {"tag": "B-102"}))'
python -c 'from sistema.plant_tools import CatalogoToolsPlanta; print(CatalogoToolsPlanta().ejecutar("consultar_stock", {"codigo": "TX-ROD-CIG", "almacen": "yacimiento"}))'
PIA3_TOOLS_INTEGRATION=1 python -m pytest -q tests/test_plant_tools_integration.py
```

El catálogo se distribuye con el paquete Python y la imagen Docker. Su contenido deriva de los blobs oficiales del commit indicado. Para regenerarlo, usa el script desde un entorno que ya disponga de PyYAML. La ejecución de las tools lee el JSON empaquetado con la biblioteca estándar. [Generador](scripts/actualizar_catalogo_planta.py) · [Recurso y huellas de origen](src/sistema/recursos/catalogo_planta.json)

```bash
python scripts/actualizar_catalogo_planta.py ../academia2026-tp ab65b95e911731351dba395817a74a8cc60da2b2
```

Al actualizar el SHA, revisa el diff del recurso y repite las pruebas de contratos e integración. El stock es el de referencia publicado por Novit.

## Servidor MCP por stdio

El módulo `sistema.mcp_server` expone `consultar_equipos` y `consultar_stock` a un cliente MCP. Se ejecuta como un subproceso local o como un contenedor por sesión con la misma imagen del agente. El cliente conecta stdin y stdout al protocolo. [Configuración local y Docker, contratos y pruebas](docs/SPEC_MCP.md)

```bash
python -m sistema.mcp_server
python -m pytest -q tests/test_mcp_integration.py
```

## PostgreSQL 16 con pgvector

El servicio `postgres` usa la imagen oficial de pgvector `0.8.7-pg16-bookworm`, fijada por digest. Escucha en `postgres:5432` dentro de `planta-lan` y guarda los datos en `pia3_postgres`. El agente y la base tienen límites de 2 CPU/2 GiB y 1 CPU/1 GiB respectivamente. El total de ambos servicios es 3 CPU y 3 GiB. [Imagen oficial de pgvector](https://github.com/pgvector/pgvector#docker) · [Compose](docker-compose.yml)

El rol administrativo (`pia3_admin` por defecto) inicializa la base. El rol de aplicación (`pia3_app`) puede conectarse, usar `vector` y leer, insertar y actualizar las revisiones de memoria. PostgreSQL rechaza contraseñas vacías, contraseñas iguales o roles con el mismo nombre antes de inicializar su volumen.

En el primer despliegue, `docker compose pull postgres` descarga la referencia fijada. Para iniciar y verificar solo PostgreSQL con la red de planta disponible, usa estos comandos.

```bash
docker compose up -d --no-deps --wait postgres
docker compose ps postgres
```

El healthcheck autentica al rol de aplicación por TCP y comprueba que `vector` está habilitada. El circuito crítico puede arrancar por separado con `docker compose up -d agente-planta` aunque PostgreSQL esté detenido o sus credenciales aún no estén configuradas.

En un volumen nuevo, la imagen aplica la inicialización en una transacción. Se puede volver a aplicar la misma versión como administrador sobre la base provisionada con los mismos roles. Los cambios en `.env` de un volumen inicializado requieren una operación administrativa de rotación de credenciales. [Inicialización 001](infra/postgres/001-vector.sql)

```bash
docker compose exec -T postgres sh -ec \
  'psql -X -U "$POSTGRES_USER" -d "$POSTGRES_DB" -f /docker-entrypoint-initdb.d/001-vector.sql'
```

Para abrir una conexión desde Python, `ConfiguracionPostgres.desde_entorno()` lee las variables de aplicación exportadas al proceso. `conectar_postgres(config)` abre una sesión con un timeout de conexión de 5 segundos por defecto y expone `ErrorConexionPostgres` si falla. El llamador gestiona la sesión con `with`.

### Migración y consulta de memoria conversacional

En un volumen nuevo, la imagen aplica las migraciones `001` a `004` en orden. Sobre un volumen que ya tiene `001`, inicia PostgreSQL y envía el archivo idempotente de memoria con `psql` como administrador. El comando usa su volumen existente y también funciona si el contenedor todavía carece del montaje de `002`. [Migración 002](infra/postgres/002-memoria.sql)

```bash
docker compose up -d --no-deps --wait postgres
docker compose exec -T postgres sh -ec \
  'psql -X -U "$POSTGRES_USER" -d "$POSTGRES_DB" -f -' < infra/postgres/002-memoria.sql
docker compose up -d --build
```

Para consultar una nota, reemplaza `NOTA-00001` por su identificador. La salida contiene datos de planta y se destina a un operador autorizado.

```bash
docker compose exec -T agente-planta python -m sistema.part_memory NOTA-00001
```

`sincronizacion` indica `sincronizada` cuando coinciden las revisiones, `pendiente` cuando PostgreSQL tiene una copia anterior o ninguna y `sin_referencia_local` si solo existe la versión remota. `desalineada` identifica una revisión remota superior a la local y `no_encontrada` indica ausencia en ambas. El agente sigue procesando en SQLite si PostgreSQL falla y retoma los pendientes con espera creciente. El timeout SQL del repositorio es de 3 segundos. La política propone 90 días desde el cierre conocido de una conversación y deja la limpieza automática para una etapa posterior. [Mini spec y política de memoria](docs/SPEC_MEMORIA_CONVERSACIONAL.md)

### Persistencia de órdenes de Entrega 2

El esquema `ordenes` conserva revisiones, reservas, comandos, outbox y checkpoints. Para una base existente administrada y autorizada, aplicar `004` explícitamente después de `001` a `003` y comprobar su versión. [Migración 004](docs/SPEC_PERSISTENCIA_ORDENES.md#aplicación-de-la-migración)

El workflow E2-04 tiene una entrada explícita de laboratorio en `sistema.security_integrated --laboratorio-ordenes`. Consume escalados SQLite de ensayo y deja el resultado en el PostgreSQL aislado, con adaptadores de guion. [Diagrama, guion y comando de ejecución](docs/SPEC_WORKFLOW_ORDENES.md#implementación-de-e2-04)

### Pruebas de integración y persistencia aisladas

Con la imagen ya descargada y el entorno Python activo, ejecuta desde Bash. El proyecto recibe un nombre único, crea su propio volumen y publica un puerto aleatorio de prueba en `127.0.0.1`. Las dos contraseñas efímeras se generan dentro del subshell.

```bash
(
  set -e
  project="pia3-pgtest-$(python -c 'import uuid; print(uuid.uuid4().hex[:12])')"
  override="$(mktemp)"
  cat > "$override" <<YAML
services:
  postgres:
    ports:
      - target: 5432
        host_ip: 127.0.0.1
networks:
  planta-lan:
    external: false
    name: $project
YAML
  export POSTGRES_DB=pia3 POSTGRES_ADMIN_USER=pia3_admin POSTGRES_USER=pia3_app
  export POSTGRES_HOST=127.0.0.1 POSTGRES_CONNECT_TIMEOUT=5 PIA3_POSTGRES_INTEGRATION=1
  export POSTGRES_ADMIN_PASSWORD="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
  export POSTGRES_PASSWORD="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
  pg=(docker compose --env-file .env.example -p "$project" -f docker-compose.yml -f "$override")
  "${pg[@]}" up -d --no-deps --pull never --wait --wait-timeout 75 postgres
  trap '"${pg[@]}" stop postgres' EXIT
  endpoint="$("${pg[@]}" port postgres 5432)"
  export POSTGRES_PORT="${endpoint##*:}"
  python -m pytest -q tests/test_postgres_integration.py tests/test_part_memory_integration.py

  db=("${pg[@]}" exec -T postgres psql -X -qAt -v ON_ERROR_STOP=1 -U pia3_admin -d pia3)
  "${db[@]}" -c 'CREATE TABLE issue15_probe (id int PRIMARY KEY, muestra vector(3))' \
    -c "INSERT INTO issue15_probe VALUES (15, '[1,2,3]')"
  antes="$("${pg[@]}" ps -q postgres)"
  "${pg[@]}" up -d --no-deps --pull never --wait --wait-timeout 75 --force-recreate postgres
  test "$antes" != "$("${pg[@]}" ps -q postgres)"
  test "$("${db[@]}" -c "SELECT muestra <-> '[1,2,5]'::vector FROM issue15_probe WHERE id = 15")" = 2
)
```

La suite habitual `python -m pytest -q` cubre el cliente con dobles y omite las pruebas que requieren una instancia real. El volumen del ejemplo conserva la fila vectorial después de detener el contenedor.

## Ingesta documental de PIA-3

El Issue #23 incorpora la ingesta manual del corpus oficial en el esquema `rag`. Exporta el paquete desde un commit oficial con `scripts/preparar_corpus_rag.py`. El contenedor consume el ZIP por entrada estándar y PostgreSQL conserva documentos, órdenes, metadatos de vigencia y un índice textual en español. Un volumen nuevo aplica `003-rag.sql` con Compose. Un volumen existente requiere aplicar esa migración explícitamente.

Los comandos `ingestar`, `stats` y `verificar` se ejecutan con el rol de aplicación. `ingestar --embeddings-ollama` agrega BGE-M3 a un espacio de prueba mediante una instancia local de Ollama ya preparada. Configura el endpoint con `PIA3_OLLAMA_URL` y el digest efectivo del modelo con `PIA3_OLLAMA_BGE_M3_DIGEST`. La autorización de BGE-M3 para uso operativo sigue pendiente. [Preparación del modelo y comandos](docs/SPEC_RAG_INDEXACION.md#laboratorio-ollama)

## Búsqueda en manuales

`buscar_manuales` consulta la versión del corpus indicada por `PIA3_RAG_CORPUS_ID`. Devuelve texto, citas y metadatos de vigencia y aplicabilidad. Por defecto usa FTS sobre manuales vigentes y órdenes de archivo. Coseno y RRF se prueban mediante el recuperador experimental. Usa `consultar_equipos` para los límites operativos y `consultar_stock` para las cantidades de referencia. [Configuración, filtros y ejemplo](docs/SPEC_RAG_RETRIEVAL.md) · [Evaluación oficial de retrieval](docs/EVALUACION_RAG.md)

## Context Builder

`construir_contexto` recibe la nota y lecturas ya obtenidas. Ordena reglas, documentos, memoria y resultados de tools, conserva la autoridad y procedencia de los datos y aplica un presupuesto configurable. El componente es independiente del arranque del agente. [Contrato y ejemplo Docker de solo lectura](docs/SPEC_CONTEXT_BUILDER.md)

## Diagnóstico de mantenimiento

E2-06 integra el contexto documental y las mediciones B1 con diagnóstico estructurado en un laboratorio aislado. El reviewer verifica la procedencia y el catálogo por código antes de revisar el significado. Una revisión favorable permite avanzar al control de acreditación. Con el contexto de laboratorio ese control mantiene el caso en espera. [Contratos y ejecución](docs/SPEC_DIAGNOSTICO_LLM.md) · [Validación experimental](docs/VALIDACION_LLM_LOCAL.md#evaluación-experimental-de-diagnóstico-e2-06)

```mermaid
flowchart LR
    B1[Escalado B1] --> F[Workflow durable y contexto]
    F --> D[Analista LLM]
    D --> V[Verificación por código]
    V -->|Propuesta válida| R[Reviewer LLM]
    V -->|Observaciones| F
    R --> F
    F --> A[Acreditación]
    A -->|Hechos acreditados| S[ServicioOrdenes]
    A -->|Laboratorio| E[Espera de evidencia]
```

## Runtime del parte

El reconocimiento de recorridas usa vocabulario técnico general en faster-whisper. Small multilingüe en CPU e INT8 es el candidato operativo de Entrega 1. En el ensayo histórico de `fuga-sin-enlace`, entregó alerta y aviso S1 en 8,106 s. [Resultados de STT](docs/VALIDACION_STT_SEGURIDAD.md) · [Protocolo de evaluación local](docs/PROTOCOLO_MODELOS_LOCALES.md)

`WorkerPartes` ejecuta una cadena determinista de LangChain desde la nota transcrita y en los turnos del operador. SQLite conserva el presupuesto por nota y registra el borrador y su publicación en la misma transacción. El plazo activo provisional es de 10 s y excluye la espera humana y los ciclos de audio y STT. [Contrato, cortes y verificación](docs/SPEC_AGENT_RUNTIME.md)

El Issue #37 integra un proveedor opcional de propuestas con Qwen3.5:2b en Ollama. Compose mantiene desactivados el perfil `llm-experimental` y la bandera `PIA3_LLM_EXPERIMENTAL`. En la prueba CPU, el adaptador agotó su plazo de 4 s y el agente guardó el parte fundamentado mediante el respaldo determinista. La selección operativa requiere medir las salidas efectivas del modelo bajo cuota. [Configuración, presupuesto y evidencia](docs/VALIDACION_LLM_LOCAL.md)

El parte conserva las filas claras de una nota mixta y pide aclaración por las lecturas dudosas. Las observaciones cualitativas pueden confirmarse desde tablet. Las fotos se descargan en el worker de partes, se asocian cuando el texto identifica una fila y se conservan por hash en SQLite. La memoria en PostgreSQL incluye las referencias y asociaciones. [Parte por voz](docs/SPEC_PARTE_VOZ.md) · [Evaluación del Issue #31](docs/EVALUACION_PARTE_ISSUE31.md)
