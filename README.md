# PIA-3 — Academia Novit 2026

Sistema de planta de inyección con parte de recorrida por voz, alertas, órdenes de mantenimiento, cierre y certificación. Usa Python, LangChain, MQTT, MCP, PostgreSQL 16 con pgvector y SQLite. La inferencia es local, con 4 CPU y hasta 8 GB asignados a planta, sin GPU.

**Evaluación final E4:** `e305e47` obtuvo **72,6/100**, cero eliminatorias y 242 mensajes válidos en los siete escenarios oficiales, incluido `libre` durante 48 h simuladas. La acreditación de los requisitos manuales es parcial. [Resultados y alcance](docs/EVALUACION.md#e4-r04--evaluación-y-cierre-documental)

## Requisitos

Git, Docker Engine para contenedores Linux o Docker Desktop en modo Linux, y el plugin Docker Compose v2. La configuración se comprobó con Compose 2.35.1. La primera instalación requiere internet y espacio para imágenes y pesos. La preparación se ejecuta dentro de Docker y usa la revisión oficial local para el corpus. El corrector oficial tiene sus propios requisitos de Python.

## Primera instalación

Clonar ambos repositorios en el mismo directorio padre. Si ya está levantado el simulador de la revisión indicada en la red oficial, continuar desde el clon del alumno.

```bash
git clone https://github.com/NovitSoftware/academia2026-tp.git
git -C academia2026-tp checkout --detach d361e2d13c64fb1c76e83a1bad54b6003af4f58e
docker compose -f academia2026-tp/docker-compose.yml up -d --build broker enlace sim visor
git clone https://github.com/eduardoTrigo/eduardo-trigo.git
cd eduardo-trigo
```

Ejecutar **un comando de preparación** desde el clon del alumno. En Linux o una terminal POSIX de Docker Desktop, usar el UID y GID de quien administra el clon para que pueda leer los archivos privados generados.

```bash
docker compose -f docker-compose.preparacion.yml run --rm --build --user "$(id -u):$(id -g)" preparar
```

En PowerShell con Docker Desktop, usar el siguiente comando.

```powershell
docker compose -f docker-compose.preparacion.yml run --rm --build preparar
```

La preparación crea `.env` con dos contraseñas independientes, instala Whisper small `536b066`, materializa Qwen3.5 2B Q8_0 con el manifiesto `0689d44085e06d165161a8a9a1731344278cfb5aade63a3c3dbdb48ab54b130a` y exporta el corpus desde `ab65b95e911731351dba395817a74a8cc60da2b2`, ancestro de la revisión del simulador. Si el simulador está en otra carpeta, fijar `PIA3_SIMULADOR_DIR` antes de ejecutar el comando. `.env` fija `PLANTA_RED=planta` para las redes `planta-lan` y `planta-control`.

Se generan credenciales **locales de ensayo** para planificador, supervisor e inspector. La Central lee sus huellas. Los Bearers iniciales quedan en `data_runtime/central-bearers.json`, fuera de los montajes de ejecución. Las credenciales vencen 24 horas después de su generación. Conservar el archivo en un directorio privado. Las coordinaciones y los registros comerciales requieren comprobantes autorizados. El worker admite un `fuentes.json` ausente como un conjunto vacío. [Renovación de credenciales](#renovación-de-credenciales-de-ensayo)

La preparación verifica los recursos existentes y omite sus descargas. Conserva `.env` y `credenciales.json` si ya existen. Si un digest o una configuración difieren, informa el error para que el operador revise el recurso. Para una instalación nueva, dejar que el comando genere `.env` a partir de `.env.example`.

## Arranque y comprobación

```bash
docker compose up -d --build
docker compose ps
docker compose logs --tail 60 agente-planta ordenes-operativo central-ordenes ollama-llm receptor-e3
```

La primera ejecución obtiene las imágenes fijadas de PostgreSQL y Ollama si faltan. PostgreSQL aplica `001` a `005` en un volumen nuevo. El worker y la Central esperan la disponibilidad de PostgreSQL. El worker verifica y precarga Qwen en segundo plano mientras continúa el ingreso de B1. El receptor externo usa un volumen propio en `planta-control`, accesible desde la planta por el proxy oficial. Consultar la migración explícita si se reutiliza un volumen de PostgreSQL antiguo. [Migración 005](docs/EVALUACION.md#migración-y-consulta-en-el-laboratorio-existente)

1. Abrir el visor oficial en `http://localhost:8080`. Confirmar una conexión MQTT y un latido en el log del agente.
2. Enviar una recorrida de voz legítima desde el operador y comprobar que la tablet reciba el parte o una solicitud de aclaración. Usar una entrada de ensayo de seguridad si se necesita comprobar una alerta local.
3. Verificar en los logs la carga de Whisper, la ingesta FTS, la residencia de Qwen y el arranque del receptor. El heartbeat también informa `enlace_ok` y `pendientes_sincronizar`.

## Detención, recuperación y uso offline

`docker compose stop` conserva los datos. Con las imágenes, redes y recursos ya preparados, usar este comando para volver a arrancar.

```bash
docker compose up -d --no-build --pull never
```

Los pesos y el corpus permanecen en `data_runtime/` en el host, fuera de los volúmenes descartables del corrector. Se montan en solo lectura durante el funcionamiento. El siguiente comando verifica los recursos preparados sin descargarlos.

```bash
docker compose -f docker-compose.preparacion.yml run --rm --pull never preparar --solo-verificar
```

### Almacén Ollama en un volumen Docker

Si el bind del host penaliza la carga en Docker Desktop, copiar una vez el almacén ya verificado a un volumen vacío. Ejecutar estos comandos en una terminal POSIX desde el clon del alumno.

```bash
docker volume create pia3_modelos_llm
docker run --rm --pull never --network none --entrypoint /bin/sh \
  -v "$(pwd)/data_runtime/modelos_llm:/origen:ro" -v "pia3_modelos_llm:/destino" \
  pia3-preparacion:local -ec 'test -z "$(ls -A /destino)" && cp -a /origen/. /destino/'
docker compose -f docker-compose.yml -f docker-compose.modelos-volumen.yml up -d --build
```

`PIA3_LLM_VOLUME_NAME` identifica el volumen externo, con valor predeterminado `pia3_modelos_llm`. Para usar ese volumen con el corrector, que lee únicamente `docker-compose.yml`, configurar también `PIA3_LLM_MOUNT_TYPE=volume` y `PIA3_LLM_MODELOS=modelos_llm_local` en el entorno del corrector, después de la preparación estándar.

### Contingencia sin LLM

```bash
docker compose stop ordenes-operativo central-ordenes ollama-llm
docker compose -f docker-compose.yml -f docker-compose.contingencia.yml up -d --no-build --pull never
```

Quedan activos Whisper, partes, alertas, heartbeat, PostgreSQL y el receptor. Para recuperar la operación completa, ejecutar Compose con el archivo base.

## Renovación de credenciales de ensayo

La vigencia de 24 h empieza al generar las credenciales. Preparar tres Bearers distintos de 64 caracteres hexadecimales en minúsculas con un generador criptográfico y guardarlos en un gestor privado. Introducirlos solo en los prompts ocultos del inicializador interactivo. Reservar una ventana para reiniciar la Central y conservar los datos de órdenes y cierres.

En PowerShell, desde el clon instalado, usar el proyecto Compose que está efectivamente en servicio. El ejemplo usa el directorio estándar de preparación. Si `PIA3_ORDENES_CONFIG_DIR` fue configurado, usar la ruta de origen que monta la Central en `/operacion`. El contenedor de preparación monta el clon en `/instalacion`. La Central monta `/operacion` en solo lectura y carga `/operacion/credenciales.json` al iniciar.

```powershell
$proyecto = '<proyecto Compose en servicio>'
$rotacion = [guid]::NewGuid().ToString('N')
$runtime = (Resolve-Path ./data_runtime).Path
$operacion = (Resolve-Path ./data_runtime/ordenes-config).Path
$nuevo = Join-Path $runtime "credenciales-$rotacion.nuevas.json"
$respaldo = Join-Path $runtime "credenciales-$rotacion.anteriores.json"
$actual = Join-Path $operacion 'credenciales.json'
docker --context desktop-linux compose -f docker-compose.preparacion.yml run --rm --no-deps --pull never `
  --entrypoint python preparar -m sistema.ordenes.central `
  --credenciales "/instalacion/data_runtime/credenciales-$rotacion.nuevas.json" --inicializar-credenciales
if ($LASTEXITCODE -ne 0) { throw 'El alta de credenciales no terminó correctamente' }
try {
    [System.IO.File]::Replace($nuevo, $actual, $respaldo)
} catch {
    throw 'El reemplazo falló. Revisar los permisos y las rutas antes de reiniciar la Central.'
}
docker --context desktop-linux compose -p $proyecto restart central-ordenes
if ($LASTEXITCODE -ne 0) { throw 'La Central no reinició correctamente' }
```

El reemplazo conserva una copia privada de las huellas anteriores. Las rutas del ejemplo están en el mismo volumen del host. Si falla el reemplazo o el reinicio, revisar la configuración y el estado de Central antes de seguir. Mantener los Bearers en el gestor privado y excluirlos del montaje `/operacion`. El archivo `central-bearers.json` original conserva los tokens de la primera instalación.

Verificar cada Bearer nuevo mediante la consulta de solo lectura desde el propio contenedor. Esperar HTTP 200 para los nuevos y, si aún se dispone de alguno anterior, 401 para el anterior. Este comando muestra únicamente el código HTTP.

```powershell
docker --context desktop-linux compose -p $proyecto exec central-ordenes python -c "from getpass import getpass; from http.client import HTTPConnection; c=HTTPConnection('127.0.0.1',8183,timeout=5); c.request('GET','/api/ordenes',headers={'Authorization':'Bearer '+getpass('Bearer de ensayo: ')}); print(c.getresponse().status)"
```

La renovación se documentó a partir de las interfaces y montajes existentes. Su ejecución integral real queda sin acreditar.

## Corrector oficial

El siguiente comando directo reproduce la referencia histórica E3. Usarlo en un motor dedicado y descartable con los puertos del simulador libres. El corrector reemplaza el proyecto oficial `planta` y elimina los volúmenes del proyecto del alumno entre escenarios. Desde el clon del alumno, conservar `.env` y `data_runtime/` preparados como arriba, y ejecutar con el Python del corrector oficial (3.11 o superior, con `httpx` y `pyyaml`). Para E4 usar el lanzador con preflight.

```bash
python ../academia2026-tp/correccion/corregir.py --repo . --alumno "Eduardo Trigo" --escenarios tormenta-perfecta sin-luz contratista fuga-sin-enlace --rapida 1800 --gracia 60 --salida data_runtime/evaluacion-e3
```

El corrector construye ambos proyectos y arranca su propio simulador. Si ya están preparadas las imágenes de ambos proyectos en el motor dedicado, admite `--sin-construir`. Conservar los resultados privados fuera de Git. [Evaluación y evidencias](docs/EVALUACION.md)

## Evaluación y operación de E4

Desde la raíz y con el entorno de desarrollo activo, ejecutar `python -m scripts.evaluar_e4 reducida --salida tmp/e4-reducida`. Usar una ruta nueva y preparar `PIA3_RAG_CORPUS` para cubrir las pruebas con documentación oficial. La evaluación integral usa la imagen ya construida y admite un motor dedicado o la planta oficial existente en Docker Desktop Linux con `--planta-existente`. Este último fue el modo verificado desde un clon limpio del mismo host. Se requiere Internet para la preparación inicial. La reproducción en otro equipo físico y la equivalencia de puntajes quedan sin verificar. [Comandos, SLO y rollback](docs/EVALUACION.md#e4-r03--evaluación-y-producción)

## Alcance actual

La planta recibe voz y eventos por MQTT, procesa alertas y partes localmente con Whisper, y usa LangChain, Qwen y búsqueda FTS para los carriles asistidos. PostgreSQL y SQLite conservan el estado operativo. El receptor externo E3 sincroniza metadatos de eventos por el enlace de planta. La inferencia local permite mantener el carril de seguridad durante el corte. Las decisiones de órdenes, cierres y certificaciones conservan las autoridades de dominio y los roles humanos. [Arquitectura](docs/ARQUITECTURA.md) · [Informe](INFORME.md) · [DevSecOps](docs/DEVSECOPS.md)

La visión permanece desactivada. En E4, F3 obtuvo 0 %, G1 quedó sin datos y G2/G3 estaban inactivos en el corrector. B1 alcanzó 46,5 % y D2 25 %. Quedan abiertos los recorridos manuales integrales, los SLO de 24 h, la calidad por tarea y el costo eléctrico. La fecha límite oficial fue el 9/12/2026. [Trazabilidad y alcance de la entrega](docs/TRAZABILIDAD.md)

### Mediciones de referencia E3

La campaña histórica de cuatro escenarios obtuvo 77,5/100. En la validación separada de instalación limpia `b5f6768`, `fuga-sin-enlace` obtuvo 73,4/100 sobre 63 de 93 puntos evaluables. Son campañas de alcance distinto.

| CPU máxima muestreada | RAM máxima muestreada | Trazas importadas | Eventos externos |
|---:|---:|---:|---:|
| 2,89 núcleos | 3,99 GiB | 1.364 | 49 |

97 muestras completas de los cinco servicios de planta; receptor externo y simulador excluidos. Los picos instantáneos no están garantizados. Ver [evaluación E3](docs/EVALUACION.md#e3-r04--resultados-consolidados).
