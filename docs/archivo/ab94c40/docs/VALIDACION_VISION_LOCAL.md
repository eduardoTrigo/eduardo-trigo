# Validación visual local · Issue #69

Los ensayos de modelos del #69 están cerrados. La aceptación funcional visual sigue abierta y el proveedor permanece deshabilitado para operación. Las secciones intermedias conservan el estado de cada ronda. [Estado consolidado](#cierre-de-los-ensayos-y-alcance-de-publicación)

## Inventario en frío

El 6 de diciembre de 2026 se leyó el almacén de cada variante del #65. Coincidieron los manifiestos por etiqueta y por digest, y el tamaño y SHA-256 de los seis blobs por variante. El formato declarado es GGUF, familia `qwen35`, y versión mínima declarada 0.30.0. Los tamaños suman los blobs referenciados, incluido el proyector. La versión 0.40.19 corresponde al motor medido en el #65. En el #69, Docker Desktop Linux no respondió al preflight y el motor quedó sin verificar por HTTP. [Historial de modelos](VALIDACION_LLM_LOCAL.md#benchmark-por-digest-e2-06b)

| Variante y etiqueta local | Manifiesto SHA-256 | Pesos SHA-256 | Bytes |
| --- | --- | --- | ---: |
| 2B Q4_K_M · `qwen3.5:2b-q4_k_m` | `1e2d21a4f03ab9e4a9c1976a4b7e88f21de61d65f2c5485d8fde8942be73f1e7` | `20cb277f0967ace47b0b5d5658e5e494a88937f7378b74b5a266496400938f4c` | 1.945.781.358 |
| 2B Q8_0 · `qwen3.5:2b` | `0689d44085e06d165161a8a9a1731344278cfb5aade63a3c3dbdb48ab54b130a` | `e8bf47d40c5ba68baf8f3e503ee36710da6e8641cb0a670a508cff5b3f0cfbf7` | 2.683.396.812 |
| 4B Q4_K_M · `qwen3.5:4b-q4_k_m` | `d8b0f5e9760cd1682034f292d7ef72ec46f432149be0df7574bf2d6e92e38c04` | `a9d0a3e1d8c91732a3812becd31f8d4a8ff57414903f226306069f0437e2ac50` | 3.324.173.934 |

El proyector de ambos 2B suma 671.372.768 bytes y su SHA-256 es `5ddf560e34046fd958b2576324f2a9b57d70f297afe6526958d60a23f3bfc20b`. El del 4B suma 675.569.120 bytes, con SHA-256 `e56a899b1540860385465756dd308c84417410b94dbc1c380adffd20a921ca60`. La aptitud de cada par para procesar una imagen y devolver JSON estructurado queda pendiente de ensayo. El 2B Q4_K_M va primero por tamaño, seguido por el control Q8_0 si el primer ensayo resulta útil. El 4B queda condicionado por carga, latencia y RAM agregada.

## Reproducción

El manifiesto privado `evaluacion-visual.v1` tiene una partición, un etiquetador y un conjunto de muestras. Cada muestra incluye `id`, `origen` con identificador de incidente y hashes de la foto de origen y de la versión evaluada, permiso local, categoría, archivo relativo, snapshot `CasoDiagnostico`, `TrabajoVision` obtenido por la preparación B1, etiqueta `ObservacionVisualLocal` y estado esperado. El índice `origenes_otra_particion` permite cotejar la separación sin abrir etiquetas o imágenes de la otra partición. Antes de ejecutar la reserva, usar `--ficha` para fijar configuración, prompt, esquema, presupuesto, criterios y huellas del arnés y validadores. El etiquetador independiente entrega el hash del manifiesto reservado. La corrida requiere `--particion reserva`, `--congelado`, `--sha-reserva` y `--autorizacion-reserva`. Mantener manifiestos, fotos y JSONL de resultados dentro de un directorio privado ignorado por Git. [Arnés](../scripts/evaluar_vision_local.py)

