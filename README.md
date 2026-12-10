# PIA-3 — Academia Novit 2026

Sistema agéntico de planta de inyección: parte de recorrida por voz, detección local, órdenes de mantenimiento, cierre y certificación. Python, LangChain, Pydantic, MQTT, MCP, PostgreSQL 16/pgvector, SQLite y Docker Compose. Inferencia local (4 CPU/8 GB sin GPU en planta).

## Estado
E1 versionada (`v1.0.0-entrega1`). E2 publicada (`v2.0.0-entrega2`): 76,6/100 en cuatro escenarios evaluados, cero eliminatorias, con limitaciones documentadas. E3 en desarrollo: sincronización externa integrada por PR #98, acreditación integral pendiente. Consultar [plan](docs/PLAN.md), [trazabilidad](docs/TRAZABILIDAD.md), [evaluación](docs/EVALUACION.md), [informe técnico](INFORME.md) y [matriz E3](docs/MATRIZ_MODELOS_E3.md).

Los resultados históricos, costos energéticos parametrizados y medidas pendientes se resumen en [Recursos y costos E3-R02](docs/MATRIZ_MODELOS_E3.md#10-recursos-y-costos-e3-r02).

## Preparación (Windows PowerShell)
1. Obtener el [simulador oficial](https://github.com/NovitSoftware/academia2026-tp) en un directorio hermano `academia2026-tp`; usar revisión compatible con el contrato fijado en `pyproject.toml`. Levantar la planta en su directorio con `docker compose up -d`; verificar su LAN, broker y API. No levantar una segunda planta sobre redes/volúmenes habituales.
2. En este repo usar Python 3.12 como en CI. Instalar dependencias con constraints (ver [DevSecOps](docs/DEVSECOPS.md)). Preparar `.env` desde `.env.example` con contraseñas de administración/aplicación distintas. No versionar secretos.
3. Verificar Whisper con `python scripts/preparar_modelos_stt.py`. `PIA3_STT_MODELOS_DIR` apunta al directorio padre del modelo. Verificar que la imagen de Ollama fijada en Compose esté disponible localmente y que `PIA3_LLM_MODELOS` apunte al almacén Qwen3.5 2B Q8_0 con manifiestos y blobs preparados. Los montajes de modelos son de solo lectura y el runtime carga pesos locales.
4. Configurar `PIA3_ORDENES_CORPUS` con el ZIP oficial y `PIA3_ORDENES_CONFIG_DIR` con las credenciales vigentes de la Central (`credenciales.json`). Para un laboratorio, generar los tres roles con `python -m sistema.ordenes.central --credenciales <directorio>/credenciales.json --inicializar-credenciales`. Usar solo fuentes de hechos, registros comerciales y coordinaciones autorizadas. Si falta el ZIP, generarlo desde la revisión oficial con el comando de abajo. Configurar `PIA3_RAG_CORPUS_ID` con la identidad devuelta por la preparación para habilitar `buscar_manuales`.
5. Las migraciones 001–004 se aplican sobre un volumen nuevo. Si PostgreSQL ya tiene datos, hacer un backup probado y comprobar la extensión `vector` y los esquemas `memoria`, `rag` y `ordenes`. Aplicar solo las migraciones faltantes, en orden, con el rol administrador y el archivo montado bajo `/docker-entrypoint-initdb.d/`. Validar el acceso con el rol de aplicación. [Procedimiento de referencia](https://github.com/eduardoTrigo/eduardo-trigo/blob/ab94c409a4126b6f4839892026f50baef096c701/README.md#reproducir-la-evaluaci%C3%B3n-de-entrega-2).

```powershell
python scripts/preparar_corpus_rag.py --simulador ../academia2026-tp --commit ab65b95e911731351dba395817a74a8cc60da2b2 --salida data_runtime/corpus-oficial.zip
```

## Arranque operativo

Desde la raíz del alumno, con `.env` preparado y la LAN interna del simulador activo. `PLANTA_RED` debe coincidir con el prefijo del simulador. Para un laboratorio, usar otro nombre de proyecto y otra LAN para mantener separados sus volúmenes.

```powershell
docker compose config --quiet
docker compose config --services
docker compose up -d --build --wait
docker compose ps
docker compose logs --tail 50 agente-planta ordenes-operativo central-ordenes ollama-llm
```

Compose inicia agente, PostgreSQL, worker y Central de órdenes, y Ollama. Confirmar en los logs la conexión MQTT, el heartbeat, la carga de Whisper, la ingesta FTS y la residencia de Qwen. La comprobación de salud de Ollama consulta su catálogo. El worker verifica aparte el digest y la residencia en CPU, y reintenta la precarga cada 30 segundos tras un fallo mientras sigue transfiriendo B1.

### Almacén de Ollama en un volumen Docker

En Docker Desktop, usar este arranque si la lectura del almacén montado desde Windows demora la precarga. Preparar una sola vez un volumen nuevo con los pesos locales ya verificados. Usar como origen el mismo directorio que se configuró en `PIA3_LLM_MODELOS`.

```powershell
$modelos = (Resolve-Path ./data_runtime/modelos_llm).Path
$env:PIA3_LLM_VOLUMEN = 'pia3_modelos_llm'
$imagen = docker compose config --images | Where-Object { $_ -like 'ollama/ollama:*' }
docker run --pull never --network none --mount "type=bind,source=$modelos,target=/origen,readonly" --mount "type=volume,source=$env:PIA3_LLM_VOLUMEN,target=/destino" --entrypoint /bin/sh $imagen -ec 'test -z "$(ls -A /destino)" && cp -a /origen/. /destino/'
docker compose -f docker-compose.yml -f docker-compose.modelos-volumen.yml up -d --build --wait
```

Ollama monta el volumen externo en solo lectura. El nombre del volumen se puede fijar en `.env` para arranques siguientes. [Resultados del smoke](docs/EVALUACION.md#e2-r01--arranque-aislado).

### Contingencia sin LLM

En el proyecto identificado, detener los tres servicios de órdenes e inferencia que estén activos. Aplicar luego el archivo de contingencia al agente y a PostgreSQL, conservando los volúmenes.

```powershell
docker compose stop ordenes-operativo central-ordenes ollama-llm
docker compose -f docker-compose.yml -f docker-compose.contingencia.yml config --services
docker compose -f docker-compose.yml -f docker-compose.contingencia.yml up -d --build --wait agente-planta postgres
```

Whisper, el parte determinista, el heartbeat y la seguridad local siguen activos en contingencia. El diagnóstico, el despacho de órdenes y el procesamiento de cierres se retoman con el comando de arranque operativo. Para detener el proyecto, usar `docker compose stop`.

## Arquitectura y operación
[Diagrama fijo/agéntico y servicios](docs/ARQUITECTURA.md). El agente rutea voz, respuesta, sensores y cierres; Whisper local, B1 determinista y carril de seguridad independiente. El worker de órdenes usa LangChain/Qwen, RAG y reglas de dominio; PostgreSQL persiste checkpoints. Central autenticada: planificador, supervisor e inspector con acciones separadas. Ver [spec de órdenes](docs/specs/ORDENES_Y_CIERRES.md) y [procedimiento histórico de Central](https://github.com/eduardoTrigo/eduardo-trigo/blob/ab94c409a4126b6f4839892026f50baef096c701/README.md#central-de-%C3%B3rdenes-en-el-laboratorio-del-75). El procedimiento de laboratorio no es una autorización para aprobar órdenes.

MCP: `python -m sistema.mcp_server`. Tools de lectura y RAG: [spec](docs/specs/TOOLS_CONTEXTO_RAG.md). El runtime no lee `/api/verdad`. RAG FTS operativo, vectorial evaluado en laboratorio. Visión local y sincronización externa aún pendientes. No se utiliza inferencia en nube según EA-001. La futura central externa de sincronización solo recibe datos.

## Pruebas y corrector
```powershell
python -m pytest tests/ -q -rs
python -m ruff check src scripts tests
git diff --check
```
Preparar `PIA3_RAG_CORPUS` para evitar omisiones del corpus. Integraciones PostgreSQL, MQTT, MCP y simulador requieren entorno aislado y banderas según [DevSecOps](docs/DEVSECOPS.md). Corrector oficial únicamente en motor dedicado y descartable; ver [evaluación](docs/EVALUACION.md). No usar `docker compose down -v` ni `docker system prune` para pruebas.

## Fuentes y versiones
[TP oficial](https://github.com/NovitSoftware/academia2026-tp) · [Clases](https://github.com/NovitSoftware/academia2026-ejemplos) · [Decisiones y aclaración docente](docs/DECISIONES_TECNICAS.md). Los originales de la documentación están en `docs/archivo/ab94c40/` y en el [commit histórico](https://github.com/eduardoTrigo/eduardo-trigo/tree/ab94c409a4126b6f4839892026f50baef096c701). Los tags E2–E4 se crean únicamente después de acreditar sus requisitos.
