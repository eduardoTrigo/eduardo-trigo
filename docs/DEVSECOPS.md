# Integración continua y controles DevSecOps

[Issue #41](https://github.com/eduardoTrigo/eduardo-trigo-Novit2026/issues/41) · [Workflow PIA-3 CI](../.github/workflows/devsecops.yml)

El workflow se ejecuta en PR dirigidos a `main`, en push a `main` y mediante ejecución manual. Usa runners hospedados `ubuntu-24.04`, con `contents: read` y checkout sin persistir credenciales. Una nueva corrida cancela la anterior del mismo evento y ref. El workflow realiza integración continua. El despliegue queda fuera de la CI.

| Check | Controles | Plazo |
| --- | --- | --- |
| Pruebas y seguridad Python | Instalación y `pip check`, procedencia del contrato, Ruff, Bandit, pip-audit, corpus RAG y Pytest | 20 min |
| Detección de secretos | Gitleaks sobre el historial alcanzable de los refs del checkout y el HEAD del PR | 5 min |
| Configuración Docker Compose | Resolución de Compose con `.env.example`, con y sin el perfil `llm-experimental` | 5 min |

Cada check falla cuando uno de sus controles falla. En el job de Python, los controles independientes siguen ejecutándose cuando otro falla. Los tests requieren que la instalación y el corpus estén disponibles. CI usa valores de ejemplo y dobles. Los runners carecen de acceso a la planta local.

## Evidencia por cambio y por corrida

Un Issue documental valida su diff, fuentes, rutas, coherencia, tag y ausencia de cambios funcionales. El éxito de CI de una base registrada es evidencia de esa base. Los checks del PR y su revisión independiente corresponden al diff que se publique. [Auditoría #59](AUDITORIA_ENTREGA2.md)

Antes del commit de un Issue funcional, validar el diff final en un entorno equivalente a CI con las constraints vigentes. Ejecutar `tests/` con el corpus oficial, las integraciones que correspondan al cambio y `pip-audit` con los mismos parámetros y omisiones documentadas del workflow. Conservar el inventario, el JUnit y los resultados de los checks. Identificar omisiones adicionales, fallos y diferencias respecto de GitHub Actions antes del veredicto.

Para evaluaciones futuras, conservar el SHA del código, la imagen realmente usada, el pin instalado, la migración efectiva, el corpus y las huellas de modelos. El Compose resuelto y el estado de los contenedores se registran por separado. Controlar permisos de roles, montajes de solo lectura, límites, secretos redactados y aislamiento. Probar restauración sobre copias antes de pruebas disruptivas. El corrector exige un motor Docker dedicado, aislado y descartable para las corridas que pueden afectar contenedores o datos. Verificar endpoint, socket del simulador, alcance por etiqueta y destinos de `down -v` antes de una ejecución autorizada. [Preflight del corrector](AUDITORIA_ENTREGA2.md#preflight-del-corrector-oficial)

## Dependencias y herramientas

El entorno de CI usa Python 3.12 y pip 26.3. [Las constraints operativas](../requirements/runtime-constraints.txt) conservan las versiones efectivas de runtime. [Las constraints de CI](../requirements/ci-constraints.txt) fijan las versiones de Pytest y de las herramientas de análisis y build. Los marcadores identifican las dependencias exclusivas de Windows. El runner cachea descargas de pip según el manifiesto y ambos archivos. El proveedor del runner mantiene la revisión de mantenimiento de Python 3.12. Estas constraints fijan versiones, mientras que el índice distribuye las ruedas para cada plataforma. El Dockerfile aplica las constraints operativas. La evaluación de Entrega 1 coteja lo instalado y `pip check` en la imagen Linux. [Evaluación final](EVALUACION_FINAL_ENTREGA1.md#imagen-y-entorno)

`planta-contrato` 0.2.0 se fija en `pyproject.toml` al SHA `ab65b95e911731351dba395817a74a8cc60da2b2`, el instalado en el entorno que validó esta base. El workflow comprueba URL, subdirectorio, tipo de VCS y commit con los metadatos de instalación. Para actualizar el contrato, cotejar los tópicos, modelos y payloads con el simulador correspondiente. El SHA del corpus se controla de forma independiente y ambos coinciden en esta revisión.

La CI rechaza versiones retiradas del índice, aunque todavía carezcan de un aviso en PyPI. PyAV pasa del 18.1.0 retirado por un defecto de memoria al 18.1.1. PyAV procesa el audio entregado a faster-whisper. Se conserva faster-whisper 1.2.1 y su configuración. [Versión retirada](https://pypi.org/project/av/18.1.0/) · [Versión corregida](https://pypi.org/project/av/18.1.1/)

En el PR #66, `pip-audit` identificó 30 avisos en `filelock==4.2.12`, un pin anterior al PR, instalado por la cadena `faster-whisper==1.2.1` → `huggingface-hub==2.4.0` → `filelock`. PyPI indica `4.3.0` como corrección para los 30 avisos, incluidos CVE-2026-144352, CVE-2026-144336 y CVE-2026-144404. El wheel de `4.3.0` publicado por `tox-dev/filelock` requiere Python 3.11 o posterior y no fue retirado del índice. `huggingface-hub==2.4.0` admite `filelock>=3.10.0`. Se cambió únicamente ese pin operativo. La aceptación semántica del diagnóstico y reviewer de E2-06B sigue pendiente. [Corrida del PR](https://github.com/eduardoTrigo/eduardo-trigo/actions/runs/47577231260/job/145853253097) · [Versión correctiva](https://pypi.org/project/filelock/4.3.0/) · [Evidencia E2-06B](VALIDACION_LLM_LOCAL.md#consolidación-semántica-en-desarrollo)

En el Issue #43, la auditoría de la imagen identificó seis avisos distintos en pip 25.0.1 heredado de la base. El Dockerfile fija pip 26.3 antes de instalar el proyecto. El inventario de la imagen se audita por separado de las herramientas de CI. [Evaluación de Entrega 1](EVALUACION_FINAL_ENTREGA1.md#imagen-y-entorno)

### Ejecución local

Con un entorno virtual Python 3.12 activo y autorización para instalar las herramientas:

```bash
python -m pip install -c requirements/ci-constraints.txt pip
python -m pip install --build-constraint requirements/ci-constraints.txt \
  -c requirements/runtime-constraints.txt -c requirements/ci-constraints.txt \
  -e '.[dev]' ruff bandit pip-audit setuptools
python -m pip check
mkdir -p tmp/ci
python -m pip list --format=json > tmp/ci/versiones.json
python -m ruff check src scripts tests
python -m bandit -r src scripts -q -f json -o tmp/ci/bandit.json
python -m pip_audit --local --skip-editable --progress-spinner off --format json \
  --desc off --timeout 20 --output tmp/ci/pip-audit.json
docker compose --env-file .env.example config --quiet
docker compose --env-file .env.example --profile llm-experimental config --quiet
```

En PowerShell usar una sola línea por comando o el continuador de PowerShell. Para Compose, usar una sesión con variables de planta y credenciales ausentes del entorno. La resolución valida interpolación y estructura. La disponibilidad de redes, bind mounts, imágenes y servicios se comprueba en un ensayo aislado.

### Corpus y suite habitual

La CI descarga en un checkout separado solo el commit oficial `ab65b95e911731351dba395817a74a8cc60da2b2` y los blobs de las cuatro fuentes del exportador. La identidad documental esperada es `83cfec46e9d62b88fcf0ee2767f794fa0fd64ce7277ad41e1d0ccfd20991d1a2`. El exportador valida el manifiesto y las huellas antes de escribir el ZIP. El SHA binario del ZIP puede depender del compresor. El checkout y el paquete quedan en el directorio temporal del runner. Los artifacts publican únicamente resultados técnicos.

```bash
python scripts/preparar_corpus_rag.py --simulador ../academia2026-tp \
  --commit ab65b95e911731351dba395817a74a8cc60da2b2 --salida tmp/ci/corpus.zip
export PIA3_RAG_CORPUS="$PWD/tmp/ci/corpus.zip"
python -m pytest tests/ -q -rs --junitxml=tmp/ci/pytest-local.xml
```

El exportador requiere una ruta de salida nueva. En PowerShell, configurar la variable con `$env:PIA3_RAG_CORPUS = (Resolve-Path tmp/ci/corpus.zip).Path`. Mantener desactivadas las variables de integración para reproducir la suite habitual. [Fuentes del corpus](SPEC_RAG_INDEXACION.md)

| Modalidad | Alcance |
| --- | --- |
| Suite habitual | MQTT, STT, seguridad, partes, B1, memoria, MCP, RAG y runtime con pruebas locales y dobles. Las pruebas de metadatos RAG usan el corpus oficial. |
| Integraciones optativas | PostgreSQL y pgvector por `PIA3_POSTGRES_INTEGRATION`, `PIA3_RAG_INTEGRATION` y `PIA3_RETRIEVAL_INTEGRATION`. MCP Docker por `PIA3_MCP_DOCKER_IMAGE`. Tools con simulador por `PIA3_TOOLS_INTEGRATION`. |
| Evaluación oficial | Los dos escenarios obligatorios y la rúbrica de Novit en el laboratorio aislado del Issue #43. |
| Modelos reales | Ensayos explícitos de STT, Qwen y BGE-M3 en laboratorio. Los pesos y la inferencia se preparan fuera de CI. |

Los casos omitidos figuran como `skipped` en Pytest. Las integraciones se ejecutan con las instrucciones de sus especificaciones y con servicios aislados. [Integración PostgreSQL](../README.md#pruebas-de-integración-y-persistencia-aisladas) · [MCP](SPEC_MCP.md) · [Evaluación STT](VALIDACION_STT_SEGURIDAD.md)

### Pesos STT

`python scripts/preparar_modelos_stt.py` verifica localmente los cuatro archivos de `small`. Seleccionar `--modelo base` para verificar la alternativa. El script acepta `--destino` o `PIA3_STT_MODELOS_DIR` como directorio padre. Los archivos válidos se reutilizan. La opción explícita `--descargar` prepara archivos faltantes antes del arranque, valida SHA-256 y publica cada archivo tras verificarlo. Un archivo existente incorrecto hace fallar la preparación y se conserva para revisión. El agente monta los pesos en solo lectura y arranca en modo offline. Los tests del script usan contenido sintético. [Preparación STT](VALIDACION_STT_SEGURIDAD.md)

## Lectura de informes y corrección de hallazgos

El artifact `pia3-controles-python` dura siete días. Incluye el inventario de versiones, Bandit JSON, pip-audit JSON y un JUnit en el que se conservan nombres de casos, estados y duraciones. Los informes excluyen texto capturado de las pruebas, mensajes de aserciones, fragmentos del corpus y snippets de Bandit. El JUnit se genera incluso cuando pytest devuelve un error de pruebas. Los informes locales completos quedan en `tmp/` para diagnóstico.

- **Ruff** aplica E4, E7, E9 y F para revisar imports, sintaxis, variables y errores de Python. El estilo general queda a cargo de la revisión humana.
- **Bandit** examina `src/` y `scripts/` con todos los niveles. Los `nosec` específicos cubren Git con argumentos separados y SHA validado, SQL que interpola solo constantes y parametriza entradas, HTTPX con plazo exterior y la URL HTTPS fija del preparador STT. Las alertas nuevas y los errores de análisis hacen fallar el job.
- **pip-audit** consulta avisos de PyPI para el entorno instalado. El código editable del alumno se cubre con Bandit y pruebas. El contrato Git no tiene una distribución pública correlacionable y se verifica por procedencia y SHA. El informe documenta ambas omisiones y el workflow falla ante cualquier omisión adicional. El resultado cubre avisos publicados para las dependencias de Python en el momento de la consulta.
- **Gitleaks** usa el binario CLI 8.30.0, con el SHA-256 oficial del archivo Linux fijado en el workflow. No necesita una licencia ni secretos de Actions. Para reproducirlo localmente en un checkout completo, usar `gitleaks git --log-opts='--all --full-history -m' --redact=100 --no-banner` con el binario de la plataforma verificado. La salida redacta coincidencias. Cada PR escanea los commits de su historia y los diffs del merge sintético frente a sus padres. [Release oficial](https://github.com/gitleaks/gitleaks/releases/tag/v8.30.0)

Ante una vulnerabilidad, identificar el aviso, la versión afectada, la cadena directa o transitiva y la exposición en PIA-3. Aplicar el cambio compatible más pequeño, repetir el análisis y correr las pruebas afectadas. Una excepción temporal requiere revisión humana, ID del aviso, alcance, razón, responsable y fecha de revisión. Los cambios amplios se tratan en un Issue dedicado.

Mantener `.env`, credenciales, datos operativos, audios, logs, bases y pesos fuera de Git y del contexto Docker. `.env.example` usa identificadores de ejemplo y contraseñas vacías. Ante un hallazgo de Gitleaks, compartir solo la regla, ubicación y commit, y acordar con el responsable la remediación.

## Revisión y protección de main

Se recomienda exigir PR, revisión y los tres checks anteriores en la protección de `main`, después de verificar los nombres en la primera corrida de Actions. Verificar en un PR la creación de artifacts con éxito y con fallo de Pytest, conservar los permisos de solo lectura y comprobar la cancelación de corridas obsoletas. Probar la ejecución manual cuando el workflow esté disponible en la rama predeterminada. Activar la protección exige autorización humana.