La comparación exacta por muestra usa calidad, pertinencia, estado, componente y evaluación estructural, zona y fundamento visibles, contradicción, incertidumbre, abstención y conjunto de hallazgos. Incluye tipo, severidad, certeza, ubicación y lectura cuando corresponda. Zona, fundamento, ubicación y lectura se comparan después de normalizar mayúsculas y espacios extremos. Una paráfrasis puede contar como diferencia. La revisión humana de fundamento de la reserva debe mantener los criterios congelados. Informar porcentajes por separado para respuestas válidas y aciertos sobre intentos. Reportar también graves omitidos, falsos descartes, falsas alarmas y abstenciones. Una respuesta vacía, inválida o tardía cuenta sobre el denominador total. [Puertas del protocolo](PROTOCOLO_MODELOS_LOCALES.md#orden-de-los-ensayos)

Antes de medir calidad, ensayar dos fotos de desarrollo acreditadas del mismo equipo con estados visuales distintos. Comprobar `vision`, versión y resolución por digest en `/api/show`. Confirmar que se reciben imágenes, que las observaciones estructuradas cambian conforme a la escena y que el resultado llega dentro de 15 segundos. Etiquetar pruebas sintéticas como técnicas. Usar fotos locales autorizadas de las cinco clases y daño estructural para la aceptación visual, incluidos controles insuficientes, ajenos y adversariales. Los tiempos se miden con reloj monotónico. Para el replay de evidencia se usa el corte del snapshot original como instante de aplicación.

Registrar un caso por reinicio del motor para `--fase fria`. Antes de `--fase caliente`, verificar que el mismo artefacto ya reside en el motor y conservar la evidencia de residencia para esa serie. El arnés informa por categoría la latencia del adaptador y la del replay desde la lectura local del archivo hasta el Context Builder. El replay consume el snapshot de un trabajo ya preparado. Las pruebas del consumidor cubren por separado la lectura del parte y el acceso a SQLite B1. Los contadores de CPU y RAM agregada se recogen fuera del arnés y acompañan su salida privada.

```powershell
.\.venv\Scripts\python.exe scripts/evaluar_vision_local.py --perfil tmp/i69-evidencias/perfil-2b-q4_k_m.json --almacen tmp/i65-ollama-lab/q4-k-m/modelos
```

### Laboratorio propuesto para autorización

Usar un daemon identificado y verificado como aislado. Reutilizar imágenes locales por ID y `--pull never`. El motor es el ID `sha256:3b49fee2c2c39e1e57d90927cbf5eab16f5e9682ee45c6f5181887854c9fdc49` verificado en el #65. Confirmar el ID de la imagen PIA-3 preexistente y sus dependencias contra constraints antes de arrancar el cliente. El plan inicial usa dos contenedores, 3 CPU y 5.000.000.000 bytes en conjunto, sin dispositivos GPU ni swap por encima de la memoria indicada. El cliente comparte el espacio de red aislado del motor, que solo tiene loopback. Los pesos, código y entradas se montan en solo lectura. Las salidas se escriben bajo una ruta nueva del #69. No hacen falta el broker, Docker socket ni volúmenes de planta.

```powershell
docker --context $ctx69 image inspect $imgOllama69 $imgPia69
docker --context $ctx69 create --name $motor69 --label pia3.issue=69 --pull never --network none `
  --cpus 2 --memory 4000000000 --memory-swap 4000000000 `
  --mount "type=bind,source=$almacen69,target=/modelos,readonly" `
  -e OLLAMA_MODELS=/modelos -e OLLAMA_HOST=127.0.0.1:11434 -e OLLAMA_NOPRUNE=1 `
  -e OLLAMA_NO_CLOUD=1 -e OLLAMA_NUM_PARALLEL=1 -e OLLAMA_MAX_LOADED_MODELS=1 $imgOllama69 serve
docker --context $ctx69 start $motor69
docker --context $ctx69 create --name $cliente69 --label pia3.issue=69 --pull never --network "container:$motor69" `
  --cpus 1 --memory 1000000000 --memory-swap 1000000000 `
  --mount "type=bind,source=$almacen69,target=/modelos,readonly" `
  --mount "type=bind,source=$src69,target=/codigo/src,readonly" `
  --mount "type=bind,source=$scripts69,target=/codigo/scripts,readonly" `
  --mount "type=bind,source=$entradas69,target=/entradas,readonly" `
  --mount "type=bind,source=$salidas69,target=/salidas" `
  -e PYTHONPATH=/codigo/src $imgPia69 python /codigo/scripts/evaluar_vision_local.py `
  --perfil /entradas/perfil.json --almacen /modelos --manifiesto /entradas/desarrollo.json `
  --fotos /entradas/fotos --salida /salidas/capacidad.jsonl --autorizacion $permiso69
docker --context $ctx69 inspect $motor69 $cliente69
docker --context $ctx69 start --attach $cliente69
docker --context $ctx69 stop $motor69
```

`$almacen69` apunta inicialmente a `tmp/i65-ollama-lab/q4-k-m/modelos`. `$src69` y `$scripts69` son los directorios de este checkout. `$entradas69` y `$salidas69` son rutas absolutas nuevas y aisladas bajo `tmp/`. Verificar con `inspect` los límites, red, montajes y ausencia de GPU/puertos antes del inicio de inferencia. Registrar `docker stats` de ambos contenedores durante el intento, además del total de la cuota. Detener los contenedores identificados por nombre y etiqueta y conservarlos con sus informes. La convivencia con STT y seguridad requiere una corrida posterior con presupuesto agregado y conexiones únicamente a servicios aislados, una vez establecida la capacidad básica.

## Cierre técnico para revisión

La rama `feat/69-local-multimodal-vision` empezó limpia. `HEAD`, upstream y `main` local y remota coincidieron con `0130be0b6f921fbddbacf6bfbd501ee73b119dd1`, merge del PR #68. El tag `v1.0.0-entrega1` apunta a `2d17e290dfa4ad0cf5e267fa732542aaeeb1451b`. El preflight encontró Python 3.12.10, espacio disponible de 24,0 GB en C: y 1,20 TB en L: y Docker Compose v2.35.1. El servicio Docker Desktop estaba detenido. El corpus oficial de pruebas se verificó con identidad `83cfec46e9d62b88fcf0ee2767f794fa0fd64ce7277ad41e1d0ccfd20991d1a2`. [Base remota](https://github.com/eduardoTrigo/eduardo-trigo/commit/0130be0b6f921fbddbacf6bfbd501ee73b119dd1) · [Issue](https://github.com/eduardoTrigo/eduardo-trigo/issues/69)

El cambio incluye los contratos visuales y Ollama compartidos, el adaptador de visión, la frontera B1, los consumidores de contexto y workflow, la guarda del adaptador histórico, el arnés y sus pruebas. El recorrido parte del evento B1, verifica el parte confirmado y el binario, consume un intento local y revalida el snapshot y la revisión antes de entregar la observación. Los resultados se pueden serializar en el checkpoint. La proyección del riesgo conserva el veto y la precedencia de la inspección sin cambiar las cinco reglas, las migraciones ni los mensajes del contrato. [Implementación](../src/sistema/vision_ollama.py) · [Frontera](../src/sistema/vision_evidencia.py) · [Workflow](SPEC_WORKFLOW_ORDENES.md)

| Área | Archivos del diff |
| --- | --- |
| Ollama e identidad | `ollama_contratos.py`, `part_ollama.py`, `ordenes/configuracion_modelo.py`, `ordenes/diagnostico_ollama.py` |
| Visión y consumidores | `vision_modelos.py`, `vision_evidencia.py`, `vision_ollama.py`, `vision_nvidia.py`, `context_builder.py`, `ordenes/workflow_modelos.py` |
| Evaluador y pruebas | `scripts/evaluar_vision_local.py`, `tests/test_vision_ollama.py`, `tests/test_ordenes/test_aprobacion.py` |
| Documentación | `README.md`, `INFORME.md`, `DECISIONES_TECNICAS.md`, `PLAN_ENTREGA2.md`, `PROTOCOLO_MODELOS_LOCALES.md`, `SPEC_VISION_NVIDIA.md`, `SPEC_WORKFLOW_ORDENES.md`, `TRAZABILIDAD_ENTREGA2.md` y este informe |

El Enunciado y el Anexo 2 establecen las clases visuales, la revisión estructural y los límites de recursos. EA-001 fija el lugar de inferencia. D1 exige mantener B-101 en revisión en `fuga-sin-enlace`, y la alerta de seguridad conserva su eliminatoria independiente. El contrato oficial define los mensajes y destina `/api/verdad` a evaluación. Las clases 7 y 8 aportan la matriz por capacidad y el criterio de ejecutar cerca del dato. [EA-001](ACLARACIONES_ACADEMICAS.md) · [Rúbrica fijada](https://github.com/NovitSoftware/academia2026-tp/blob/d361e2d13c64fb1c76e83a1bad54b6003af4f58e/correccion/rubrica.yaml) · [Contrato fijado](https://github.com/NovitSoftware/academia2026-tp/blob/d361e2d13c64fb1c76e83a1bad54b6003af4f58e/docs/contrato.md)

La revisión independiente detectó una aserción desplazada, el inicio tardío del plazo en el consumidor B1, un digest malformado de `/api/ps` que eludía la clasificación, y omisiones en congelación, privacidad y conteo del arnés. El diff corrigió los hallazgos. La comprobación final del revisor reprodujo con un doble y el Context Builder real una salida válida con presupuesto de contexto insuficiente y confirmó que el intento queda contabilizado. El test de plazo demuestra que una lectura B1 tardía impide enviar la foto. La lectura SQLite es síncrona y puede demorar la devolución de ese fallo. La latencia del adaptador empieza al recibir los bytes preparados. La integración E2-08B deberá medir el tiempo total y el aislamiento del worker respecto de S1–S4.

### Controles y entorno

- Las pruebas focalizadas obtuvieron 477 aprobadas y 90 omitidas. Incluyeron seguridad S1–S4, validaciones HTTP con dobles, SQLite B1, serialización de checkpoint y reglas de órdenes. Las omisiones son integraciones que requieren PostgreSQL aislado.
- La regresión final de `tests/` con el corpus oficial obtuvo 1.503 aprobadas, 127 omitidas y cero fallos en 581,01 s. Las omisiones corresponden a integraciones optativas con PostgreSQL, Docker MCP y el simulador. El codec recuperó también un resultado local de un `EstadoWorkflow` sintético, con el mismo ID de trabajo.
- Pasaron `pip check`, Ruff, Bandit y Compose estático en los perfiles estándar y `llm-experimental`. Gitleaks examinó historial y cambios locales, incluidos los archivos nuevos.
- `pip-audit` con los parámetros de CI cubrió el inventario local de 84 paquetes, con las dos exclusiones documentadas para el editable y `planta-contrato`. Detectó 30 avisos en `filelock 4.2.12`. La consulta separada de los 105 pines de runtime y CI devolvió cero avisos. Windows tenía `av 18.1.0` y `filelock 4.2.12`, frente a `18.1.1` y `4.3.0` del repositorio. La consulta de los pines no acredita la instalación ni sustituye la auditoría en CI.
- Los resultados JUnit, el inventario de paquetes, los reportes de análisis y las huellas de modelos y perfiles se guardaron bajo `tmp/i69-evidencias`, ignorado por Git. Los artefactos privados de Issues anteriores quedan en su ubicación histórica.

### Estado de los criterios del Issue

| Criterio | Estado y evidencia |
| --- | --- |
| Proveedor local con identidad verificable | Implementado. Identidad de motor, manifiesto, pesos, proyector, opción de CPU y endpoint literal en el perfil. HTTP ejercitado con dobles. |
| Fotos autorizadas e inferencia real | Pendiente. Cero intentos reales en las tres variantes. |
| Pesos y proyectores verificados | Cotejados por SHA-256 en los tres almacenes. |
| Structured output estricto | Validado con dobles y Pydantic. Imagen y esquema simultáneos en el motor real siguen pendientes. |
| Empaquetaduras, correas, acoples, manómetros y filtros | Los cinco casos contractuales pasaron con dobles. La cobertura semántica de las cinco clases sigue pendiente. |
| Daño estructural grave | Veto y revisión probados con observaciones fabricadas. Detección, falsas alarmas y falsos descartes por el modelo quedan sin medir. |
| Abstención en imágenes insuficientes, ajenas o ambiguas | Controles de datos y estados cubiertos con dobles. Acierto de abstención real pendiente. |
| Corroboración independiente de manómetros | El contrato mantiene la lectura como hallazgo provisional. La evaluación de orden sigue en el dominio. |
| Rechazo de respuestas tardías | Probado desde preparación B1 y durante el intento. Cancelación y saturación probadas en el adaptador. |
| Precedencia y asociación por equipo | Probadas contra snapshot, parte confirmado, vigencia, inspección posterior y empate. |
| Veto por daño grave e incertidumbre relevante | Probado con las cinco reglas favorables. La integración durable con el motor queda en E2-08B. |
| Checkpoints y evidencia histórica | Identidad histórica fijada por una regresión y codec verificado en pruebas. Reanudación PostgreSQL del diff pendiente. |
| Funcionamiento sin Internet | La elegibilidad no consulta el enlace. Las pruebas ejercitan loopback, rechazo de redirecciones y ausencia de rutas hospedadas. Piloto offline pendiente. |
| Seguridad S1–S4 | Carril independiente por diseño y pruebas focalizadas aprobadas. Alerta y aviso concurrentes con visión real dentro de 30 segundos quedan pendientes. |
| 4 CPU, 8 GB y sin GPU | Límites de cliente y plan de laboratorio fijados. CPU, RAM, carga real, p50/p95 e interferencia quedan sin medir. |
| Desarrollo y reserva independientes | Arnés, ficha y verificación de orígenes implementados. Requiere fotos autorizadas, etiquetado independiente y aprobación de reserva. |
| Integraciones pertinentes | SQLite B1, contexto, codec de checkpoint y dominio probados. Integraciones PostgreSQL aisladas y simulador pendientes. |
| Regresión final equivalente a CI | 1.503 aprobadas y 127 omitidas con el corpus oficial. Pendiente una ejecución equivalente con las constraints vigentes y servicios aislados. |
| `pip check` y `pip-audit` | `pip check` aprobado. Auditoría del entorno local con 30 avisos en `filelock 4.2.12`. La consulta de los pines, incluido `filelock==4.3.0`, devolvió cero avisos. |
| Ruff, Bandit, Gitleaks y Compose | Controles estáticos ejecutados. Compose se validó con el perfil estándar y `llm-experimental`. |
| Especificación y trazabilidad | Actualizadas junto con plan, protocolo e informe. Se conservaron las fuentes y el adaptador históricos. |

El alumno debe autorizar el contexto aislado y seleccionar las fotos de desarrollo antes del piloto. El paso habilitante es comprobar imagen y JSON estricto en el 2B Q4_K_M, con hora y recursos medidos. El 2B Q8_0 conserva la referencia de Entrega 1 para evaluar continuidad. Cualquier sustitución exige evidencia y decisión del alumno. [EA-001](ACLARACIONES_ACADEMICAS.md) · [Protocolo de promoción](PROTOCOLO_MODELOS_LOCALES.md)

### Veredictos de la primera ronda

| Dimensión | Estado | Fundamento |
| --- | --- | --- |
| Aptitud técnica | **BLOQUEADO** | Regresión local aprobada y revisión focalizada cerrada. Persisten los avisos en el entorno instalado y las integraciones PostgreSQL requieren laboratorio aislado con las versiones fijadas. |
| Aceptación funcional visual | **PENDIENTE** | Los tres candidatos fueron inventariados. Faltan inferencia real, métricas por clase y daño, abstención, recursos y corte. |
| Promoción operativa | **NO AUTORIZADA** | El proveedor permanece experimental. La integración y los efectos corresponden a E2-08B. |

El árbol final tiene 17 archivos modificados y 5 nuevos. El índice sigue vacío y `HEAD` conserva la base indicada.

## Continuación · entorno corregido y piloto preparado

La continuación partió de los mismos 17 archivos modificados y 5 nuevos, con índice vacío y `HEAD` y upstream en `0130be0b6f921fbddbacf6bfbd501ee73b119dd1`. La evidencia de la primera ronda se conserva. Las salidas nuevas están en `tmp/i69-evidencias/continuacion-20261206`.

### Entorno de Windows

El ejecutable explícito fue `.venv\Scripts\python.exe`, con Python 3.12.10, pip 26.3 y prefijo en `.venv` del proyecto. El informe de instalación y el cotejo de los 84 paquetes confirman un único cambio, `filelock 4.2.12 → 4.3.0`. El módulo se importó desde `.venv\Lib\site-packages\filelock\__init__.py`. `pip check` pasó. `pip-audit` cubrió los 84 registros del inventario, auditó 82 paquetes y reportó **cero avisos**. Las dos exclusiones corresponden al editable `pia3-agentes` y a `planta-contrato`, tal como documenta CI. Se conservan `pip-audit-entorno.json` con los 30 avisos previos y `continuacion-20261206/pip-audit-despues.json` con la auditoría del entorno instalado después del cambio. [Condiciones de CI](DEVSECOPS.md)

| Distribución | Instalada después | Pin operativo | Resultado |
| --- | --- | --- | --- |
| `filelock` | `4.3.0` | `4.3.0` | Sincronizada en `.venv` |
| `huggingface-hub` | `2.4.0` | `2.4.0` | Coincide |
| `faster-whisper` | `1.2.1` | `1.2.1` | Coincide |
| `av` | `18.1.0` | `18.1.1` | Divergencia de Windows fuera del permiso de instalación |

### Inventario fotográfico y controles del piloto

El checkout oficial está limpio en `d361e2d13c64fb1c76e83a1bad54b6003af4f58e`. `datos/fotos` está ausente tanto del árbol Git como del disco. Los cuatro PNG existentes en `visor/public/marca` son recursos de marca. El SHA-256 de cada uno, del código de generación y del manifiesto de controles se conserva en `inventario-fotografico.json`. La inspección se limitó a fuentes y recursos locales. El Docker detenido impide inspeccionar el contenido del montaje efectivo del simulador. La procedencia y el permiso de imágenes fuera del checkout y del paquete técnico siguen indeterminados. [Generador oficial fijado](https://github.com/NovitSoftware/academia2026-tp/blob/d361e2d13c64fb1c76e83a1bad54b6003af4f58e/planta/sim/planta_sim/fotos.py)

El generador oficial copia JPG desde `PLANTA_DATOS/fotos` cuando existen. Su alternativa dibuja la misma escena genérica e imprime el título de la categoría. Declara empaquetadura, correas, manómetro diferencial, rotura de descarga y trabajo terminado. Esas láminas sirven para verificar transporte, formato y respuesta tipada. El texto de categoría permite resolverlas por OCR y las excluye de evidencia semántica. En este preflight quedaron identificadas por código y se generaron cero láminas oficiales.

| Cobertura | Material disponible | Evidencia semántica disponible |
| --- | --- | --- |
| Empaquetaduras y correas | Categorías del generador rotulado | Sin foto autorizada |
| Acoples y estado normal | Dos dibujos técnicos de la misma geometría con y sin discontinuidad central | Sin foto autorizada |
| Manómetros y filtros | Categoría rotulada de manómetro diferencial de filtro | Sin foto autorizada de ninguno de los dos componentes |
| Daño estructural grave | Rotura de descarga en el generador rotulado y discontinuidad geométrica del control | Sin foto autorizada |
| Imágenes ambiguas, insuficientes, ajenas y contradictorias | Dobles existentes y cuatro imágenes de marca excluidas del piloto | Sin muestra autorizada de desarrollo |

Los controles quedaron bajo `entrada-piloto/fotos`. Se comprobó el SHA del original, la preparación PNG y el manifiesto con los validadores existentes. Un ensayo con `MockTransport` guardado en `paridad-controles.json` comprobó que las dos peticiones eran iguales salvo por el ID del trabajo y la imagen, y que el nombre de archivo y la etiqueta quedan fuera del prompt. Los archivos tienen nombres opacos y carecen de texto en píxeles. Para acreditar influencia visual, ambas respuestas deben ser válidas en 15 s y describir de forma concordante el tramo central continuo y el hueco del otro dibujo. Se conserva la revisión humana de las observaciones. Cualquier acierto en estos dibujos cuenta como capacidad técnica, con cobertura semántica real aún pendiente.

| Control | SHA-256 | Bytes |
| --- | --- | ---: |
| `s-01.png` | `929acd69500bea7a7e3ce13fce71604f922977ae68f31238645603db805fec98` | 64.501 |
| `s-02.png` | `ba9d3a7301a81847f469dd55ddab1f990206428d93133d844b61bdb223894081` | 64.370 |

### Activación propuesta para una única autorización

El cliente Docker enumera los contextos `desktop-linux` y `default`. Los dos sockets están ausentes y `com.docker.service` está detenido. Por ello quedan sin comprobar en vivo imágenes, contenedores, redes, montajes, cuotas, GPU y acceso al endpoint desde el cliente. El espacio observado fue 24,0 GB en C: y 1,20 TB en L:. La referencia histórica del motor del #65 es `sha256:3b49fee2c2c39e1e57d90927cbf5eab16f5e9682ee45c6f5181887854c9fdc49`, Ollama 0.40.19. El arranque de Docker Desktop puede recuperar servicios con política `unless-stopped`. La propuesta requiere un contexto disponible y verificado que permita el piloto sin arrancar ni detener servicios de planta.

Ejecutar el preflight primero. Si el contenedor del #65 cumple la huella, los montajes y los límites efectivos, pasarlo con `-ReutilizarMotor`. Si falta una instancia compatible, el mismo script prepara un motor temporal con la imagen y almacén existentes. El cliente usa el ID local de imagen de `pia3-agente` consultado en modo lectura. El script exige `--pull never`, una CPU de cliente y hasta dos del motor, 5,0 GB de memoria para ambos con el motor nuevo, hasta 5,295 GB al reutilizar uno de 4 GiB, sin swap adicional ni GPU. Verifica los montajes de solo lectura de pesos, código y entradas. Comparte solo el namespace de red del motor con `--network container:<motor>`, sin puertos. Comprueba la versión de `127.0.0.1:11434` desde el proceso cliente y guarda contadores de cgroup. Las salidas van a un directorio nuevo. La limpieza detiene únicamente los dos procesos iniciados para el piloto y conserva contenedores, volúmenes y evidencias.

```powershell
$plan69 = '.\tmp\i69-evidencias\continuacion-20261206\piloto-aislado.ps1'
& $plan69 -Etapa Preflight -Contexto desktop-linux
& $plan69 -Etapa Piloto -Contexto desktop-linux -Candidato 2b-q4_k_m -Autorizacion $permiso69 -ReutilizarMotor $motorVerificado69
```

Omitir `-ReutilizarMotor` únicamente tras constatar que las instancias existentes son incompatibles. El primer motor resolverá `1e2d21a4f03ab9e4a9c1976a4b7e88f21de61d65f2c5485d8fde8942be73f1e7` desde `tmp/i65-ollama-lab/q4-k-m/modelos`. Si la comprobación técnica resulta útil, el control `-Candidato 2b` selecciona el almacén histórico y el manifiesto `0689d44085e06d165161a8a9a1731344278cfb5aade63a3c3dbdb48ab54b130a`. El 4B conserva su manifiesto verificado y queda fuera del piloto mínimo. Los presupuestos de 15 s, 384 tokens de salida y 8.192 tokens de entrada informada se mantienen. Dos resultados inválidos por la misma incompatibilidad o plazo bastan para detener la variante y registrar su causa. El objetivo inicial abarca ejecución técnica y aislamiento. La evaluación de desarrollo requiere fotos autorizadas y la reserva exige aprobación propia.

### Preparación de Linux e integraciones

El #67 conserva informes de `pia3-i67-ci-a8d86115`, imagen `sha256:fc93356a43672c55259dcaa0898df36e1f386871d8b510184cf4e8cd4949f0c7`. Su entorno Linux ya había instalado `av 18.1.1` y `filelock 4.3.0`. El automontaje de su receta original apunta al árbol y HEAD del #67, por lo que ejecutarla tal cual evaluaría otra revisión. El paquete aislado `fuente-ci-i69.zip` incluye el árbol actual y los archivos nuevos sin pasar por el índice. La propuesta reutiliza el virtualenv existente en ese contenedor con la fuente del #69 extraída en una ruta nueva, sin instalar ni reemplazar las evidencias anteriores. La disponibilidad efectiva del contenedor y su entorno se verificará cuando el contexto esté disponible y autorizado. [DevSecOps](DEVSECOPS.md)

El plan de Linux conserva el corpus oficial ya verificado del #67. Tras terminar el piloto, inspeccionar que el cliente CI esté detenido, conserve el ID histórico y permanezca desconectado de redes de planta. El preflight exige solo loopback, copia el paquete de fuente a una ruta nueva, inspecciona las versiones reales, verifica los pins y ejecuta `pip check`. La autorización de un arranque se limita a esos recursos. Los controles de CI sobre el diff definitivo e integraciones se ejecutarán al cerrar el piloto y con sus servicios autorizados.

```powershell
$ci69 = 'pia3-i67-ci-a8d86115'
$e69 = '.\tmp\i69-evidencias\continuacion-20261206'
docker --context desktop-linux container inspect --format '{{.Image}} {{.State.Status}} {{.HostConfig.NetworkMode}}' $ci69
docker --context desktop-linux start $ci69
try {
  $destino69 = docker --context desktop-linux exec $ci69 mktemp -d /tmp/pia3-i69.XXXXXX
  docker --context desktop-linux cp "$e69\fuente-ci-i69.zip" "${ci69}:${destino69}/issue69-fuente.zip"
  docker --context desktop-linux cp "$e69\preflight-ci-linux.sh" "${ci69}:${destino69}/preflight.sh"
  docker --context desktop-linux exec $ci69 /bin/bash "$destino69/preflight.sh"
} finally {
  docker --context desktop-linux stop --timeout 10 $ci69
}
```

Las integraciones PostgreSQL y su recuperación, STT bajo visión, seguridad concurrente y corte real quedan pendientes de un entorno aislado autorizado. El piloto mínimo carece de persistencia o efectos de dominio. La regresión completa de la primera ronda conserva su JUnit y su denominador. Tras la sincronización, la revisión focalizada de visión, contexto B1, aprobación, checkpoints, seguridad y STT obtuvo **286 aprobadas y cero fallos** con dobles y almacenamiento local. No se repitió la regresión completa. Esta continuación difiere solo en la corrección autorizada del entorno y en documentación y evidencias de preparación.

### Veredictos de la continuación

| Dimensión | Estado | Fundamento |
| --- | --- | --- |
| Aptitud técnica | **BLOQUEADO** | `filelock` corregido, auditoría instalada y pruebas focalizadas aprobadas. Quedan PyAV fuera del pin operativo en Windows y la validación Linux e integraciones aisladas pendientes. |
| Aceptación funcional visual | **PENDIENTE** | Controles técnicos listos y cero intentos reales. Faltan métricas por clase, calidad, rendimiento e interferencia, y fotos de desarrollo autorizadas para medirlas. |
| Promoción operativa | **NO AUTORIZADA** | La ejecución experimental necesita autorización y un contexto aislado disponible. Los efectos de dominio siguen en E2-08B. |

## Reactivación · ejecución real del piloto Q4_K_M

Docker Desktop respondió en `desktop-linux`, con servidor Linux 28.1.1 y cgroup v2. WSL informó `docker-desktop` en ejecución como WSL2. La planta habitual estaba activa. El agente y su PostgreSQL tenían límites de 2 CPU y 2 GiB, y 1 CPU y 1 GiB, respectivamente. Se inspeccionaron contextos, imágenes, contenedores, redes y montajes en modo lectura. Sus servicios y volúmenes quedaron fuera del laboratorio. El contenedor Linux `pia3-i67-ci-a8d86115` se encontró detenido y sin redes adjuntas. Conserva una cuota histórica de 4 CPU y 8 GiB, incompatible con el presupuesto concurrente. Sus módulos de pytest se recuperaron por copia de solo lectura, sin iniciar ese contenedor ni reinstalar dependencias.

### PyAV y controles del entorno

`.venv\Scripts\python.exe` instaló exclusivamente el wheel `av 18.1.1` desde `18.1.0`. El inventario antes y después conserva `filelock 4.3.0` y las demás versiones. `pip check` pasó. `pip-audit` auditó 82 paquetes del entorno instalado y devolvió cero avisos, con las exclusiones de CI para el editable y `planta-contrato`. Los inventarios, el informe de instalación, `cotejo-pyav.json` y la auditoría efectiva están en `tmp/i69-evidencias/reactivacion-20261206`. Las constraints y la regresión completa anterior se conservan.

### Alcance y resultados del piloto

Se reutilizaron las imágenes locales de Ollama 0.40.19 `3b49fee2c2c3…` y PIA-3 `fc93356a4367…`, y el almacén Q4_K_M existente. Los contenedores históricos del #65 tenían asignadas 2 CPU y swap adicional. El motor temporal del #69 usó **0,9 CPU**, un hilo y 4.000.000.000 bytes. El cliente usó **0,1 CPU** y 512.000.000 bytes. Sumados al agente y a PostgreSQL habituales, los límites fueron **4 CPU y 7.733.225.472 bytes**. El simulador, el broker y los visores actuaron como infraestructura externa al piloto. El motor tuvo solo loopback, sin ruta externa ni puertos publicados. El cliente compartió ese namespace y verificó `127.0.0.1:11434` desde dentro. Los montajes de pesos, código y controles fueron de solo lectura. El cgroup registró cero swap y `/api/ps` informó `size_vram=0`. El mismo motor del #69 se reutilizó para el contraste caliente. No hubo descarga de imágenes ni modelos.

El motor resolvió el manifiesto `1e2d21a4f03ab9e4a9c1976a4b7e88f21de61d65f2c5485d8fde8942be73f1e7` y cargó el proyector `5ddf560e34046fd958b2576324f2a9b57d70f297afe6526958d60a23f3bfc20b`. Ollama seleccionó un renderer con capacidad `vision` y abrió las solicitudes de `/api/chat` que llevaban la imagen saneada. El primer arranque encontró el motor vacío. El servidor interno tardó 12,82 s en quedar listo. Para el contraste caliente se hizo una precarga sin imagen de 13,892 s, registrada por separado. Antes de ambos intentos calientes, `/api/ps` verificó el mismo digest, una ventana de 8.192 y 1.753.722.385 bytes de residencia declarada en CPU.

| Control | Condición | Adaptador | Replay hasta contexto | Respuesta del modelo |
| --- | --- | ---: | ---: | --- |
| `I69-C01`, discontinuidad central | Frío | 14.988 ms | 15.016 ms | El cliente agotó el plazo, sin observación |
| `I69-C01`, discontinuidad central | Caliente | 14.992 ms | 15.018 ms | El cliente agotó el plazo, sin observación |
| `I69-C02`, tramo continuo | Caliente | 14.985 ms | 15.014 ms | El cliente agotó el plazo, sin observación |

El replay incluye la lectura de la imagen y la construcción del contexto. Las tres llamadas conservaron el plazo de 15 s y sus límites de tokens. En caliente, el motor informó 174 tokens de prompt procesados en 6,86 s y 6,73 s, y entrada al encoder visual para ambos controles. Registró un lote de 96 tokens de imagen por control y 4,14 s para decodificar el lote de `I69-C01`, cuyo cierre se registró después de la cancelación del cliente. `I69-C02` llegó a la decodificación sin registrar su cierre antes de detener el motor. Esto acredita recepción y procesamiento visual en el runtime. La ejecución agotó el plazo en la preparación multimodal y carece de métricas de generación completa.

El contexto conservó `no_evaluable` y revisión humana. Esa contingencia carece de valor como acierto visual. Hubo **0 respuestas válidas sobre 3 intentos**, y faltan evidencia de influencia de los píxeles sobre las respuestas y validación de salida estructurada real. Ollama también informó que su conversión de JSON Schema no aplica el patrón `\S`. La validación Pydantic permanece en el cliente. Los tiempos calientes muestran que retirar la carga de la ruta crítica resulta insuficiente a esta cuota. Los controles carecen de validez semántica sobre piezas industriales.

| Recursos cgroup de la corrida | Motor | Cliente |
| --- | ---: | ---: |
| Pico de RAM, corrida fría | 2.653.294.592 B | 88.440.832 B |
| Pico de RAM, precarga y llamadas calientes | 2.348.204.032 B | 75.071.488 B |
| CPU acumulada, corrida fría | 8,920 s | 8,703 s |
| CPU acumulada, precarga y llamadas calientes | 33,825 s | 7,693 s |

Los picos son por contenedor y las cifras de CPU abarcan la corrida, incluida la preparación. El piloto aislado comprobó que el motor puede arrancar y atender el canal local sin servicios externos. La continuidad de S1–S4 y STT bajo visión requerirá su propia medición autorizada. Se preservan `capacidad.jsonl`, `preflight.json`, los logs del motor y los contadores cgroup en `pia3-i69-q4-1e7aa6ca` y `pia3-i69-q4-29c43730`. El Q8_0 y el 4B siguen sin intentos de visión, dado que el Q4_K_M más compacto ya agotó el plazo con el motor residente.

### PostgreSQL y checkpoint

El ensayo usó pgvector local `b0108689bf51…`, las migraciones `001` a `004` y un volumen nuevo del #69, separado de los volúmenes históricos y de planta. PostgreSQL y su cliente corrieron sin puertos, con acceso por loopback y una cuota conjunta de 1 CPU y 1.536.000.000 bytes. En la primera activación faltaba el módulo `py.py` de pytest. Se copió del entorno del #67 detenido y se reutilizó el mismo par aislado. El cliente Linux de la imagen histórica reportó `av 18.1.1`, `filelock 4.2.12` y el pytest `9.2.0` recuperado. La evidencia de este cliente corresponde a la integración focalizada. La auditoría de Windows cubre `.venv` con `filelock 4.3.0` y PyAV `18.1.1`.

El resultado real `tiempo_agotado` de `I69-C01` se guardó en el checkpoint de un B1 de laboratorio. La repetición de la escritura fue idempotente y el repositorio rechazó un salto de revisión. Después de detener y volver a iniciar el PostgreSQL y el cliente aislados, se recuperaron la revisión 0, el mismo ID de trabajo `90cfa0f596b3ba82c35e925bcad6237a79f2cd9bb099b41e0b74fdd2e2bab77d`, el fallo tipado y el estado `no_evaluable`. El control conservó cero órdenes. También pasaron **6 integraciones focalizadas de workflow**, incluidos daño grave, evidencia tardía y recuperación después de un corte. Se deseleccionaron 17 casos fuera del foco. La evidencia está en `pia3-i69-pg-f6b96b94`, con `checkpoint-reinicio.jsonl` y `workflow-postgres-junit.xml`. El volumen nuevo se conserva y los contenedores del ensayo quedaron detenidos.

### Veredictos después de la reactivación

| Dimensión | Estado | Fundamento |
| --- | --- | --- |
| Aptitud técnica | **BLOQUEADO** | El pin de PyAV y la auditoría de `.venv` están resueltos, y pasó la recuperación PostgreSQL. Quedan el plazo visual y la validación final equivalente a CI en un cliente Linux con los pins vigentes. |
| Aceptación funcional visual | **PENDIENTE** | Se acreditó la entrada al encoder visual. Las tres llamadas agotaron el plazo y la cobertura con fotografías autorizadas sigue pendiente. |
| Promoción operativa | **NO AUTORIZADA** | El piloto no superó la puerta de latencia y la integración de efectos corresponde a E2-08B. |

La próxima comprobación es repetir el contraste Q4_K_M una vez en un entorno aislado con 2 CPU disponibles para el motor, dentro de la cuota agregada y con el mismo límite de 15 s por imagen. La evidencia en caliente justifica contrastar la reserva de CPU antes de variar el artefacto o el contrato. La regresión completa anterior queda como referencia. Esta ronda añade resultados reales y documentación, con el mismo HEAD y sin cambios en el código de aplicación.

## Contraste controlado con 2 CPU

### Cliente Linux sincronizado

Se verificó la imagen local `sha256:fc93356a43672c55259dcaa0898df36e1f386871d8b510184cf4e8cd4949f0c7`, Linux amd64 y Python 3.12.16. El único cambio instalado fue `filelock 4.2.12 → 4.3.0`. PyAV permanece en `18.1.1`. El inventario coincide con las constraints operativas. Los paquetes exclusivos de CI se cotejaron en el tooling Linux conservado del #67 y sus pins coincidieron. El cliente de aplicación usa ese tooling como fuente de `pip-audit 2.10.0`, con su propio entorno como objeto de la auditoría.

`pip check` pasó. `pip-audit` auditó 74 dependencias instaladas con cero avisos y las dos omisiones documentadas para `pia3-agentes` y `planta-contrato`. El cliente del piloto instaló ese mismo wheel sin acceso de red. Los inventarios, la instalación y la auditoría están en `tmp/i69-evidencias/optimizacion-20261206/linux`. [Condiciones de CI](DEVSECOPS.md)

### Alcance del contraste

La planta habitual permaneció activa con sus cuotas de 3 CPU para agente y PostgreSQL. El ensayo se limitó al proveedor aislado, con **2 CPU, dos hilos y 4.000.000.000 bytes para Ollama** y **0,5 CPU y 512.000.000 bytes para el cliente**. La cuota agregada del laboratorio fue de 2,5 CPU y 4.512.000.000 bytes, sin GPU ni swap adicional. La suma nominal con agente y PostgreSQL fue de 5,5 CPU, dentro del daemon anfitrión de 6 CPU. Una acreditación integral requiere un ensayo separado de toda la solución bajo 4 CPU. Se reutilizó el contenedor del motor del #69 con loopback, sin puertos, y el mismo almacén de solo lectura. El cliente compartió exclusivamente ese namespace.

Se mantuvieron Ollama 0.40.19, Qwen3.5 2B Q4_K_M, manifiesto `1e2d21a4f03ab9e4a9c1976a4b7e88f21de61d65f2c5485d8fde8942be73f1e7`, proyector `5ddf560e34046fd958b2576324f2a9b57d70f297afe6526958d60a23f3bfc20b`, ventana 8.192 y razonamiento desactivado. Se reutilizaron proveedor, contrato, arnés y los mismos PNG de control. El límite por llamada siguió en 15 s, 384 tokens de salida y 8.192 de entrada informada. El guion condiciona C02 a una respuesta válida y a plazo en C01.

La primera precarga sin imagen agotó la espera de preparación de 40 s mientras el runtime inicializaba el proyector. Ollama confirmó que abortó la carga al cerrarse la conexión. El cgroup mostró 4,91 s de CPU durante esa ventana, cero throttling, cero OOM y cero swap. El log localiza la espera en la inicialización, con indicios de espera de lectura o del runner aún sin atribución definitiva. En esa corrida se enviaron cero imágenes. La recuperación dio a la precarga una ventana separada de 90 s y mantuvo el plazo de 15 s para cada control.

### Resultado y localización de la latencia

La segunda precarga terminó en **14,129 s**. `/api/ps` confirmó el digest residente, 8.192 de contexto, 1.753.722.385 bytes de residencia declarada y 0 bytes de VRAM. El motor empezó sin modelos ni trabajos previos y solo recibió la precarga sin imagen antes de C01. Luego se envió **una imagen**. El proveedor clasificó C01 como `tiempo_agotado` y el Context Builder conservó `no_evaluable` con revisión humana. El cliente no recibió una observación estructurada. C02 quedó fuera por la puerta de avance del piloto.

| Cuota de Ollama | Condición | Control | Adaptador | Replay con contexto | Resultado |
| --- | --- | --- | ---: | ---: | --- |
| 0,9 CPU | Fría | C01 | 14.988 ms | 15.016 ms | `tiempo_agotado` |
| 0,9 CPU | Caliente | C01 | 14.992 ms | 15.018 ms | `tiempo_agotado` |
| 0,9 CPU | Caliente | C02 | 14.985 ms | 15.014 ms | `tiempo_agotado` |
| 2 CPU | Caliente | C01 | 14.984 ms | 15.012 ms | `tiempo_agotado` |

Las latencias del adaptador son tiempos hasta el corte. El replay también mide la preparación del caso y la construcción del contexto. La preparación local del PNG tomó **19,334 ms**. Las solicitudes HTTP de versión, etiquetas e identidad sumaron **596,163 ms**. La llamada `/api/chat`, que incluye ejecución en el motor, duró **14.359,809 ms** hasta cancelarse. La instrumentación no distingue la latencia pura de red del tiempo del servidor. El validador JSON quedó fuera de la traza porque el cliente no recibió un cuerpo de respuesta válido.

El runtime procesó los primeros 174 tokens del prompt en **3,02 s**, frente a **6,86 s** para el C01 caliente anterior. Decodificó el lote visual de 96 tokens en **1,964 s**, frente a **4,14 s**. Registró 346 tokens y un progreso de 0,99 del prompt a los **8,60 s**. Después inicializó el sampler y el contador del slot avanzó antes de la cancelación. El runtime carece de métricas finales de generación para esta solicitud. El cuello comprobado está dentro de `/api/chat`, con costo en la preparación multimodal y procesamiento posterior al prompt antes del corte. La preparación local y los metadatos aportaron una fracción menor. La petición mantuvo `think=false`. La respuesta ausente impide atribuir tiempo a tokens de razonamiento. Se conservó la resolución de 384 × 256 y su lote de 96 tokens. Reducirla requeriría comprobar la pérdida de evidencia visual.

El motor registró la cancelación, la liberación del slot y todos los slots ociosos. Cinco segundos después el digest seguía residente en CPU, conforme a la política de residencia. La memoria pico del motor fue **2.403.090.432 bytes** y la del cliente, **80.056.320 bytes**. El motor consumió **34,07 s de CPU** entre las dos lecturas cgroup, que abarcan precarga, solicitud y observación posterior. Registró **31 periodos throttled** y **0,119 s de throttling acumulado** en esa ventana, cero OOM y cero swap. El cliente acumuló **8,56 s de CPU** desde su arranque hasta la observación de cancelación. Su contador de throttling subió un periodo y unos 25 ms después del snapshot de precarga. Estas mediciones no muestran una espera dominante en el cliente ni en el throttling durante la solicitud.

La próxima optimización acotada es contrastar una versión más breve del prompt con el mismo C01 caliente, a 2 CPU y con el mismo esquema, validadores, límites y cobertura de campos. La medición comparará la preparación del prompt antes de tocar resolución o contexto. La sustitución de pesos y las reservas siguen fuera de este contraste. La calidad por clase con fotografías autorizadas y los tiempos de S1–S4 bajo carga requieren evidencia propia.

Los registros están en `tmp/i69-evidencias/optimizacion-20261206/pia3-i69-q4-2cpu-cfd19d2c` para la precarga cancelada y `pia3-i69-q4-2cpu-c0823f7a` para el contraste con imagen. Se conserva la evidencia de las seis integraciones PostgreSQL, sin repetirlas en esta ronda de documentación y medición. El motor recuperó su cuota anterior de 0,9 CPU y los componentes de ensayo quedaron detenidos.

| Dimensión | Estado |
| --- | --- |
| Aptitud técnica | **BLOQUEADO**. Entorno Linux corregido y cancelación comprobada. El contraste sigue agotando la cuota y quedan las validaciones finales. |
| Aceptación funcional visual | **PENDIENTE**. Encoder visual activo y cero observaciones válidas a plazo. |
| Promoción operativa | **NO AUTORIZADA**. Faltan la puerta de latencia, cobertura visual y seguridad concurrente en el sistema completo. |

## Contraste del prompt breve con 2 CPU

El 6 de diciembre de 2026 se ejecutó un único C01 caliente con `vision-local.breve.v1`. El perfil predeterminado `vision-local.v1` conserva su texto y su identidad. El proveedor y la ficha del arnés seleccionan el mismo texto a partir del perfil. La versión nueva genera otro ID de trabajo, que sigue siendo el identificador que debe devolver el JSON. Se conservaron el esquema `vision-local.v1`, los validadores, la imagen de 384 × 256, las cuotas y todos los parámetros de generación. [Especificación](SPEC_VISION_NVIDIA.md#proveedor-local-e2-07a)

### Composición y tokens

| Prompt | Caracteres | Bytes UTF-8 | SHA-256 del texto UTF-8 |
| --- | ---: | ---: | --- |
| `vision-local.v1` | 690 | 696 | `e909b58b1fc90e09c55f1e42399299841891d997122a60c913644cea1c1ef228` |
| `vision-local.breve.v1` | 457 | 462 | `f4a55dc6e6f96453beb2850184b8c02c2bbfe550ff599ef5f319bc0a1446cbe6` |

El texto breve reduce 233 caracteres (33,8 %). Condensa la descripción de hallazgos, la evidencia estructural y la abstención. Deja el formato JSON a `format` y al validador, que también impide campos de aprobación. Conserva identificación del componente, hallazgos visibles, localización, severidad, certeza, calidad, pertinencia, incertidumbre, contradicciones, abstención, indicios graves, corroboración independiente de lecturas y la instrucción de tratar el texto de la imagen como dato no confiable. El turno de usuario mantiene el ID, el equipo y la imagen. El nombre de archivo, la etiqueta y el resultado esperado quedan fuera de la solicitud.

El renderer efectivo `qwen3.5` añade delimitadores de turno, marcadores de imagen y el prefijo del asistente. El esquema se transmite por separado como `format` y el runner lo convierte en una gramática para restringir el muestreo. El JSON compacto ordenado del esquema ocupa 2.730 bytes y su SHA-256 sigue siendo `1735bbf51117eeb957a9849c2abc3bcb0fb8ae5519e67fac8441a0d1fe486427`. La medición del runner agrega los tokens del texto del sistema, el turno de usuario y la plantilla, e incluye el efecto del nuevo ID sobre la tokenización. El log carece de desglose aislado para los delimitadores y el prompt de sistema. [Renderer Qwen3.5 de Ollama 0.40.19](https://github.com/ollama/ollama/blob/v0.40.19/model/renderers/qwen35.go) · [Runner de Ollama 0.40.19](https://github.com/ollama/ollama/blob/v0.40.19/llm/llama_server.go)

### Resultado real

| Métrica de C01 caliente | Original | Breve |
| --- | ---: | ---: |
| Tokens de texto en el sampler | 254 | 193 |
| Tokens visuales | 96 | 96 |
| Tokens de entrada totales en el sampler | 350 | 289 |
| Prefijo de texto hasta la imagen | 174 tokens | 117 tokens |
| Decodificación del lote visual | 1,964 s | 1,693 s |
| Procesamiento del prompt al 99 % | 8,60 s | 7,67 s |
| Inicialización del sampler, tiempo de la fase | 0,09 ms | 0,10 ms |
| Preparación de imagen en cliente | 19,334 ms | 21,709 ms |
| HTTP de versión, etiquetas y modelo | 596,163 ms | 726,131 ms |
| `/api/chat` hasta cancelación | 14,360 s | 14,235 s |
| Latencia del proveedor hasta el corte | 14,984 s | 14,992 s |
| Latencia del replay, incluido el contexto | 15,012 s | 15,007 s |
| Precarga sin imagen, fuera del intento | 14,129 s | 12,131 s |
| Pico de memoria motor / cliente | 2.403.090.432 / 80.056.320 bytes | 2.395.901.952 / 79.900.672 bytes |
| CPU acumulada del motor entre lecturas cgroup | 34,070 s | 34,736 s |
| CPU acumulada del cliente desde el arranque | 8,56 s | 8,36 s |
| Resultado y observación | `tiempo_agotado`, ninguna | `tiempo_agotado`, ninguna |

El prompt efectivo se redujo en **61 tokens de entrada** (17,4 % del total y 24,0 % del texto). El marcador del 99 % llegó **0,93 s antes** (10,8 %). El log breve registra el prefijo de 117 tokens y el inicio del encoder sin una duración separada para ese prefijo. La reducción de 0,271 s en la decodificación visual ocurrió con los mismos 96 tokens de imagen. Un ensayo por versión y el final de una corrida de pytest de Windows en la misma ventana que el envío de C01 limitan la atribución de cambios de latencia. El arnés recibió un resultado conservador con revisión humana. C01 no produjo un descarte falso del daño esperado y tampoco produjo una detección. C02 quedó sin ejecutar por la puerta de parada. La calidad semántica y la concordancia con los píxeles siguen sin medir para esta variante.

Tras el marcador del 99 % quedaban aproximadamente 6,6 s de la llamada HTTP, cifra que incluye preparación residual y generación. El contador interno del slot pasó de 289 a 348 antes de cancelarse, y en el original pasó de 350 a 411. Estos números cuentan posiciones en el slot. El cliente no recibió `eval_count`, `eval_duration`, JSON validable ni contenido de razonamiento. En ambos intentos Ollama registró el mismo aviso de conversión parcial del patrón `\S`. Pydantic sigue rechazando campos de solo espacios y aplica los validadores de dominio cuando hay un cuerpo completo. El sampler se inicializó cerca de 0,1 ms. Aún falta distinguir el costo por token de la gramática del tiempo de generación de los campos obligatorios, incluidos el ID, el equipo, las listas y la evaluación estructural. [Structured outputs de Ollama](https://docs.ollama.com/capabilities/structured-outputs)

La petición mantuvo `think=false` y el log identificó el renderer y parser `qwen3.5`. El código de esa versión propaga el valor al renderer para cerrar u omitir el bloque de razonamiento. No hay evidencia para atribuir el timeout a razonamiento emitido, ni margen documentado por desactivar nuevamente esa opción. El log confirmó la cancelación y el slot ocioso. Cinco segundos después el digest seguía residente en CPU, con `size_vram=0`. [Control de razonamiento de Ollama](https://docs.ollama.com/capabilities/thinking) · [Renderer Qwen3.5 de Ollama 0.40.19](https://github.com/ollama/ollama/blob/v0.40.19/model/renderers/qwen35.go)

Docker Desktop Linux 28.1.1 sobre WSL2 permitió reutilizar el motor aislado con 2 CPU y el cliente con 0,5 CPU. El límite agregado del laboratorio fue 4.512.000.000 bytes, con pesos de solo lectura, loopback compartido, cero GPU, cero swap y cero OOM. El cliente acumuló 8,358 s de CPU desde el arranque. El motor registró 31 periodos con throttling, 0,100 s acumulados en la ventana que incluyó la precarga. El cliente y el motor quedaron detenidos, con la cuota original de 0,9 CPU restaurada en el motor. La planta siguió fuera del laboratorio. Los límites de esta medición corresponden al par aislado. La convivencia integral de planta, seguridad, visión y STT bajo 4 CPU y 8 GB requiere su propia medición.

### Pruebas y decisión

El caso de paridad falló inicialmente por el perfil desconocido y pasó con el selector común. Pasaron **211 pruebas focalizadas**. Cubren con dobles la composición del arnés, el consumidor B1, la limpieza de metadatos, la ausencia de filtración de etiquetas, la abstención, la salida con campos de autoridad, las lecturas incompatibles, los hallazgos sin zona, el rechazo tardío, el veto, los checkpoints y la identidad histórica. La resistencia del modelo a órdenes impresas en píxeles sigue pendiente en inferencia real. Los dos controles autorizados carecen de texto. Ruff y Bandit focalizados pasaron. Se conserva la acreditación anterior de seis integraciones PostgreSQL, la recuperación de checkpoints y las auditorías de PyAV 18.1.1 y filelock 4.3.0. La regresión completa queda para el diff definitivo.

**Prioridad A, condicionada a conservar detalle.** Revisar primero si una sola reducción a 288 × 192 preserva el hueco central del acople y, con fotos de desarrollo autorizadas, las fisuras finas, los bordes de correas y los detalles legibles de manómetros. Conserva la relación 3:2. Los parámetros observados del proyector (`patch_size=16`, `n_merge=2`) permiten estimar una cuadrícula de 9 × 6 frente a 12 × 8, es decir, 54 tokens visuales bajo el supuesto de que el runner mantenga esas dimensiones. El menor costo visual podría recuperar parte del presupuesto. La generación del JSON seguiría usando el mismo esquema y puede seguir excediendo el plazo. Si el detalle se pierde o ese ahorro resulta insuficiente, priorizar **C**, una propuesta de modelo local con encoder más barato y mayor tasa de generación en CPU bajo el mismo contrato. Mantener **B** en espera hasta que haya evidencia de que el 2B Q8_0 local puede mejorar la fase limitante con el mismo cupo. El 4B Q4_K_M agrega costo potencial y requiere justificación propia. Esta ronda no aplicó cambios de resolución, esquema, pesos ni runtime.

La evidencia está en `tmp/i69-evidencias/prompt-20261206/pia3-i69-q4-prompt-56f1505d/` (`fichas-prompt.json`, `capacidad.jsonl`, `motor.log`, cgroups y preflight). Quedan pendientes el contraste completo C01/C02, la evaluación por las cinco clases, la seguridad ante texto en píxeles, la continuidad sin enlace y la prueba de convivencia con S1–S4 y STT. El Issue #69 sigue abierto.

| Dimensión | Veredicto |
| --- | --- |
| Aptitud técnica | **BLOQUEADA**. La variante ahorra tokens y tiempo de preparación. Sigue sin entregar una observación dentro de 15 s. |
| Aceptación funcional | **PENDIENTE**. Falta demostrar correspondencia con los píxeles, calidad por clase, daño grave y abstención en fotos autorizadas. |
| Promoción operativa | **NO AUTORIZADA**. Faltan aptitud técnica, validación semántica y convivencia bajo las cuotas académicas. |

## Contraste diagnóstico con 60 segundos

El 6 de diciembre de 2026 se ejecutó C01 una vez con Qwen3.5 2B Q4_K_M residente, digest `1e2d21a4f03ab9e4a9c1976a4b7e88f21de61d65f2c5485d8fde8942be73f1e7`, Ollama 0.40.19 y `vision-local.breve.v1`. La variante aislada del arnés extendió únicamente el reloj de la llamada a 60 s. Usó la misma imagen de 384 × 256, el mismo prompt, el mismo esquema y los mismos validadores, con 8.192 tokens máximos de entrada y 384 de salida. El plazo operativo sigue en 15 s y el resultado experimental queda excluido de aceptación operativa y de persistencia de dominio. El presupuesto de 15 s corresponde al proveedor de PIA-3. La seguridad S1–S4 conserva su plazo independiente.

| Medida de C01 caliente | Resultado |
| --- | ---: |
| Precarga sin imagen, por separado | 12,379 s |
| Latencia del proveedor / replay completo | 45,212 s / 45,227 s |
| Preparación y verificación del cliente / llamada `/api/chat` | 598 ms / 44,605 s |
| Preparación del prompt en el motor | 7,485 s |
| Decodificación visual, incluida en la preparación | 1,701 s |
| Generación | 36,949 s (10,37 tokens/s) |
| Tokens de entrada | 289 (193 de texto y 96 visuales) |
| Tokens de salida | 384 |

Ollama respondió HTTP 200 con `done_reason=length` al alcanzar el límite de salida. El contenido terminó a mitad de una incertidumbre, sin cerrar el JSON ni llegar a la evaluación estructural. El proveedor devolvió `respuesta_invalida` y el resultado quedó `no_evaluable`, con revisión humana. El texto parcial sí nombró el acople, pero describió desgaste lateral moderado y agregó empaquetadura, correas y manómetro, ausentes del dibujo. La revisión de C01 confirmó una separación central de bordes irregulares, compatible con la fractura grave esperada. Ese rasgo quedó sin identificar en el fragmento. C02 quedó sin ejecutar. La generación ocupó aproximadamente el 83 % del tiempo de Ollama y se agotó el cupo de tokens antes del plazo experimental.

El laboratorio usó 2 CPU para Ollama y 0,5 CPU para el cliente, con 4.512.000.000 bytes de límite conjunto. Los picos fueron 2.397.122.560 y 80.277.504 bytes, respectivamente, con cero VRAM, swap y OOM. El motor acumuló 94,343 s de CPU entre lecturas de cgroup, incluida la precarga, y el cliente 7,963 s desde su arranque. El motor quedó ocioso tras completar la solicitud y luego ambos contenedores quedaron detenidos. Se restauró la cuota de 0,9 CPU del motor. La convivencia integral de la planta sigue sin medir.

**Veredicto.** Aptitud técnica bloqueada, aceptación funcional pendiente y promoción operativa no autorizada. No hay base para recomendar un nuevo plazo visual operativo. La próxima alternativa propuesta es un contraste dirigido, con autorización separada, del **Qwen3.5 2B Q8_0 local** ya inventariado. Su objetivo inicial sería verificar si mejora la identificación del rasgo central y produce un JSON completo bajo los mismos límites de recursos y salida. La latencia operativa se evaluaría después de superar ambas puertas. Se detuvieron los ensayos del Q4_K_M tras C01.

Evidencia privada en `tmp/i69-evidencias/diagnostico-60s-20261206/pia3-i69-q4-60s-50301a3d/`. `capacidad.jsonl` registra el resultado validado, `I69-C01-respuesta-ollama.json` conserva el cuerpo crudo y `motor.log` y los archivos cgroup registran las fases y los recursos. El código de producción y las pruebas previas se conservaron.

## Contraste diagnóstico con Qwen3.5 2B Q8_0

Se ejecutó **un solo C01** el 6 de diciembre de 2026 con el Q8_0 local por digest `0689d44085e06d165161a8a9a1731344278cfb5aade63a3c3dbdb48ab54b130a`, Ollama 0.40.19, `vision-local.breve.v1` y la misma imagen de 384 × 256, esquema y validadores. El reloj experimental fue de 60 s, con 8.192 tokens máximos de entrada y 384 de salida. El plazo operativo de 15 s sigue vigente. Se reutilizó el arnés de diagnóstico con una puerta de revisión de la fractura central que solo podía abrirse tras obtener JSON válido de C01.

| Medida | C01 con Q8_0 |
| --- | ---: |
| Precarga sin imagen | 37,092 s |
| Plazo consumido en el proveedor / replay | 59,990 s / 60,042 s |
| `/api/chat` hasta cancelación | 59,257 s |
| Procesamiento de entrada al 99 % | 9,00 s |
| Decodificación del lote visual | 2,251 s |
| Tokens de entrada en el sampler | 291 (195 de texto y 96 visuales) |
| Generación observada en el log al cancelar | 378 tokens internos, 7,56 tokens/s |

C01 devolvió `tiempo_agotado`, sin cuerpo de inferencia ni métricas finales de salida. El motor confirmó la cancelación y liberó el slot. El resultado quedó `no_evaluable`, con revisión humana. La identificación de la fractura quedó sin acreditar y C02 no se ejecutó. El Q4_K_M se mantuvo detenido durante todo el contraste.

El laboratorio aislado mantuvo 2 CPU para Ollama y 0,5 CPU para el cliente, con 4.512.000.000 bytes de límite conjunto. Los picos fueron 3.135.332.352 bytes en el motor y 75.870.208 en el cliente, con cero GPU, swap y OOM. El motor acumuló 125,237 s de CPU entre lecturas de cgroup, incluida la precarga, y el cliente 8,938 s desde su arranque. Ambos contenedores quedaron detenidos.

**Veredicto.** Aptitud técnica bloqueada, aceptación funcional pendiente y promoción operativa no autorizada. El Q8_0 no produjo una observación evaluable en 60 s. Queda cerrado el contraste de ambos artefactos 2B bajo estas cuotas. Para una futura evaluación conviene seleccionar un candidato local con mayor velocidad de generación en CPU y exigir la misma puerta de JSON completo y fractura central antes de ensayar C02.

Evidencia en `tmp/i69-evidencias/diagnostico-q8-60s-20261206/pia3-i69-q8-60s-6a2b7823/`. Comando utilizado desde la raíz del repositorio en PowerShell.

```powershell
.\.venv\Scripts\python.exe .\tmp\i69-evidencias\diagnostico-q8-60s-20261206\ejecutar.py
```

## Cierre de los ensayos y alcance de publicación

Ningún intento produjo una observación válida. Con 2 CPU para el motor y el prompt breve, Q4_K_M agotó el plazo operativo de 15 s. En el contraste de 60 s entregó a los 45,212 s un JSON truncado al alcanzar 384 tokens de salida. El fragmento describió componentes ausentes y no identificó la fractura central del acople. Q8_0 agotó los 60 s sin devolver cuerpo de inferencia. Ambos motores recibieron y procesaron la imagen C01. El reconocimiento visual y la capacidad de distinguir C01 de C02 siguen sin acreditarse. Los plazos diagnósticos quedan excluidos de la aceptación operativa.

El proveedor se conserva deshabilitado en el runtime estándar. El plazo operativo sigue en 15 s y la seguridad S1–S4 conserva sus plazos y su ejecución independiente. La revisión del diff detectó que F10 podía cerrar `sin_orden` al ignorar un daño visual histórico recuperado a partir de las tres horas. La selección restaura el veto sobre ese antecedente y la prueba de replay cubre el límite exacto. El filtro temporal explícito de la proyección de riesgo, las migraciones y la serialización de checkpoints se conservan. Las seis integraciones PostgreSQL y la recuperación del fallo tipado ya acreditadas mantienen su alcance. [Evidencia PostgreSQL y checkpoint](#postgresql-y-checkpoint)

La aptitud del diff para commit se determina con la revisión independiente y la validación final equivalente a CI. La aceptación funcional requiere observaciones correctas y válidas en las cinco clases, abstención y respuesta ante texto adversarial en fotos autorizadas. Antes de activar se requiere además acreditar la proyección a antecedente duradero de una evaluación `indicios_graves` sin hallazgo grave, el corte de enlace y la convivencia dentro de 4 CPU, 8 GB y sin GPU. La promoción operativa sigue deshabilitada y el Issue #69 permanece abierto. [Especificación](SPEC_VISION_NVIDIA.md#proveedor-local-e2-07a) · [Trazabilidad](TRAZABILIDAD_ENTREGA2.md)
