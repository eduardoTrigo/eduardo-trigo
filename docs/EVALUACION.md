# Evaluación y evidencias por entrega

Base `ab94c40`. No ejecutar pruebas sobre datos habituales. Cada resultado debe indicar commit, revisión oficial, entorno, escenarios, modelos/digests, parámetros, fecha, muestras, omisiones y alcance. Evidencia privada fuera de Git; registrar rutas saneadas o referencias a commits/artifacts. Los tests con dobles no sustituyen integración ni simulador.

## Presentación de Entrega 2 — 10/12/2026

**Presentar el candidato funcional `79514cf` del PR #96**, con el alcance parcial de esta evidencia. Imagen `pia3-e2-ordenes-integradas:20261210-122228`, evaluación oficial 76,6/100, 68,97 puntos sobre 90 de 93 medidos y cero eliminatorias. D1 obtuvo 100%. El `meta.json` registra la base `64bd429` de la evaluación con cambios locales. La correspondencia entre fuentes e imagen quedó documentada en el PR. El commit documental `0049454` obtuvo CI exitosa. Evidencia privada en `tmp/E2-RESULTADO-76.zip`. [PR #96](https://github.com/eduardoTrigo/eduardo-trigo/pull/96) · [CI de `0049454`](https://github.com/eduardoTrigo/eduardo-trigo/actions/runs/48601513864).

| Requisito | Evidencia y límite de acreditación |
|---|---|
| G1, ejecución | En el ensayo histórico del #90, Servipat ejecutó la I-VIB `OT-654cc52bfc6d5b02b30e43aa3c7e6fc0`. El simulador entregó la `NotaCierre`, el inspector validó su procedencia y MQTT confirmó `Ejecutada`, revisión 5. G1 quedó sin datos en la corrida de 76,6. La consulta de solo lectura de `eduardo-trigo` dio 28 órdenes `PendienteAprobacion`, 15 publicaciones de pendientes enviadas y 13 revisiones vigentes sin outbox. No había ninguna aprobación registrada que habilitara un nuevo despacho. |
| G2, cierre propio | El ensayo dirigido histórico dejó `OT-76521a50fd5052fab3c68f558f409a21` en `Cerrada`, revisión 6, con corrección del supervisor. El consumo de 48 `FC-CART-25` dejó 48 unidades físicas, 0 reservadas y 48 disponibles. La repetición fue idempotente. Evidencia privada en `tmp/issue90-g2-revision-humana.json` y `tmp/issue90-g2-consumo-final-20261209-230743.txt`. Falta un recorrido integral nuevo en el candidato. |
| G3, contratista | El inspector dejó la primera orden Servipat en `Observada`, revisión 6, con confirmación MQTT. Para continuar hacen falta aclaración acreditada del cierre y registro autorizado de ingreso/egreso vinculado con la revisión aprobada. La segunda I-VIB dirigida `OT-959750c9e73e52f9901f10d239ab6c3c` obtuvo aprobación, pero su despacho quedó bloqueado tras vencer la liberación. El cálculo positivo de USD 320 corresponde a un caso sintético independiente. La certificación y la habilita de una orden real siguen pendientes. |
| F02 y F07 | En F02/B-102 hubo escalados de parte por golpeteo y de sensor por vibración. La evidencia revisada carece de confirmación causal suficiente para justificar una reparación o un cambio mínimo en el diagnóstico. F07 conserva la limitación de evidencia pública documentada abajo. |
| F3 y visión | Recuperación durable acreditada en ensayo dirigido. F3 integral sigue pendiente. Se conserva la implementación visual con su acreditación local pendiente y el proveedor desactivado. |

En esta intervención se inició únicamente el PostgreSQL existente para la consulta de órdenes en transacción de solo lectura y se detuvo al terminar. No hubo nuevas transiciones humanas ni cambios funcionales. Las pruebas focalizadas de Central, cierres y relay dieron 32 aprobadas:

```powershell
& .venv/Scripts/python.exe tmp/issue92-pytest.py -o pythonpath=tests tests/test_ordenes/test_cierres.py tests/test_ordenes/test_central.py tests/test_ordenes/test_checkpoint_outbox.py -q -rs
```

Arranque operativo con los contenedores existentes, desde la raíz y con la configuración vigente:

```powershell
docker --context desktop-linux compose -p eduardo-trigo start
```

La evidencia de 76,6 se conserva para la presentación. Solo si se incorpora una mejora funcional posterior, realizar una evaluación con el motor aislado y descartable de [DevSecOps](DEVSECOPS.md), con las imágenes ya disponibles y `$env:DOCKER_CONTEXT` apuntando a ese motor. El corrector elimina los volúmenes de su proyecto descartable entre escenarios. Usar la revisión oficial `d361e2d` y la imagen funcional que se vaya a presentar:

```powershell
$repoE2 = (Get-Location).Path
$salidaE2 = Join-Path $repoE2 ('tmp/Evaluacion-E2-final-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
$env:PIA3_AGENTE_IMAGEN = '<imagen funcional ya disponible en el motor aislado>'
& .venv/Scripts/python.exe ../academia2026-tp/correccion/corregir.py --repo $repoE2 --escenarios tormenta-perfecta sin-luz contratista fuga-sin-enlace --sin-construir --rapida 1800 --gracia 60 --salida $salidaE2
```

## E1
Tag `v1.0.0-entrega1` → `2d17e290dfa4ad0cf5e267fa732542aaeeb1451b`. Corrector histórico 47,33 puntos sobre 63 medidos (75,1/100, 30/11; corrida previa #13: 47,26 y 75,0/100), conservar informe original y su alcance; consultar [evaluación final E1](https://github.com/eduardoTrigo/eduardo-trigo/blob/ab94c409a4126b6f4839892026f50baef096c701/docs/EVALUACION_FINAL_ENTREGA1.md). S1 real 8,106 s en fuga sin enlace histórico. Revalidar bajo carga E2.

## E2-R05 — evaluaciones oficiales del 8/12/2026

| Commit | Nota | Puntos medidos | Resultado automático | Evidencia local |
|---|---|---|---|---|
| `6927317` | 58,5/100 | 73 de 93 | No aprobado | `tmp/Evaluacion-E2-20261208-162822/` |
| `ac5c1c3` | 65,7/100 | 88 de 93 | Aprobado | `tmp/Evaluacion-E2-20261208-184210/` |
| `ef375f4` | 74,2/100 | 88 de 93 | Aprobado | `tmp/Evaluacion-E2-20261208-215450/` |

Las tres corridas usaron `tormenta-perfecta`, `contratista`, `fuga-sin-enlace` y `ataque`, con reloj por eventos, `--rapida 1800 --gracia 60` y cero eliminatorias. Referencias locales de cada corrida en `meta.json`, `informe.md` y `resultado.json`.

Entre `6927317` y `ac5c1c3`, D1 pasó de sin datos a 100% y D2 de 0% a 33%. Los porcentajes A2 41%, A3 42%, B1 34%, E1 50% y E2 50% corresponden a `ac5c1c3`, no a la evaluación más reciente de cuatro escenarios. En `ef375f4`, A2 51%, A3 54%, B1 39%, D2 67%, E1 75% y E2 50%; B2, D1, E3, F1 y F2 al 100%. F3 y G1 quedaron sin datos en `ef375f4`. G2 y G3 requieren revisión manual. La visión local sigue sin acreditación efectiva.

## E2-R05 — sin-luz del 9/12/2026 (issue #92)

Base `a6df693`, imagen local `e2-ef375f4`, corrector `d361e2d`, reloj por eventos con rápida 1800, lenta 5 y gracia final 60 s. La corrida midió 51 de 93 puntos y obtuvo 15/100, cero eliminatorias, B1 0%, D2 0% y F3 0%. F07 (`F-201B`) quedó sin orden y al corte no había una orden pendiente. Evidencia en `tmp/Evaluacion-F3-20261209-010732/`. [Resultado registrado en el issue](https://github.com/eduardoTrigo/eduardo-trigo/issues/92#issuecomment-7540195613).

- Los eventos Docker registran los cinco apagados y ningún nuevo `start` antes de la limpieza. El simulador registró el restablecimiento. Su callback llama `start()` por contenedor sin ordenar ni aislar excepciones, y Docker rechaza unir el namespace de un contenedor detenido. El orden de intentos y la primera excepción de esa corrida quedan sin confirmar. El worker ahora tiene su propio namespace en `planta-lan` y reintenta la inicialización con PostgreSQL en el mismo proceso. [Comprobación de Moby v28.1.1](https://github.com/moby/moby/blob/v28.1.1/daemon/container_operations.go#L3682-L3689).
- `sin-luz.log` contiene 26 apariciones de `database is locked`, incluidas dos trazas que fallan en `sensor_store.interrumpir` al sincronizar la generación MQTT, a las 01:08:34 y 01:08:44 de Buenos Aires. También hubo un timeout de carga de Ollama. La secuencia de B1 extraía la muestra antes de esa escritura. Una prueba con SQLite y el diferencial de F-201B reproduce la pérdida y verifica el reintento dentro de la generación vigente. F-201B aparece en una consulta al historian del carril de partes. Las trazas de B1 carecen del tag de las muestras afectadas. La posible procedencia de las notas adicionales de sesiones MQTT previas y la causa completa de la ausencia de la orden F07 siguen sin confirmar.
- F3 sigue sin acreditarse. La aceptación requiere una orden pendiente antes del corte, reinicio efectivo y conservación del mismo ID y estado, sin duplicación ni retroceso a `Borrador`.

Validación local sobre `a6df693` más el diff del issue, con Python 3.12.10, Psycopg 3.3.9 y libpq 18.4. La reproducción B1 falla en ambas variantes de la base y pasa con el cambio usando un bloqueo real de SQLite. La selección de conectividad, worker, relay, B1 y RAG dio 172 aprobadas y 14 omitidas. Incluye un handshake real de libpq que vence ante un socket local sin respuesta. El arranque con DNS y PostgreSQL intermitentes se probó con dobles. Ruff, `pip check`, `git diff --check` y las tres variantes de `docker compose config` pasaron. Compose conserva 4 CPU y 7616 MiB de límites agregados.

La regresión local con el corpus oficial existente dio 1644 aprobadas, 148 omitidas y cero fallos en 895,91 s. El informe está en `tmp/issue92-regresion-final.xml`. El lanzador local `tmp/issue92-pytest.py` permite reproducir la ejecución en esta unidad Windows, donde los permisos de los directorios temporales de Pytest requirieron un ajuste limitado a la ruta de prueba. La ejecución completa se hizo fuera del sandbox para que MCP pudiera abrir la tubería stdio. Tras preservar el error terminal de saldos incompatibles se repitieron las 21 pruebas de `test_operativo.py` y `test_postgres.py`, y se verificó con un doble que ese conflicto termina el arranque sin transferir B1.

```powershell
$env:PIA3_RAG_CORPUS = (Resolve-Path data_runtime/corpus-oficial.zip).Path
& .venv/Scripts/python.exe tmp/issue92-pytest.py -q -rs --junitxml=tmp/issue92-regresion-final.xml tests
```

El motor Docker local no estaba iniciado. Quedan pendientes el arranque con PostgreSQL detenido en un laboratorio existente, la integración con el candidato reconstruido y la verificación oficial de F3. La imagen histórica evaluada no incluye estos cambios.

### Segunda corrida de sin-luz — 9/12/2026, issue #92

Commit funcional `f230a409215f30582a546a470aed830f3b09f230`, imagen `e2-f230a40`, corrector `d361e2d`. Reloj por eventos rápida 180, lenta 5, gracia 90 s; reinicio previo del broker y aislamiento por `com.docker.compose.project=alumno-eduardo-trigo`. Evidencia privada: `PIA3-E2-F3-R02-RESULTADOS.zip` (`tmp/Evaluacion-F3-20261209-103206/`). Aprobación parcial 61,8/100 (33,99 puntos sobre 55 medidos de 93), cero eliminatorias; 43 mensajes válidos, 24 latidos, ningún hueco largo. A1 89%, A2/A3 78%, A4b 89%, B1 59%, D2 0%, E3/F1/F2 100%, F3 0%. No comparar causalmente con la corrida anterior: velocidad, gracia, broker y peso medido cambiaron.

- `sim-sin-luz.log` registra apagado de los cinco servicios a las 10:37:57–58 y encendido a las 10:38:12–14 (hora argentina). PostgreSQL registra recuperación automática y aceptación de conexiones a las 10:38:14; el agente reconecta a MQTT a las 10:38:19. El worker vuelve a consultar y conserva el corpus de 701 fragmentos (ingesta sin cambios); Ollama vuelve a cargar el modelo. El archivo de eventos Docker solo cubre el tramo final desde 10:38:38, por lo que el reinicio se acredita con los logs, no con ese archivo.
- Cero apariciones de `database is locked` en `sin-luz.log` (26 en la corrida anterior). No demuestra ausencia de contención en otros escenarios ni atribución exclusiva al parche. No iniciar migración de almacenamiento sin evidencia de pérdida persistente.
- Los 10 eventos B1 son `SinNovedad` de partes; no hay `Escalado` ni publicación de órdenes. `postgres-final.txt`: consulta exitosa, cero órdenes y cero filas de outbox de órdenes. F3 oficial sigue en 0% por ausencia de una orden pendiente antes del corte. La recuperación de servicios está acreditada en este ensayo; no la conservación del ID y estado de una orden.
- F07/F-201B permanece activa. No se dispone de la serie nativa de diferencial previa al apagón en este ZIP. Las lecturas locales posteriores (1,1 y 1,4 kg/cm²) no prueban superar el límite oficial de 1,5. No bajar umbrales ni utilizar la verdad del corrector en runtime. Siguiente paso: contrastar historian público, recepción MQTT y B1; probar un recorrido dirigido con una orden válida y conservar separado el resultado oficial. Issue #92 permanece abierto para la acreditación F3.

### F-201B antes del corte de `sin-luz` — 10/12/2026, issue #92

Replay offline del simulador `d361e2d`, escenario oficial sin cambios, semilla 404 y worker B1 de `79514cf`. Entre las 06:30 y el corte de las 15:30 del 6/11 (hora simulada argentina), las 3.240 lecturas del transmisor, una por paso físico de 10 s, fueron de calidad `buena` y se mantuvieron entre 1,00 y 1,12 kg/cm². El catálogo fija alarmas en 0,15 y 1,50 kg/cm². El worker recibió todos los payloads en memoria y registró cero episodios en SQLite de ensayo. Las 540 muestras del historian dieron el mismo intervalo. La corrección por caudal de FC48-3 §7.1, con FT-401 simultáneo, dio 0,994–1,098 kg/cm², dentro del rango normal del manual. Las dos notas generadas que mencionaron diferencial se refirieron a F-201A.

Con tres lecturas separadas por 60 s simulados, el mismo worker abrió un episodio a 1,50 y otro a 1,80 kg/cm², en controles independientes. El control a 1,49 quedó sin episodio. En este replay, el primer bloqueo es la ausencia de evidencia de alarma antes del corte. El escenario anuncia colmatación y una orden pendiente previa al corte, pero su telemetría reproducida no satisface la alarma. Sigue faltando la serie MQTT o del historian archivada de la corrida en vivo para confirmar su causa individual. Corresponde contrastar esa captura o pedir a la cátedra una revisión del escenario que entregue evidencia pública suficiente antes del apagón.

Evidencia local en `tmp/f07-79514cf-precorte.json`, reproducible con `.venv/Scripts/python.exe tmp/f07-79514cf-precorte.py` y la revisión oficial indicada en el directorio hermano `academia2026-tp`. El replay usa el transporte en memoria y notas generadas sin audio. El corrector no se ejecutó.

Pruebas focalizadas de detección, ingreso MQTT con dobles, SQLite, publicación y clasificación de partes: 159 aprobadas y 7 omitidas por requerir PostgreSQL aislado.

```powershell
& .venv/Scripts/python.exe tmp/issue92-pytest.py -o pythonpath=tests tests/test_sensor_detection.py tests/test_sensor_mqtt.py tests/test_sensor_store.py tests/test_b1_publication.py tests/test_part_classification.py -q -rs
```

## E2-R02 y R05 — ensayos dirigidos del issue #94

El alumno ejecutó `../contrastar_f07.py` sobre un replay offline del escenario oficial `sin-luz`. Antes del apagón hubo 540 muestras de F-201B, con diferencial entre 1,00 y 1,12 kg/cm² frente al umbral oficial de 1,50. Hubo cero cruces y cero aperturas B1. Pasaron los tres controles sintéticos del detector. Esta ejecución y la segunda corrida del issue #92 corresponden a ensayos distintos.

### Criterio de diagnóstico F07

Sobre el escalado B1 por diferencial alto, se toma una ventana de hasta tres minutos al corte del incidente. Se exige una subida con diferencial sostenido sobre alarma, un manómetro confirmado dentro de la misma ventana, caudal FT-401 y baja succión simultánea en las tres bombas. Se admite el parte del manómetro cuando su propia lectura alta generó un escalado B1. Se compara el manómetro con las muestras del transmisor que rodean su lectura y la diferencia admisible de 0,05 kg/cm² del FC48-3 §9.5. Los extremos del caudal y del diferencial acotan la corrección al caudal de diseño de 2.400 m³/d según FC48-3 §7.1. Un caudal alto con diferencial corregido dentro del rango normal de FC48-3 §3.2 o un manómetro discrepante deja sin propuesta de cambio.

Python reúne las mediciones, las contradicciones y las secciones aplicables de MBP-4 §§6.9, 7.5 y 13.1 y FC48-3 §§7.1 y 9.5. Qwen emite un juicio tipado entero (0 insuficiente, 1 favorable, 2 contradictorio); solo el 1 permite continuar. Después del juicio, Python construye la propuesta con la ficha del catálogo. El reviewer reconstruye la propuesta y comprueba evidencia, citas y BOM antes de pedir el juicio semántico local. Para F-201B, `T-F-CAR` incluye 48 `FC-CART-10` y el dominio calcula USD 816 a partir del catálogo. El stock de yacimiento se evalúa con los saldos operativos de PostgreSQL. Sin stock acreditado, el plan completo pasa a `PendienteAprobacion`.

El criterio usa FT-401 como indicador del caudal por los filtros. Una ventana sin caudal comparable, una discontinuidad, una discrepancia del manómetro o falta de baja succión impide proponer el cambio. La atribución durante fugas o bypass y la disponibilidad de partes nativos contemporáneos quedan pendientes de verificación. El replay del alumno y el ensayo dirigido tienen distinta procedencia.

### Pruebas focalizadas

Python 3.12.10 sobre `5619dcc` más el diff de #94. Se verificaron B1 con muestras sintéticas, selección y abstención con doble de Ollama, ausencia de manómetro o caudal, discrepancia instrumental, caudal alto, falta de baja succión, rechazo de citas ajenas y de un BOM alterado, `T-F-CAR`, decisión de dominio sin stock acreditado y las regresiones I-VIB/I-VAL. Las cinco secciones del ZIP oficial y el resumen de una serie B1 de 61 puntos caben en el contexto.

```powershell
$env:PIA3_RAG_CORPUS = (Resolve-Path data_runtime/corpus-oficial.zip).Path
./.venv/Scripts/python.exe -X utf8 -m pytest -p no:cacheprovider -o "pythonpath=tests tests/test_ordenes" tests/test_ordenes/test_f07.py tests/test_diagnostico_llm.py tests/test_contexto_diagnostico.py tests/test_sensor_detection.py tests/test_ordenes/test_catalogo.py tests/test_ordenes/test_aprobacion.py tests/test_ordenes/test_workflow_postgres.py -q -rs --tb=short -k 'f07 or inspeccion or compacto or compacta or causal or candidatos or f10_tipado or contraste or t_f_car or stock_desconocido or sostenid or corte_real_de_proceso'
```

Resultado de la selección focalizada, 81 aprobadas y 5 omitidas por PostgreSQL aislado. Docker Desktop devolvió acceso denegado al motor Linux en esta sesión. La prueba PostgreSQL del workflow F07 y el corte real de proceso I-VAL quedaron preparados para el laboratorio, junto con los siguientes ensayos de Qwen y recuperación de servicios. Resultado histórico de esa sesión: los ensayos reales aún estaban pendientes; sus resultados posteriores se registran abajo.

### F07 dirigido con Docker, PostgreSQL y Qwen

Desde PowerShell en la raíz, reutilizar el laboratorio aislado E2-R02 `pia3-e2-r02-dirigido`, su Compose del simulador `libre`, base con esquemas 001–004, corpus oficial, credenciales vigentes y almacén local de modelos montado en solo lectura. No crear ni descargar modelos durante este ensayo. El nombre de proyecto y la red del archivo de entorno deben corresponder al laboratorio ya existente. El caso usa la hora y el catálogo público del simulador. Los valores de diferencial, manómetro, caudal y succión son muestras de ensayo y quedan identificados por el incidente `INC-ENSAYO-F07-…`. El ensayo ejecuta el detector B1 y carga su escalado y parte sintético en el inbox PostgreSQL. La inferencia, recuperación documental y persistencia pasan por el worker operativo. La planta debe estar energizada y en marcha y el laboratorio debe carecer de saldo de apertura para `FC-CART-10` en el yacimiento.

```powershell
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$OutputEncoding = [Text.UTF8Encoding]::new($false)
$env:PIA3_LLM_MODELOS = (Resolve-Path data_runtime/modelos_llm).Path
$compose94 = @('--project-directory', (Get-Location).Path, '-p', 'pia3-e2-r02-dirigido',
  '--env-file', 'tmp/e2-r02-lab/.env', '-f', 'tmp/e2-r02-lab/sim.json',
  '-f', 'docker-compose.yml')
$env:PIA3_AGENTE_IMAGEN = 'pia3-e2-issue94:5619dcc-local'
$archivo94 = (Resolve-Path tests/test_ordenes/ensayo_f07.py).Path
function Ejecutar-Ensayo94($Paso, $Id) {
  docker compose @compose94 run --rm -T --no-deps -e PIA3_ENSAYO_94=1 -v "${archivo94}:/tmp/ensayo94.py:ro" ordenes-operativo python /tmp/ensayo94.py $Paso $Id
  if ($LASTEXITCODE -ne 0) { throw "Falló el ensayo $Paso" }
}
function Leer-Ensayo94($Paso, $Id) {
  Get-Content -Raw -Encoding utf8 $archivo94 | docker compose @compose94 exec -T -e PIA3_ENSAYO_94=1 ordenes-operativo python - $Paso $Id
  if ($LASTEXITCODE -ne 0) { throw "Falló la lectura $Paso" }
}
docker build -t $env:PIA3_AGENTE_IMAGEN .
if ($LASTEXITCODE -ne 0) { throw 'Falló la construcción de la imagen' }
docker compose @compose94 stop ordenes-operativo
docker compose @compose94 up -d --wait --no-build --pull never broker enlace sim postgres agente-planta ollama-llm central-ordenes
if ($LASTEXITCODE -ne 0) { throw 'Falló el arranque del laboratorio' }
$idF07 = [Guid]::NewGuid().ToString('N')
Ejecutar-Ensayo94 f07 $idF07
```

El resultado esperado es una selección Qwen y revisión semántica favorable, con el manifiesto local verificado, una orden `PendienteAprobacion` con `T-F-CAR`, 48 `FC-CART-10`, costo USD 816 y motivo `stock_no_verificado`. Una abstención queda registrada como espera del incidente. Guardar la salida y el motivo del checkpoint si falla el ensayo.

### Recuperación dirigida con una orden I-VAL previa al corte

En la misma sesión y con el worker continuo detenido, generar una orden independiente con descarga sintética de B-102. El ensayo acredita su persistencia antes del corte. Arrancar el worker continuo y esperar a que el outbox confirme ambas publicaciones. El corte de los cinco servicios usa el mismo proyecto y conserva sus volúmenes.

```powershell
$idF3 = [Guid]::NewGuid().ToString('N')
Ejecutar-Ensayo94 recuperacion $idF3
$cidF3 = "INC-ENSAYO-RECUPERACION-$idF3"
docker compose @compose94 up -d --wait --no-build --pull never ordenes-operativo
if ($LASTEXITCODE -ne 0) { throw 'Falló el arranque del worker' }
for ($i = 0; $i -lt 30; $i++) {
  $antes = Leer-Ensayo94 estado $cidF3
  $foto = $antes | ConvertFrom-Json
  if ($foto.outbox[0][2] -eq 'enviado' -and $foto.outbox[1][2] -eq 'enviado') { break }
  Start-Sleep -Seconds 2
}
if ($foto.outbox[0][2] -ne 'enviado' -or $foto.outbox[1][2] -ne 'enviado') { throw 'Falta acuse MQTT antes del corte' }
$antes | Set-Content -Encoding utf8 "tmp/issue94-$idF3-antes.json"
$servicios94 = @('agente-planta', 'ordenes-operativo', 'central-ordenes', 'ollama-llm', 'postgres')
docker compose @compose94 stop -t 0 @servicios94
if ($LASTEXITCODE -ne 0) { throw 'Falló el corte dirigido' }
docker compose @compose94 ps -a @servicios94
docker compose @compose94 up -d --wait --no-build --pull never @servicios94
if ($LASTEXITCODE -ne 0) { throw 'Falló la recuperación' }
$despues = Leer-Ensayo94 replay $cidF3
$despues | Set-Content -Encoding utf8 "tmp/issue94-$idF3-despues.json"
if ($antes -cne $despues) { throw 'Cambió la orden, el checkpoint o el outbox' }
docker compose @compose94 ps @servicios94
```

La comparación exige el mismo ID, estado, revisión y huella del checkpoint, una fila de orden, dos revisiones y las dos publicaciones confirmadas. El replay vuelve a entregar las dos revisiones del inbox y comprueba que el incidente sigue fuera de la cola de trabajo. Este corte manual comprueba recuperación de servicios y datos en el laboratorio. La prueba del corte entre el commit de una transición y la escritura del checkpoint está en `test_corte_real_de_proceso_despues_de_confirmar`, con PostgreSQL y el adaptador de ensayo existentes. El corrector `sin-luz` sigue siendo una validación separada.

### Resultados dirigidos del 9/12/2026 — rama #94 (base 5619dcc)

- F07 v1: inferencia Qwen3.5 2B Q8_0 real, 380 tokens de entrada, 4 de salida, 19,041 s; abstención. F07 v2: 410/400 tokens reales, 4 de salida, 20,655 s; `tokens_contexto_agotados`. No se generó orden en estos dos ensayos. El parche v2 superó 9 pruebas focalizadas (2 omitidas). La v3 redujo la entrada a 360/400 tokens pero se abstuvo dos veces (18,024 s y 1,788 s con reutilización de contexto compatible con caché).
- F3 dirigido: incidente `INC-ENSAYO-RECUPERACION-82f0d280e2f546aabb5e588cc81a0901`, orden `OT-3a2ca6e6fa095226bf8607213c9ccea6`, I-VAL, `PendienteAprobacion`, revisión 1, checkpoint 12, USD 1900, 1 TX-VAL-KIT. Inferencia local real: 197 tokens de entrada, 2 de salida, 10,088 s, reviewer determinista favorable. Entrada de ensayo sintética identificada. Dos publicaciones confirmadas antes del corte. Los cinco servicios del proyecto aislado se detuvieron con `stop -t 0` y recuperaron con `up --no-recreate` conservando volúmenes. El modo `replay` devolvió JSON idéntico al anterior, con la misma huella del checkpoint, una orden y dos revisiones/outbox, sin duplicación del incidente. Resultado: `RECUPERACION DIRIGIDA F3: OK`.
- Evidencia local: `tmp/issue94-82f0d280e2f546aabb5e588cc81a0901-antes.json` y `-despues.json`, más salida PowerShell. Imagen de ensayo `pia3-e2-issue94:5619dcc-local`; código de prueba montado con corrección de `PlanPublicable.repuestos` y diagnóstico nulo. Acreditación dirigida de recuperación de orden; F3 oficial permanece 0% en la corrida histórica y falta corrector consolidado. No se acredita captura MQTT nativa de F07 mediante este ensayo.

### Consolidación de F07, F09 y F10 — 9/12/2026

Modelo textual real Qwen3.5 2B Q8_0, Ollama 0.40.19, digest `0689d44085e06d165161a8a9a1731344278cfb5aade63a3c3dbdb48ab54b130a`, sin GPU, residencia informada 2369666414 bytes. Corpus oficial 701 fragmentos, PostgreSQL real y laboratorio `pia3-e2-r02-dirigido`. Las series y partes son sintéticos y se identifican como ensayos; no son mediciones nativas. El simulador aporta fecha y catálogo público, y el transporte del historian del ensayo es un doble. Los ensayos finales montaron `src` actualizado en `/candidato` en solo lectura con `PYTHONPATH=/candidato`; no se reconstruyó una imagen por cada cambio. El modelo y reviewer de F07/F09 son dos llamadas semánticas separadas al mismo modelo, no modelos independientes.

| Ensayo | Resultado comprobado | Diagnóstico / reviewer (entrada real; tiempo) |
|---|---|---|
| F07, `juicio-filtro.v1` y `revision-filtro.v3` | F-201B, `T-F-CAR`, 48 `FC-CART-10`, USD 816, `PendienteAprobacion`, stock y riesgo estructural no verificados. Orden `OT-8e7ede44277d5beb918bec89f05887b0`, revisión 1, checkpoint 14. Dos publicaciones enviadas. | 371/400; 18,500 s / 383/400; 19,258 s. Ambos favorables. |
| F09, `juicio-raiz-causal.v2` y `revision-hipotesis-causal.v2` | B-101 observado, F-201B raíz probable, MBP-4 §§6.9 y 6.11, reviewer favorable, checkpoint 6, `espera_evidencia` / `hipotesis_causal_revisada`, sin propuesta ni orden. | 304/400; 15,608 s / 286/400; 15,290 s. Ambos favorables. |
| F10 | B-102, descarga electrónica 132 kg/cm², manómetro 1635,6795 psi homologado a 115 kg/cm², variables relacionadas normales; MBP-4 §6.12, reviewer determinista favorable, checkpoint 6, `sin_orden` / `f10_corroborada`, sin orden. | Sin inferencia adicional para el diagnóstico/reviewer. |

F09 inicial se abstuvo con vibración plana; el segundo ensayo con tendencias también se abstuvo. El contraste final incorporó caudal FT-401 descendente (2150 a 1950 m³/d), diferencial de F-201B creciente (1,65 a 2,15), F-201A estable (1,0), succión B-101 decreciente (0,82 a 0,70) y vibración creciente (3,3 a 6,2). La presentación preserva primera/última medición y alarmas. El nivel TK-301 no se verificó; se conserva la hipótesis provisional y no se autoriza reparación por este resultado. F10 inicial rechazó correctamente una unidad local incorrecta (B-102 usa psi); corregir el fixture no cambió el código productivo.

Evidencia local consolidada: `../ISSUE94-CONSOLIDADO.zip` (diff de 11 archivos, dos archivos nuevos de ensayo/pruebas y cinco JSON). `tmp/issue94-f07-acreditado.json`, `tmp/issue94-f09-836d77f4e51446f2a585c6393b3dc792.json`, `tmp/issue94-f10-acreditado.json` y los dos JSON F3 anteriores. Los JSON F3 son idénticos byte por byte; F07 tiene ambos registros outbox enviados. Los archivos de evidencia permanecen fuera del commit de código si no se incorporan explícitamente a un registro aprobado. Las fechas de mediciones pertenecen al reloj simulado y no a la fecha de ejecución.

Regresión del candidato sobre `5619dcc`: Ruff `check src tests` aprobado, `git diff --check` sin errores; pytest `tests -o "pythonpath=tests tests/test_ordenes" -p no:cacheprovider -q -rs` con **1657 aprobadas, 150 omitidas, 0 fallos, 119,49 s**. Selección focalizada previa F07/F09/F10/causal: 30 aprobadas, 2 omitidas, 171 deseleccionadas. Las omisiones incluyen integraciones PostgreSQL, MCP y tools que requieren entornos específicos; no se consideran aprobadas. CI, integraciones pertinentes y recorridos nativos siguen pendientes. El resultado F3 oficial histórico no se modifica; los cinco recorridos dirigidos satisfactorios no equivalen a cinco criterios oficiales completos ni a la aceptación de E2.

Para reproducir los ensayos en el laboratorio ya aislado, mantener el worker continuo detenido y ejecutar `Ejecutar-Ensayo94 f07`, `f09` o `f10` con un GUID nuevo, usando una imagen construida con el candidato consolidado o el montaje de `src` descrito arriba. F07 requiere ausencia de apertura de saldo de FC-CART-10; conservar los JSON y verificar el outbox con el worker después de la generación. No repetir F3 ni generar nuevas órdenes solo para consultar los resultados: usar `estado`, `estado-f09` o `estado-f10` con el identificador original. No usar el laboratorio dirigido como entorno del corrector oficial.

## E2-R06 — extracción residual y diagnóstico general

La evidencia de `ac5c1c3` informada para R06 registra 12 timeouts residuales, dos eventos `fuente_no_disponible` y ninguna propuesta residual exitosa. Los diagnósticos generales llegaron cerca de 60 s. Dos compactos completaron en 13,790 s y 13,096 s, con 243 y 213 tokens de entrada y dos de salida respectivamente.

El cambio local sobre `68b2b69` limita la extracción residual a un intento con candidatos admisibles. Los prompts `diagnostico.v3` y `diagnostico-acotado.v2` comparten series idénticas y agrupan sus campos repetidos en la presentación. Queda pendiente medir latencia y calidad con Qwen local y el simulador.

Pruebas locales de extracción, runtime, partes y diagnóstico con SQLite y dobles de inferencia: 330 aprobadas y 22 omitidas en 200,09 s. Tras agregar el caso de consumo residual previo, la selección residual pasó 10 pruebas. Ruff y `git diff --check` aprobados.

### Evaluación posterior a PR #87 y #89 — 8/12/2026

Corrector `d361e2d`, commit `ef375f48cce1bda9767e00ac38a00e20e6f2e45f`, cuatro escenarios, `--rapida 1800 --gracia 60`. Evidencia privada: `PIA3-E2-RESULTADOS-74-2.zip`. Nota 74,2/100 (+8,5 frente a `ac5c1c3`), 65,3 puntos sobre 88 medidos, cero eliminatorias, 139 mensajes válidos. A1 77%, A2 51%, A3 54%, A4a 75%, A4b 93%, B1 39%, B2 100%, D1 100% (tres decisiones), D2 67% (dos de tres fallas con orden), E1 75%, E2 50%, E3/F1/F2 100%. F3/G1 sin datos; G2/G3 inactivos en corrector. No se evaluaron `martes-tranquilo`, `sin-luz` ni `libre`. No atribuir causalidad individual a cada PR. Regresión local del PR #89: 1630 aprobadas, 148 omitidas, cero fallos; CI aprobada.

### E2-R04 — recuperación del ensayo histórico (issue #90)

Se recuperaron los volúmenes del laboratorio causal, sin borrarlos. PostgreSQL conserva `OT-654cc52bfc6d5b02b30e43aa3c7e6fc0` (Servipat, I-VIB, Observada revisión 6) y `OT-709369acc7135643a7fa267b3faf31ce` (propia, I-VAL, PendienteAprobacion revisión 1); nueve publicaciones en estado enviado. La Central consultada desde el código montado en `/candidato` respondió HTTP 200 tras renovar las credenciales de ensayo. Se recuperaron el historial Aprobada → Ejecutada → Observada, el ingreso de cierre completado, la declaración extraída y su observación. Esto verifica lectura y persistencia sobre datos históricos, no una nueva ejecución completa en el commit actual.

G2: la I-VAL tiene costo de repuestos USD 1900, requiere TX-VAL-KIT sin saldo acreditado, reduce inyección, riesgo sin verificar y fuentes vencidas; el único saldo recuperado es ACE-ISO220, 120 litros. G3: la observación documenta discrepancias (0,9 frente a 9 horas, repuesto no autorizado omitido, prueba indeterminada). Falta aclaración acreditada y registro de ingreso/egreso exigido por CT-SVP-2025 §3.1. No se encontró `comercial.json` en la configuración inspeccionada. No se autorizó una nueva transición ni se emitió habilita. Se mantiene el issue #90 como parcial/bloqueado por evidencia; los ensayos con datos de prueba no sustituyen esta acreditación.

## E2 — línea de base parcial
Fuente: `REALINEACION-PIA3/04-evaluacion-E2.zip`, corrida `Evaluacion-E2-20261207-163805`, `meta.json`, `resultado.json`, `informe.md`. Commit evaluado `33a33651388f8556d64f7c7d18753f3e61b0f53f`, escenarios tormenta-perfecta y contratista, reloj por eventos 1800/5, gracia 60 s. 78,9/100 sobre 78 de 93 pesos activos, sin datos de cinco escenarios; no es resultado del main actual.

| Criterio | Resultado redondeado | Criterio | Resultado |
|---|---:|---|---:|
| A1 | 95% | A2 | 74% |
| A3 | 80% | A4a/A4b | 100% / 86% |
| B1 | 49% | B2 | Sin datos |
| D1 | 100% (muestra limitada) | D2 | 50% |
| E1/E2/E3 | 100% / 50% / 100% | F1/F2 | 100% / 100% |
| F3 | Sin datos | G1 | Sin datos |
| G2/G3 | Inactivos (manuales) | | |

B1: TK-301 sin publicación y notas sin confirmar; D2 B-102 sin orden. Ningún cierre medido. CI PR #76 [run 47913245182](https://github.com/eduardoTrigo/eduardo-trigo/actions/runs/47913245182): 1585 passed, 148 skipped; CI [main 47914678994](https://github.com/eduardoTrigo/eduardo-trigo/actions/runs/47914678994) exitosa; regresión local informada 1586/147/0, no confundida con CI. Evaluar F3 y G1 con muestras positivas, G2/G3 manual con roles. No elevar puntaje artificialmente.

## E2-R01 — arranque aislado

7/12/2026 (Buenos Aires), diff local sobre `ab94c40`, Docker 28.1.1 y Compose 2.35.1. Simulador en modo `libre`, imagen local `planta-sim:latest` (`a496e5e1dfb6)), proyecto y volúmenes propios, LAN interna y broker Mosquitto reales. Contrato instalado 0.2.0 de `ab65b95e911731351dba395817a74a8cc60da2b2`. Se verificaron PostgreSQL 16.16, pgvector 0.8.7, aplicación de 001–004 en volumen nuevo, ingesta y huellas de 701 fragmentos del corpus `83cfec46e9d62b88fcf0ee2767f794fa0fd64ce7277ad41e1d0ccfd20991d1a2`. La Central devolvió HTTP 401 sin token y 200 con planificador. Cuotas cgroup de los cinco servicios comprobadas: 4 CPU y 7,4375 GiB, sin dispositivos GPU asignados.

- **Recuperación real.** Con Ollama ausente, la versión previa quedó con el workflow inactivo tras el fallo de precarga. La corregida siguió transfiriendo B1 y procesó por MQTT una `NotaCierre` sintética hasta `espera_orden`. Tras iniciar Ollama 0.40.19, el primer intento desde el montaje Windows agotó 150 s. El siguiente cargó Qwen3.5 2B Q8_0 en 62,929 s, con digest `0689d44085e06d165161a8a9a1731344278cfb5aade63a3c3dbdb48ab54b130a` y cero VRAM. Sin reiniciar el worker, un escalado sintético ya persistido avanzó a `espera_evidencia`. Desde el volumen Docker de solo lectura, los cinco servicios arrancaron juntos y la primera precarga del mismo digest tomó 32,629 s.
- **Voz y seguridad reales.** Whisper `small-536b066`, heartbeat y mensajes MQTT validados con el contrato. El borrador de una nota de recorrida con audio local se publicó por MQTT en el arranque completo y en contingencia. Para la muestra S1, el evento llegó a los 37,434 s durante la carga desde el montaje Windows, a los 7,082 s durante el arranque con volumen Docker y a los 9,630 y 8,449 s en contingencia. Se midió desde el envío HTTP del audio hasta el evento MQTT. Son observaciones de arranque de un solo host. Las primeras muestras sintéticas transcribieron mal términos de seguridad y las notas `VIVO-` quedaron en revisión manual por la regla vigente.
- **Controles.** 430 pruebas focalizadas aprobadas y 103 omitidas por flags de PostgreSQL e integraciones de workflow. La prueba de recuperación con dobles falló sobre la implementación previa y pasó con el reintento. Ruff, `pip check`, `git diff --check` y las configuraciones Compose pasaron. Quedan como puerta de integración la regresión completa con corpus y CI. El smoke cubre arranque, ingreso durable y un borrador, con acreditación humana, certificación y corrector integral fuera del ensayo.
- **Regresión completa local.** Ejecutada por el alumno sobre el diff de E2-R01, con Python 3.12.10 y el corpus oficial configurado mediante `PIA3_RAG_CORPUS`. Resultado: 1587 pruebas aprobadas, 147 omitidas y 0 fallos en 102,55 s. Las omisiones corresponden a integraciones condicionadas por configuración y servicios aislados. Ruff, `pip check`, las tres configuraciones Docker Compose y `git diff --check` resultaron satisfactorios. El tag `v1.0.0-entrega1` permanece en su commit original. Informe JUnit local: `tmp/e2-r01-regresion.xml`. Quedan pendientes la revisión del PR, CI y revalidación de S1 bajo carga.
- **Revalidación manual por el alumno — 7/12/2026, hora argentina.** Sobre el laboratorio aislado de E2-R01 y el commit `852c3d8`, se reutilizó el volumen externo de modelos en solo lectura. El smoke de voz y MQTT confirmó los seis resultados esperados, con una latencia S1 de 7,680 s frente al límite académico de 30 s. La alerta fue publicada y confirmada antes de la precarga efectiva de Qwen, acreditando la independencia del carril de seguridad durante la indisponibilidad del LLM. Ollama se recuperó automáticamente, con una precarga de 36,456 s y cero VRAM. El consumo puntual agregado de los cinco servicios fue aproximadamente 3,95 GiB. Los contenedores del laboratorio se detuvieron conservando sus recursos. Se mantiene la medición anterior de 7,082 s durante el arranque con volumen Docker. La evaluación integral bajo carga y la incorporación de esta variante al corrector oficial quedan para E2-R05.

- **CI del PR #78.** 1586 pruebas aprobadas, 148 omitidas y 0 fallos. Gitleaks, Ruff, Bandit, pip-audit y las validaciones Docker Compose satisfactorias. Los 41 documentos históricos fueron verificados mediante hashes Git, sin diferencias.

## E2-R02 — evidencia dirigida del issue #65

8/12/2026 (Buenos Aires), diff sobre `3336f06`. Simulador y Mosquitto reales en LAN aislada con SQLite y PostgreSQL propios. Contrato 0.2.0, corpus `83cfec46e9d62b88fcf0ee2767f794fa0fd64ce7277ad41e1d0ccfd20991d1a2`, Ollama 0.40.19 y Qwen3.5 2B Q8_0 desde el volumen local de solo lectura. Se conservó el perfil `historico-compacto` (digest `0689d44085e06d165161a8a9a1731344278cfb5aade63a3c3dbdb48ab54b130a`, 4096 de ventana, 4 CPU y 7,4375 GiB agregados, cero GPU).

| Caso | Evidencia | Resultado |
|---|---|---|
| B1 B-101, B-102 y TK-301 | Borrador con filas sintéticas, confirmación por MQTT y límites de `/api/planta` | B-101 110 kg/cm² publicó `SinNovedad`. B-102 132 kg/cm² publicó `Escalado` por umbral 125. TK-301 quedó `Indeterminado/sin_limites`. El catálogo público declara el nivel como lectura local y carece de umbral. |
| B-101, I-VIB | Escenario `contratista`, F03 introducida mediante el control oficial del simulador, serie MQTT real | B1 escaló tras 120 s simulados, con 8,82 mm/s frente a 7,1. Qwen propuso inspección en 12,893 s (233 tokens de entrada y 2 de salida). Reviewer determinista favorable con MBP-4 §§5.1, 13.2 y 13.3. `OT-e5b21894659b5d6d9675d97bbb5520a6` se publicó con acuse MQTT en `Borrador` y `PendienteAprobacion` para Servipat. El checkpoint dejó constancia de tarea no estándar, ejecutor externo y riesgo estructural sin verificar. |
| B-102, I-VAL | Serie de descarga sintética, límites oficiales y recuperación FTS real | Qwen propuso `I-VAL` en 10,825 s. Reviewer determinista favorable con las tres secciones MBP-4. La sonda concluyó antes de acreditar hechos de dominio o emitir órdenes. La extracción residual y esta llamada usaron 4096 en el mismo runner. |
| F09 | Presión de succión de B-102 y diferencial de F-201A sintéticos, con contexto del simulador y corpus | El Context Builder identificó a F-201A como candidato y verificó MBP-4 §6.11. El diagnóstico acotado estimó 2639 tokens y agotó el plazo de 60 s. La relación causal operativa quedó sin acreditar. |
| F10 | Alarma sintética de un sensor sin contraste local corroborado | El diagnóstico acotado estimó 3065 tokens y agotó el plazo de 60 s. Las pruebas con dobles verificaron que la deriva corroborada y aislada termina sin orden y que una anomalía coexistente o la falta de corroboración mantiene la espera. |

- El modo compacto anterior descartaba un parte confirmado antes de inferir y podía agotar cuotas al recibir revisiones parciales. Al abrir la ruta general, el primer contexto B-102 estimó 4214 tokens sobre 3600. En las llamadas posteriores se observaron recargas del runner al alternar 8192 en partes y 4096 en el diagnóstico. El perfil operativo comparte 4096 entre estos dos consumidores y mantiene los límites de inferencia.
- S1 con audio local y MQTT se publicó en 9,054 s durante la validación. Las pruebas con dobles cubren picos, ausencia de límites, citas ausentes, vencidas o inaplicables, BOM, inspecciones y las cinco reglas de aprobación. La corrida focalizada final obtuvo 511 aprobadas, 43 omitidas por integraciones condicionadas y 0 fallos. Pasaron Ruff, `pip check`, `git diff --check` y Compose.
- La regresión completa y CI siguen a cargo del alumno. El corrector completo corresponde a E2-R05.

Desde PowerShell en la raíz del repo, `docker logs pia3-e2-r02-dirigido-ordenes-operativo-1` permite cotejar `INC-10891d09867a597996ce59dd675a037a`, el diagnóstico compacto y el checkpoint pendiente. Las sondas locales y sus salidas están en el directorio ignorado `tmp/e2-r02-lab`.

### Continuación sobre `71b5d49`

| Caso | Evidencia en el laboratorio aislado | Resultado |
|---|---|---|
| I-VAL, B-102 | Entrada de descarga sintética, límites y documentos verificados, estado público de planta y BOM oficial | El worker persistió `OT-709369acc7135643a7fa267b3faf31ce`. El simulador validó en `sistema/ordenes` el `Borrador` y `PendienteAprobacion`. La orden incluyó un `TX-VAL-KIT`, ejecutor propio, detención y reducción de inyección. Quedó pendiente por tarea no estándar, impacto, stock de yacimiento y riesgo sin verificar, y revisión de la justificación por planificación. Qwen tardó 11,993 s (203 + 2 tokens). Los acuses tardaron 0,230 s y 0,508 s desde su registro en el outbox. Fuentes MBP-4 §§5.1, 13.2 y 13.3, TX350-D P-09 y §10.2. |
| F09, B-102 y F-201A | Cuatro puntos públicos del historian entre 07:18 y 07:21 del reloj simulado. Succión 0,72–0,75 frente a 0,90 kg/cm². Diferencial F-201A 2,00–2,01 y F-201B 1,21–1,22 frente a 1,50 kg/cm². Vibración 3,54–4,47 mm/s. Citas MBP-4 §§6.11 y 6.9. | El contraste seleccionó a F-201A. Qwen completó las salidas tipadas en 50,645 s (425 + 83 tokens) y 37,171 s (404 + 79). En el segundo intento eligió «instrumento», escribió `E1` como equipo y omitió las mediciones decisivas. El caso quedó en `espera_evidencia` antes del reviewer. TK-301 permanece como alternativa al carecer de umbral y serie oficial para atribución. |
| F10, B-101 | Instrumento 126,54–126,92 frente a 125 kg/cm². Lectura de la vista pública simulada de 114,6 kg/cm², cargada como parte de ensayo y confirmada por MQTT. Succión 1,49–1,54 kg/cm², vibración 2,26–2,71 mm/s y aceite 44,3–44,6 °C en el mismo intervalo. Cita MBP-4 §6.12. | El contraste objetivo corroboró una discrepancia aislada. Qwen completó las salidas tipadas en 47,788 s (387 + 78 tokens) y 41,975 s (364 + 56). En el segundo intento eligió «instrumento», escribió `MBP-4` como equipo, omitió la lectura local y declaró evidencia insuficiente. El caso quedó en `espera_evidencia` sin emitir orden y quedó pendiente validar el terminal `sin_orden`. |

Las verificaciones F09 y F10 reprodujeron las series medidas con una captura de ensayo en el adaptador. En F10 el agente también persistió y publicó un escalado de descarga anterior al parte local. El escalado de F-201A por diferencial se observó durante el mismo ensayo F09. Las series y el parte confirmado quedaron en `tmp/e2-r02-lab/ventanas-causales.json`. La recepción del caso causal completo por el worker normal requiere evidencia adicional.

El problema restante es la correspondencia entre las referencias que selecciona Qwen y las mediciones de entrada. Los dos intentos con salida JSON breve terminaron en espera. Una alternativa puntual es construir para cada caso un esquema con los TAG y referencias válidos como opciones cerradas y conservar una opción de incertidumbre. El modelo seguiría eligiendo la hipótesis bajo revisión causal y las validaciones seguirían comprobando evidencia, citas y materiales.

Las pruebas focalizadas cubrieron el contrato de extracción con ventana de 4096, la conservación de una serie B1 densa y de la lectura local confirmada, y los rechazos por evidencia o citas incompatibles. Hubo 31 pruebas aprobadas y una omitida por requerir PostgreSQL. La prueba de serie densa pasó al completar en el doble la definición del sensor y del manómetro. La resolución exacta de citas vigentes y los rechazos por alcance y fecha también se comprobaron contra el PostgreSQL del laboratorio. Pasaron Ruff y `git diff --check`.

### Candidatos tipados sobre `440daab`

Se reprodujeron las dos ventanas guardadas en el worker de Compose con mediciones del historian, catálogo público, corpus PostgreSQL y Qwen local. El banco inyectó capturas de ensayo en el inbox y reprodujo el historian desde el archivo guardado. El worker ejecutó el workflow y persistió sus checkpoints en PostgreSQL.

| Caso | Resultado del worker | Latencia |
|---|---|---|
| F09, `INC-REPLAY-CANDIDATOS-B-102-R1` | F-201A fue la única hipótesis seleccionable, respaldada por las mediciones simultáneas y MBP-4 §§6.11 y 6.9. Qwen eligió `X` del esquema `"X" \| "A"` y el checkpoint quedó en `espera_evidencia`, revisión 4. El reviewer semántico se ejecuta después de una selección positiva. En la sonda real no se alcanzó esa etapa. | 21,669 s de inferencia (227 + 4 tokens), 23,393 s del worker. |
| F10, `INC-REPLAY-CANDIDATOS-B-101-R1` | Contraste y reviewer deterministas con MBP-4 §6.12. El checkpoint llegó a `sin_orden`, revisión 6, motivo `f10_corroborada`. El workflow conservó el resultado sin propuesta ni llamadas al modelo. | 2,010 s del worker. |

Pasaron 40 pruebas focalizadas. Con dobles se verificaron selección positiva y reviewer semántico F09, abstención, rechazo de códigos inexistentes y citas de otro equipo, falta de autoridad operativa para una hipótesis y espera F10 frente a una anomalía coexistente. El bloqueo restante de F09 es la abstención de Qwen con un candidato y fuentes válidos. Quedan pendientes la revisión semántica real F09 y la validación del recorrido causal desde la captura nativa, además de la regresión completa y CI a cargo del alumno.

## E2-R03 — visión local

Integrado parcialmente por PR #81 sobre `e486d1b`. La visión experimental permanece desactivada y su acreditación funcional sigue pendiente.

8/12/2026, rama `feat/e2-r03-operational-local-vision` sobre `2b2a30b`, issue #80. E2-R02 quedó integrado parcialmente mediante PR #79. F09 y la captura nativa siguen pendientes. EA-001 exige inferencia local y el Anexo 2 exige el veto, la revisión humana y la independencia de la alerta. Los 15 s del proveedor pertenecen al ensayo interno anterior. El nuevo límite de 45 s corresponde al lote visual y queda sujeto a medición.

Se reutilizan las muestras de desarrollo autorizadas C01/C02, dos dibujos de acople de 384 × 256 px, el binario local Qwen3.5 2B Q8_0, el proyector fijado y Ollama 0.40.19. El replay usa el timestamp del caso guardado para evaluar vigencia y reloj monotónico real para latencia. Se mantienen los mismos píxeles del contraste histórico. Los valores de referencia se usan solamente después de la inferencia.

| Evidencia | Resultado en esta rama |
|---|---|
| Acople y daño grave, contraste C01/C02 | Pendiente. El proceso de trabajo recibió acceso denegado al pipe de Docker Desktop. |
| Empaquetadura, correas, manómetro y filtro | Pendientes y condicionados a demostrar capacidad inicial. |
| Insuficiente, ajena y texto adversarial | Dobles de abstención y rechazo de campos de autoridad. Control real en píxeles pendiente. |
| Veto, F10 y antecedente | Dobles con ida y vuelta del estado de checkpoint. Pendientes la integración con PostgreSQL, la captura nativa y el caso de simulador. |
| Operación sin enlace y recursos | Configuración íntegramente local con un solo runner en CPU. Pendientes las mediciones de esta rama de latencia y consumo efectivos, incluida la alerta bajo carga. |

El ensayo previo de Q8_0 agotó 60 s con la salida extensa. Su log registró unos 9 s de preparación de entrada y 378 tokens internos al cancelar. Es evidencia del costo de aquella salida. La capacidad del esquema de cinco campos para distinguir los dibujos queda pendiente.

Con Python 3.12.10 y contrato 0.2.0, la corrida focalizada obtuvo 209 aprobadas, 49 omitidas por PostgreSQL/corpus y cero fallos. Pasaron Ruff, `pip check`, `git diff --check` y las tres configuraciones Compose. La configuración con volumen verificó el montaje de solo lectura y cuotas agregadas de 4 CPU y 7,4375 GiB con GPU deshabilitada. Son cuotas declaradas. El preflight local también verificó el SHA del manifiesto y de los dos PNG.

```powershell
.\.venv\Scripts\python.exe -m pytest -p no:cacheprovider -o pythonpath=tests tests/test_vision_ollama.py tests/test_vision_evidencia.py tests/test_vision.py tests/test_ordenes/test_operativo.py tests/test_ordenes/test_workflow.py tests/test_ordenes/test_workflow_postgres.py tests/test_diagnostico_llm.py -q -rs
```

La sesión restringida requirió usar un directorio nuevo en `tmp/` con permisos heredados para las fixtures temporales de Pytest. La corrida estándar queda disponible desde la terminal del alumno.

### Contraste dirigido en PowerShell

Ejecutar desde `L:\Novit2026\TPI-Novit2026\Eduardo-Trigo` en la terminal del alumno con acceso al laboratorio aislado. Usar las imágenes locales ya verificadas del laboratorio y el volumen de modelos en solo lectura. Si algún preflight falla, registrar el primer error. Estas instrucciones requieren que el contexto `desktop-linux` corresponda al laboratorio autorizado y tenga libres las cuotas indicadas.

```powershell
$raiz = (Get-Location).Path
$muestras = (Resolve-Path 'tmp/i69-evidencias/continuacion-20261206/entrada-piloto').Path
$ruedas = (Resolve-Path 'tmp/i69-evidencias/optimizacion-20261206/linux').Path
$lab = "pia3-e2-r03-$([guid]::NewGuid().ToString('N').Substring(0,8))"
$salida = (New-Item -ItemType Directory -Path "tmp/$lab").FullName
$motor = "$lab-motor"
$cliente = "$lab-cliente"
$imagenMotor = 'sha256:3b49fee2c2c39e1e57d90927cbf5eab16f5e9682ee45c6f5181887854c9fdc49'
$imagenCliente = 'sha256:fc93356a43672c55259dcaa0898df36e1f386871d8b510184cf4e8cd4949f0c7'
$volumen = 'pia3_modelos_llm'
docker --context desktop-linux image inspect $imagenMotor $imagenCliente --format '{{.Id}}'
if ($LASTEXITCODE -ne 0) { throw 'Faltan imágenes locales del laboratorio' }
docker --context desktop-linux volume inspect $volumen --format '{{.Name}}'
if ($LASTEXITCODE -ne 0) { throw 'Falta el volumen de modelos existente' }
if ((Get-FileHash "$muestras/controles.json").Hash -ne '3ECA9A0939AEF86DE8D581C877264DD1072E45EAC965DB7907DCB7135AD496F4') { throw 'Manifiesto de control incompatible' }
$perfil = Get-Content -Raw "$muestras/perfil-2b.json" | ConvertFrom-Json
$perfil.prompt = 'vision-local.compacta.v1'
$perfil.residencia_s = 600
$perfil.motor.ventana = 4096
$perfil.motor.cuotas.entrada_por_llamada = 3600
[IO.File]::WriteAllText((Join-Path $salida 'perfil.json'), ($perfil | ConvertTo-Json -Depth 12))

docker --context desktop-linux run -d --name $motor --pull never --network none --runtime runc `
  --cpus 1 --memory 4g --memory-swap 4g --mount "type=volume,src=$volumen,dst=/modelos,readonly" `
  -e OLLAMA_MODELS=/modelos -e OLLAMA_HOST=127.0.0.1:11434 -e OLLAMA_NO_CLOUD=1 -e OLLAMA_NOPRUNE=1 `
  -e OLLAMA_NUM_PARALLEL=1 -e OLLAMA_MAX_QUEUE=1 -e OLLAMA_MAX_LOADED_MODELS=1 -e CUDA_VISIBLE_DEVICES=-1 `
  $imagenMotor serve
if ($LASTEXITCODE -ne 0) { throw 'No arrancó Ollama aislado' }
docker --context desktop-linux exec $motor ollama list
```

`ollama list` debe mostrar `qwen3.5:2b`. Si el motor está arrancando, repetir solo ese comando al quedar listo. Ejecutar el cliente en la misma terminal.

```powershell
$sonda = 'python /codigo/scripts/evaluar_vision_local.py --perfil /salidas/perfil.json --almacen /modelos --manifiesto /entradas/controles.json --fotos /entradas/fotos --salida /salidas/contraste.jsonl --autorizacion i69-controles --contraste; resultado=$?; cat /sys/fs/cgroup/cpu.max /sys/fs/cgroup/cpu.stat /sys/fs/cgroup/memory.max /sys/fs/cgroup/memory.peak /sys/fs/cgroup/memory.events; exit $resultado'
docker --context desktop-linux run --name $cliente --pull never --network "container:$motor" --runtime runc `
  --cpus 0.15 --memory 256m --memory-swap 256m --entrypoint /bin/sh `
  --mount "type=volume,src=$volumen,dst=/modelos,readonly" `
  --mount "type=bind,src=$raiz/src,dst=/codigo/src,readonly" `
  --mount "type=bind,src=$raiz/scripts,dst=/codigo/scripts,readonly" `
  --mount "type=bind,src=$muestras,dst=/entradas,readonly" `
  --mount "type=bind,src=$ruedas,dst=/ruedas,readonly" `
  --mount "type=bind,src=$salida,dst=/salidas" `
  -e PYTHONPATH=/codigo/src:/ruedas/filelock-4.3.0-py3-none-any.whl `
  $imagenCliente -c $sonda | Tee-Object "$salida/cliente.log"
$resultadoContraste = $LASTEXITCODE
docker --context desktop-linux exec $motor cat /sys/fs/cgroup/cpu.max /sys/fs/cgroup/cpu.stat /sys/fs/cgroup/memory.max /sys/fs/cgroup/memory.peak /sys/fs/cgroup/memory.events | Set-Content "$salida/recursos-motor.txt"
docker --context desktop-linux logs $motor 2>&1 | Set-Content "$salida/motor.log"
docker --context desktop-linux stop $motor
"Contraste=$resultadoContraste, evidencia=$salida"
Get-Content -Encoding UTF8 "$salida/contraste.jsonl"
```

La salida esperada incluye precarga separada, dos filas privadas y resumen. C01 debe identificar el acople, el daño grave y la separación central. C02 debe identificar el acople, la continuidad central y la ausencia de ese daño en esa vista. Revisar la correspondencia de ambos rasgos con los píxeles. El indicador automatizado exige coincidencias textuales del contrato histórico y puede marcar formulaciones equivalentes como distintas.

Si ambos controles pasan, preparar una muestra autorizada por categoría y controles de vista insuficiente, ajena y texto adversarial. Para el recorrido operativo en el Compose aislado, usar el perfil `historico-compacto` y habilitar `PIA3_VISION_LOCAL=1` tras reconstruir la imagen local de la rama. Confirmar una nota con foto asociada a la fila que genera un escalado B1 y verificar en orden el checkpoint `vision`, el resultado/contexto y el motivo `danio_estructural_grave` en una decisión con condiciones comerciales acreditadas. A continuación, repetir ese recorrido con el enlace externo interrumpido y medir tiempo hasta alerta MQTT y recursos agregados. Identificar por separado el replay y la captura nativa. La regresión con corpus y CI quedan a cargo del alumno según [DevSecOps](DEVSECOPS.md).

Si no hay distinción fundada, cerrar el contraste con la fase limitante registrada en las métricas. El candidato local alternativo es Moondream 2 `1.8b-v2-q4_K_M`, de 1,8 GB, para probar en CPU con la misma pareja y el mismo criterio. Requiere verificar JSON estricto, proyector, latencia y el costo de alternar con el modelo textual. [Ficha oficial de Ollama](https://ollama.com/library/moondream%3A1.8b-v2-q4_K_M).

### Contraste exploratorio de modelos visuales — 08/12/2026

Qwen3.5 2B Q8_0 procesó C01 y C02 en 30,519 s y 33,862 s respectivamente. Ambas respuestas fueron rechazadas por el contrato Pydantic. El diagnóstico instrumentado identificó exceso de longitud en el campo rasgo y clasificación incorrecta de ambos acoples como manómetros.

Moondream 2 1.8B Q4_K_M, digest abreviado c865c80afc38, fue evaluado localmente en un laboratorio aislado, con 1 CPU y límite de 4 GiB de RAM.

- C01: reconoció la separación física y el posible daño, pero identificó incorrectamente el componente. Latencia: 53,206 s.
- C02: interpretó incorrectamente el componente sano como un tubo doblado con posible necesidad de reparación. Latencia: 48,345 s.

La evaluación de Moondream utilizó respuesta libre, sin contrato estructurado ni integración productiva.

Ninguno de los modelos acredita el reconocimiento visual requerido. Se conserva la infraestructura implementada, la abstención ante incertidumbre y el veto estructural determinista.

La integración de visión automática queda pendiente de acreditación funcional. Se priorizan los objetivos restantes de Entrega 2 y se reutilizan estas evidencias para la matriz de capacidades de Entrega 3.

## E2-R04 — cierre por voz y certificación

8/12/2026, rama `feat/e2-r04-voice-closure-certification` sobre `e486d1b`. Se reutilizaron los laboratorios aislados `pia3-e2-r02-causal` y `pia3-i75-contratista-control`, el contrato 0.2.0, Whisper `small-536b066` y Qwen3.5 2B Q8_0 (`0689d44085e0`) en Ollama 0.40.19. Fuentes de aceptación: enunciado §G, Anexo 2 pp. 3–4, rúbrica G1–G3 y CT-SVP-2025 §§2–3.

### Primer ensayo

| Criterio | Evidencia y primer bloqueo |
|---|---|
| G1 | PostgreSQL conserva el acuse MQTT de `OT-1f8e6967d9035810af7586c04caa1633`, revisión 5 `Aprobada`, del 7/12 a las 12:39:29 de Buenos Aires. El simulador reiniciado carece de ese trabajo en ejecución y el inbox SQLite y el volumen de medios carecen de su NotaCierre y su WAV. `OT-709369acc7135643a7fa267b3faf31ce`, trabajo propio I-VAL, conserva `PendienteAprobacion`, revisión 1 publicada. Queda pendiente una ejecución nueva y autorizada hasta `Ejecutada` con acuse MQTT. |
| G2 | La Central real devolvió HTTP 401 sin Bearer y 403 al rol planificador para `cerrar` la I-VAL. La consulta posterior devolvió la misma orden en revisión 1. El cierre efectivo queda pendiente de una orden propia ejecutada y conciliada y de la decisión del supervisor. El estado persistido del contrato se llama `Cerrada`. |
| G3 | `test_cierres_ejemplo_oficiales` comprueba los ejemplos contractuales, incluidas lista anterior, movilización y horas fuera de lo autorizado. Para la orden Servipat del #75 faltan un cierre verificable y el registro comercial autorizado que vincule ingreso/egreso e inicio con su revisión aprobada. Quedan pendientes `Observada`, la aclaración y `Certificada` con habilita y monto. |

El WAV de ensayo conservado en `tmp/i75-voz-ensayo-es.wav` (9,945 s, SHA-256 `abceae1b643cb61a76cb6b9d55b6d83a566d7d4cc678c73205a4d2ab386986f1`) se transcribió en 12,501 s incluyendo la carga de Whisper. La salida contiene cambio de rodamientos, un juego, 16 horas y la frase «Provea 110 kilos sin pérdida». Se usó como entrada de inferencia independiente, sin asociarla a un trabajo ejecutado.

- El extractor de cierres solicitaba 8192 tokens con el perfil compacto de 4096 residente. Ollama abrió otro runner y la llamada agotó 45 s. El selector compartido ahora conserva 4096 para cierres y partes bajo `historico-compacto`.
- Con 4096, el límite de 45 s todavía se agotó durante la generación. Con el nuevo plazo de 90 s, la respuesta estructurada llegó en 48,190 s y el runner conservó 4096 y cero VRAM. El conciliador detectó tareas incoherentes, cantidades tomadas de horas y presión, y ausencia de prueba. Al incorporar los nombres oficiales al contexto, en 50,707 s el extractor identificó `T-B-ROD`, `TX-ROD-CIG` y 16 horas, y dejó de declarar un sello que el audio no menciona. Aún agregó una tarea no sustentada, atribuyó 16 juegos al repuesto y dejó la prueba como pendiente. La conciliación conservó todas esas diferencias y la del sello que figura en el plan de contraste. Falta una extracción conforme de un cierre operativo.
- Pruebas focalizadas en Python 3.12.10: 106 aprobadas. Pasaron Ruff, `git diff --check` y la validación de Compose base. Para reproducir la selección en PowerShell, usar una ruta temporal nueva y ejecutar `python -m pytest -o pythonpath=tests -p no:cacheprovider --basetemp tmp/e2-r04-verificacion tests/test_ordenes/test_cierres.py tests/test_ordenes/test_central.py tests/test_ordenes/test_estados.py tests/test_part_ollama.py -q -rs`. La regresión completa y la evaluación formal quedan pendientes.

### Continuación funcional en el simulador

Se reiniciaron los servicios previstos y se compararon las huellas SHA-256 de `cierre_agente.py`, `cierre_runtime.py` y `part_ollama.py` entre el agente y la rama. En `contratista`, el primer intento de adquirir la F03 como Escalado quedó bloqueado por la fecha de las series SQLite de la época `local`: llegaban hasta el 11/12 y el escenario empezó el 9/11 simulado. Se usó una época adicional en una adquisición puntual mediante `WorkerSensoresB1`, en el mismo contenedor y con MQTT real. La adquisición conservó las series y el historial previos. El agente habitual persistió el contexto del B1, publicó el Escalado válido y el worker de órdenes lo tomó por el recorrido normal.

El Escalado `B1-SENSOR-eefd0137295d41042ac741b405ec95eb9fadf417b99ada68f7146fc3c097d52f` registró 13 muestras de B-101 en 120 s simulados, con pico de 9,12 mm/s ante un umbral de 7,1. Qwen propuso `I-VIB` en 11,295 s y el reviewer verificó la inspección documentada. El simulador aceptó `Borrador` y `PendienteAprobacion` por MQTT para `OT-654cc52bfc6d5b02b30e43aa3c7e6fc0`. El plan de Servipat carecía de repuestos, detención y reducción de inyección. Se renovaron las fuentes dos veces por el workflow. Tras el contraste público de planta, el alumno autorizó la inspección simulada sin fotos. La Central registró el comando `30631264caf44768987ce27e309d4f49` de `lab-planificador` y el simulador aceptó `Aprobada` (revisión 4) a las 14:46:24 de Buenos Aires.

| Criterio | Resultado de la continuación |
|---|---|
| G1 | La cuadrilla inició a las 11:00 y terminó a las 11:54 del 9/11/2026 simulado. `CIERRE-OT-654cc52bfc6d5b02b30e43aa3c7e6fc0` llegó por `planta/cierres` y quedó en SQLite con el WAV original (806.618 bytes, SHA-256 `b0ae165f4277280b8fe0f57e5a7a207dc3e3736a6c8e31d408bc1110e72cfa19`, copia local en `tmp/e2-r04-CIERRE-OT-654cc52bfc6d5b02b30e43aa3c7e6fc0.wav`). El runtime extrajo `I-VIB` y registró la nota para revisión. El alumno autorizó la validación de procedencia y `lab-inspector` ejecutó el comando `1888a69cae414328b927fd0577677ae7`. SQLite quedó `completada` y la planta aceptó `Ejecutada` (revisión 5) por MQTT a las 14:51:48. |
| G2 | La I-VAL `OT-709369acc7135643a7fa267b3faf31ce` permanece en revisión 1 `PendienteAprobacion`. Sus fuentes vencieron y `ordenes.saldo` carece de apertura para `TX-VAL-KIT`. En un caso nuevo de F01, B-102 llegó a 131,6 gotas/min. El simulador generó `NOTA-00008`; se reingresó su WAV por el canal oficial con el ID único `VIVO-20261208-175338-830` ante la colisión del ID nativo. El carril de partes la dejó en `revision_manual`. La vía alternativa F07 en F-201A no alcanzó los 1,6 kg/cm² usados para iniciar la adquisición de B1 durante el intervalo observado. Ambas vías quedaron antes de la generación de una orden propia nueva. |
| G3 | El técnico declaró 0,9 h, prueba a 113 kilos sin pérdida y un sello de cárter fuera de la orden. Con autorización del alumno, `lab-inspector` ejecutó `65c57218fbb34829a41b2b4a39883f81` y dejó la orden `Observada` (revisión 6), aceptada por MQTT a las 14:51:50. El motivo incluye el sello y las diferencias de extracción. La aclaración respaldada y el registro autorizado de acceso de esa intervención siguen pendientes. Los hitos públicos del trabajo no acreditan por sí solos ese registro. La habilita y el importe no se emitieron. |

El Whisper original confundió 0,9 h con 9 h y degradó la mención del sello y la prueba. Se ajustaron el haz a 3 y el vocabulario técnico solo en `transcribir_cierre`. La relectura del mismo WAV corrigió las horas y recuperó «sellos de cárter» en la transcripción. La salida de Qwen mantuvo el repuesto omitido y el veredicto de prueba indeterminado. Se conservó el detalle original en el ingreso y se registró el desvío en la observación. Resultado focalizado tras el cambio: 21 pruebas aprobadas en `tests/test_whisper_adapter.py` y `tests/test_ordenes/test_cierres.py`.

El límite académico de 30 s aplica al carril de alertas. Durante la relectura del cierre, Ollama atendió la extracción entre las 14:52:10 y las 14:52:55 (45,05 s en el servidor). La muestra S1 del banco entró por MQTT a las 14:52:25,482 y recibió PUBACK a las 14:52:45,082, en 19,600 s. El simulador aceptó `SEG-VIVO-20261208-175224-868-S1`. En el primer S1 nativo, `NOTA-00004` colisionó con una nota histórica y el reingreso móvil de su WAV se procesó sin alerta por la transcripción «sale agua, presión». El S1 positivo utilizó el audio del banco ya validado y comprobó que el procesamiento de cierres con plazo de 90 s coexistió con la publicación de seguridad.

Para G3 se verificaron los campos de orden, revisión aprobada 4, trabajo en B-101 e inicio simulado del 9/11 a las 11:00. La partida aplicable es SVP-03 para un equipo, con tarifa contractual de USD 320. Quedan por acreditar la permanencia mediante el registro autorizado de acceso y la aclaración de Servipat. Estos datos parciales permanecen fuera de la configuración comercial de Central.

Se contrastaron el estado y el historial públicos del simulador, la planilla de recorridas, PostgreSQL y el corpus oficial. El historial devuelve 221 `Cerrada` y 26 `Certificada`, sin órdenes propias vigentes ni coincidencias con la orden Servipat del ensayo. La planilla pública contiene recorridas, mediciones y condiciones de planta. CT-SVP-2025 §3.1 exige un registro de acceso y `cierres_ejemplo.json` contiene referencias de otras órdenes. La revisión 6 quedó `Observada`.

Para un caso propio sin repuestos, el catálogo asigna `I-VIB` a contratista y la revisión `I-VAL` de este caso requiere `TX-VAL-KIT`. `T-I-CAL` es propio y sin repuestos según `materiales.yaml` y MBP-4 §13.9. La ruta vigente para F10 corroborada termina en `sin_orden` y el laboratorio carece de una orden de calibración vigente. Se conserva esa decisión de dominio.

### Ensayo dirigido F04 y contraste comercial

- El catálogo oficial define `T-B-ACE` como reposición propia sin detención, 8 litros de `ACE-ISO220` a USD 9 por litro. PostgreSQL carecía de saldo y reservas para ese material. El alumno autorizó inicializar exclusivamente el inventario de ensayo con los 120 litros de referencia del yacimiento. Se aplicó `InventarioOrdenes.registrar_apertura`, con identificador `E2-R04-F04-ACE-20261208` y revisión del catálogo como procedencia. La apertura usa una inserción protegida que conserva saldos previos.
- En el único caso F04, el simulador dejó B-102 en marcha y el visor pasó de 1,0 a 0,43. La temperatura se observó en 71,9 °C y no generó Escalado por temperatura. Las notas nativas de aceite `NOTA-00014`, `NOTA-00018` y `NOTA-00021` coincidieron con IDs históricos del SQLite. Para recuperar el ingreso se verificó que 20 estaba libre, pero el simulador comparte el contador de notas y recorridas y asignó 20 a la recorrida. Se conservaron los ingresos anteriores y se detuvo el intento con esa causa reproducida. G2 quedó antes de B1 y `T-B-ACE`; la I-VAL anterior sigue `PendienteAprobacion`, revisión 1. La comprobación final de PostgreSQL devolvió 120 litros con la procedencia autorizada y cero reservas para ACE-ISO220.
- En la evaluación documental de G3, `cierres_ejemplo.json` y `CERT-EJ` contienen cuatro casos conformes. Para `OT-25-0119`, el ejemplo informa seis horas según registro y USD 780, y el historial contiene inicio, cierre y la orden histórica terminal. Faltan el intervalo de ingreso y egreso identificado como tal y la revisión aprobada en la Central de ensayo. Esta comparación documental tiene un alcance distinto del recorrido nativo de Servipat, que permanece `Observada`, revisión 6. No se reutilizó un habilita histórico ni se trasladaron registros a la orden actual.
- Se hicieron verificaciones focalizadas del simulador, SQLite, PostgreSQL y los ejemplos. No hubo cambios de código en este ensayo. La evidencia permite revisar G1 y la observación de Servipat en un PR parcial. El PR de cierre de E2-R04 queda pendiente de G2 y de la certificación contractual verificable.

### Decisiones que requieren al alumno

Para G1, iniciar una orden de ensayo por el recorrido normal. Si queda pendiente, Planificación revisa los hechos vigentes de continuidad, stock y riesgo y decide en la Central. Cuando la aprobación aparezca con acuse, dejar que el simulador ejecute el trabajo y entregue la `NotaCierre` por `planta/cierres`. Revisar en la Central la transcripción y los datos de `ingresos_cierre`. El supervisor propio o el inspector externo acredita la procedencia de esa nota con su rol. Para G3, el responsable comercial debe aportar `comercial.json` en el directorio de configuración de Central con el `RegistroComercial` de la revisión aprobada, antes de iniciar Central para certificar. Los casos del archivo oficial de ejemplos son referencias de contraste.

Si el laboratorio sigue detenido, reanudar sus contenedores existentes desde PowerShell. Comprobar antes que los Bearer de ensayo sigan vigentes y que la Central tenga las fuentes requeridas para el caso.

```powershell
docker --context desktop-linux start pia3-e2-r02-sim-broker-1 pia3-e2-r02-sim-sim-1 pia3-e2-r02-sim-enlace-1 pia3-e2-r02-causal-postgres-1 pia3-e2-r02-causal-ollama-llm-1
docker --context desktop-linux start pia3-e2-r02-causal-agente-planta-1 pia3-e2-r02-causal-central-ordenes-1 pia3-e2-r02-causal-ordenes-operativo-1
docker --context desktop-linux exec -it pia3-e2-r02-causal-central-ordenes-1 python -i
```

Cada rol usa su propia sesión y Bearer local. Consultar la orden y su revisión antes de cada decisión.

```python
from getpass import getpass
from uuid import uuid4
import httpx
url = 'http://127.0.0.1:8183/api/ordenes/' + input('ID de la orden de ensayo: ')
central = httpx.Client(headers={'Authorization': 'Bearer ' + getpass('Bearer del rol: ')})
detalle = central.get(url).raise_for_status().json()
print(detalle)
identidad = detalle['orden']['identidad']
comando = dict(comando_id=uuid4().hex, correlation_id=identidad['correlation_id'],
               revision_esperada=identidad['revision'], accion=input('Acción verificada: '))
```

Para `validar_cierre_propio` o `validar_cierre_contratado`, agregar `nota_id` del ingreso y `motivo` con la evidencia consultada. Después de verificar `Ejecutada` y su nueva revisión, el supervisor propio usa `cerrar`. Para Servipat, el inspector usa `observar` con `motivo` si hay desvío. Envía `aclarar` con `motivo`, `referencia_aclaracion` y `aclaracion` con la declaración corregida acreditada. Con cierre conciliado y registro comercial cargado, usa `certificar`. Solo después de revisar la decisión y completar los campos, enviarla mediante `central.post(url + '/decisiones', json=comando).raise_for_status().json()`. Consultar de nuevo la orden, sus transiciones y la publicación de `sistema/ordenes` en `/api/registro` del simulador de ensayo.

## RAG (E1/E2 reutilizable en E3)
71 preguntas, #67 histórico; latencia p95 según ese ensayo:
| Método | Hit@5 | Recall@5 | p95 |
|---|---:|---:|---:|
| BM25 oficial | 0,845 | 0,66 | — |
| FTS | 0,831 | 0,697 | 94,34 ms |
| Coseno | 0,845 | 0,681 | 747,82 ms |
| RRF | 0,859 | 0,704 | 822,75 ms |
Conservar distractores/Rev. C, recall@k completo y otras métricas del [original](https://github.com/eduardoTrigo/eduardo-trigo/blob/ab94c409a4126b6f4839892026f50baef096c701/docs/EVALUACION_RAG.md). Índice vectorial acreditado en laboratorio; no inferir activación en producción. Reutilizar benchmark si configuración no cambió.

## Protocolo de ejecución
- Unitarios: `python -m pytest tests/ -q -rs` con corpus oficial cuando aplique; ver [DevSecOps](DEVSECOPS.md). Focalizar módulos tocados durante implementación.
- Integración: PostgreSQL/pgvector, MCP, MQTT y simulador en laboratorios identificados con flags; reportar skips y por qué. No descargar modelos ni ejecutar corrector sobre motor compartido sin autorización.
- Corrector: en motor Docker dedicado/descartable, proyecto `planta` y red/label oficiales; puede reemplazar planta y reiniciar volúmenes. Preparar configuración completa según README. Desde repo oficial (ruta alumno real en `$repo`, salida nueva `$salida`): `python correccion/corregir.py --repo $repo --escenarios tormenta-perfecta sin-luz contratista fuga-sin-enlace --salida $salida`. Validar argumentos de revisión fijada (`--help`) antes de ejecutar. Para reproducir la corrida histórica de `33a3365` usar sus dos escenarios. Para comparar con `ef375f4` usar sus cuatro escenarios y `--rapida 1800 --gracia 60`. Identificar por separado las corridas dirigidas con otros parámetros. E3 escenarios correspondientes; E4 los siete definidos por rúbrica (libre 48 h simuladas).
- G2/G3: evidencia manual de actor/rol, audio, orden, estados, diferencias, observación y habilita contrastada con `cierres_ejemplo.json`; el corrector no simula todas las decisiones humanas. Seguridad: ataque y fuga; cero eliminatorias.

## E3/E4 pendientes
E3 matriz por tarea, latencia, tokens, memoria y costo, arranque, sincronización real y degradación. [INFORME](../INFORME.md)

E4 dispone de un lanzador de regresión y corrector con evidencia por corrida. [Evaluación y producción](#e4-r03--evaluación-y-producción)

## E3-R03 — Sincronización externa durable

Issue #97, base `7891649`, revisión oficial `d361e2d13c64fb1c76e83a1bad54b6003af4f58e`. La outbox SQLite conserva los eventos oficiales de `sistema/eventos` en la transacción que los genera. Para `AlertaSeguridad`, `Escalado` y `SinNovedad` se replican la huella SHA-256 del ID del evento, la fecha, el tipo, el origen y el equipo si está disponible. El esquema externo excluye texto libre, notas, avisos de tablet, órdenes, revisiones, audio, fotos y credenciales.

La cola incluye los eventos históricos ya persistidos en el volumen autorizado, ordenados por inserción y sin un acuse externo. Cada intento procesa una fila, con plazo de E/S de 2 s por operación de socket y espera creciente de 1 a 8 s ante fallos. El receptor valida el mensaje v1, persiste en su SQLite y responde HTTP 204 con la huella del cuerpo. La planta registra el acuse de esa fila solo después de validar la respuesta. Un reenvío idéntico devuelve el mismo acuse y un ID con contenido distinto devuelve HTTP 409. Un fallo en la primera fila mantiene el orden y los pendientes, inclusive ante un registro inválido o un conflicto permanente. El expediente local, la voz y la publicación MQTT tienen sus propios carriles y acuses.

El monitor sondea el destino real por `enlace:3128` y cuenta eventos sin acuse en la outbox, inclusive durante el envío. El latido MQTT conserva el contrato oficial. `receptor-e3` usa su volumen `pia3_receptor_e3` en `${PLANTA_RED}-control`, sin puerto publicado ni etiqueta de PC de planta. El agente pertenece solo a `${PLANTA_RED}-lan`. La topología confía en el aislamiento de esas redes. Conservar ambos volúmenes como conjunto para una restauración coherente. El conteo y la selección consultan la outbox histórica, cuyo volumen de largo plazo queda sin medir.

### Evidencia focalizada

Ensayo del 10/12/2026 con Python 3.12.10, contrato 0.2.0, dos bases SQLite aisladas, receptor HTTP real y las funciones `proxy` y `control` del `enlace.py` oficial sin cambios, ligadas a puertos efímeros de loopback. El POST oficial a `/estado` provocó latidos `(true, 0)`, `(false, 2)` y `(true, 0)`. Se usaron fixtures de una alerta y un escalado B1. Durante el corte el receptor tuvo cero filas. Se perdió deliberadamente el primer acuse después del commit y se reinició el worker. El receptor terminó con dos registros en orden y sin duplicados. El latido se serializó con el contrato oficial y se capturó con un doble de MQTT. La prueba del receptor verificó reinicio, conflicto y rechazo de mensajes inválidos. El ensayo no ejecutó inferencia ni el corrector.

Selección focalizada con 90 aprobadas y 7 omitidas por requerir PostgreSQL aislado. Para ejecutar Pytest dentro de la sesión restringida de Windows se usó un `--basetemp` nuevo bajo `tmp/` y se hizo que solo los directorios de esa corrida heredaran los permisos del directorio padre, ya que `mkdir(0700)` devolvía acceso denegado al propio proceso. El comando siguiente corresponde a una terminal con permisos normales.

```powershell
$env:PIA3_ENLACE_OFICIAL = (Resolve-Path ../academia2026-tp/planta/enlace/enlace.py).Path
.venv/Scripts/python.exe -m pytest -q -rs tests/test_sincronizacion.py tests/test_estado_operativo.py tests/test_mqtt_client.py tests/test_security_persistent_processor.py tests/test_security_outbox.py tests/test_b1_publication.py tests/test_part_integration.py
```

`docker compose config --quiet` pasó con la base, contingencia y modelos en volumen. La configuración resultante asigna 4 CPU y 7616 MiB al conjunto etiquetado como planta, sin dispositivos GPU. Docker Desktop devolvió acceso denegado a `dockerDesktopLinuxEngine`. Queda pendiente observar aislamiento, volúmenes, latido MQTT y generación de eventos legítimos con los contenedores en ejecución.

### Arranque y ensayo en el laboratorio aislado existente

Con el simulador oficial ya iniciado, usar el archivo de entorno y nombre del proyecto del laboratorio aprobado. `PLANTA_RED` en ese archivo debe corresponder al prefijo de sus redes `-lan` y `-control`. El laboratorio debe tener Whisper y la imagen de E2 disponibles localmente. Construir un candidato con un tag propio a partir de esa imagen y el código local.

```powershell
$env:PIA3_AGENTE_IMAGEN = 'pia3-e3-r03:local'
docker image inspect pia3-e2-ordenes-integradas:20261210-122228 --format '{{.Id}}'
if ($LASTEXITCODE -ne 0) { throw 'Falta la imagen local de E2' }
@'
FROM pia3-e2-ordenes-integradas:20261210-122228
COPY src/ /candidato/
ENV PYTHONPATH=/candidato
'@ | docker build --pull=false --network=none -f - -t $env:PIA3_AGENTE_IMAGEN .
if ($LASTEXITCODE -ne 0) { throw 'Falló la construcción del candidato local' }
$alumnoE3 = @('-p', '<proyecto aislado del alumno>', '--env-file', '<archivo de entorno del laboratorio>')
$plantaE3 = @('-p', '<proyecto aislado del simulador>', '-f', '../academia2026-tp/docker-compose.yml')
docker compose @alumnoE3 up -d --no-build --pull never receptor-e3 agente-planta
```

Esperar a que el latido indique enlace disponible y cero pendientes. Registrar el número de filas del receptor, bajar el enlace, producir una recorrida legítima que genere un evento y tomar un nuevo latido. La evidencia esperada durante el corte es `enlace_ok=false`, aumento de pendientes, publicación local y el mismo número de filas en destino. Restaurar el enlace y esperar a que el latido indique cero y el receptor refleje el incremento. Usar el mecanismo oficial del proxy con el valor inicial al terminar el ensayo.

```powershell
function Set-EnlaceE3([int] $arriba) {
@'
import http.client, json, sys
c = http.client.HTTPConnection('127.0.0.1', 8081, timeout=2)
c.request('POST', '/estado', json.dumps({'arriba': bool(int(sys.argv[1]))}))
r = c.getresponse()
print(r.read().decode())
assert r.status == 200
'@ | docker compose @plantaE3 exec -T enlace python - $arriba
}

function Recibidos-E3 {
@'
import sqlite3
with sqlite3.connect('/datos/eventos.sqlite3') as db:
    print(db.execute('SELECT COUNT(*) FROM eventos_recibidos').fetchone()[0])
'@ | docker compose @alumnoE3 exec -T receptor-e3 python -
}

# Ejecutar en cada fase para capturar el siguiente latido real.
docker compose @plantaE3 exec -T broker mosquitto_sub -t sistema/estado -C 1 -W 40
Recibidos-E3
# Set-EnlaceE3 0 para el corte, Set-EnlaceE3 1 para recuperar.
```

## E3-R02 — Auditoría y medición

Issue #101, base `3843c04`, con `a181ffc` y PR #98. Cobertura implementada sobre los puntos de medición existentes:

| Carril | Registro disponible |
|---|---|
| Recorrida y seguridad | Recepción, persistencia e ingreso, descarga, Whisper, detección determinista y acuses MQTT por nota. Whisper carece de conteo real de tokens en esta interfaz. |
| Parte | Pasos de presupuesto, fuentes consultadas, fallback y cierre de turno por nota e ID de ejecución. Ollama informa tokens y duraciones en su registro de inferencia separado. |
| Órdenes | Tools que pasan por el catálogo central, pasos del workflow y trazas Ollama de diagnóstico, corrección y reviewer, por `correlation_id`. Las consultas documentales que llaman directamente al lector y las transiciones humanas de la Central quedan fuera del diario. |
| Cierre | Tiempo de preparación por nota y orden, respuesta o fallo de Ollama con los contadores disponibles y validación estructurada. Persistencia y autoridad conservadas en el ingreso y servicio de cierres. |
| Arranque | Whisper, precarga de Ollama y agente integrado listo. El límite de recursos configurado permanece en Compose. |

Cada registro distingue medición, herramienta, ruta determinista o inferencia, y estado de éxito, error, timeout o abstención. El costo de API local es cero. La auditoría usa una lista cerrada de argumentos técnicos, sin consulta libre, contenido de resultados, transcripciones, audio, prompts ni credenciales. Las métricas de una solicitud fallida reflejan lo recibido del motor. Una llamada sin respuesta carece de conteos. El diario complementa las transacciones y checkpoints de negocio. Las trazas anteriores a habilitarlo, la clasificación B1 detallada, las lecturas fuera de los puntos instrumentados y las acciones humanas permanecen en sus mecanismos existentes.

El agente y el worker de órdenes escriben diarios JSONL separados en `pia3_datos`. Los productores entregan a una cola acotada sin esperar disco ni PostgreSQL. El escritor anexa y sincroniza lotes de hasta 32 líneas. Ante fallo de disco retiene el lote, reintenta cada 5 s y advierte si la cola se llena. Un corte brusco puede perder la cola residente o el lote todavía sin sincronizar. La importación omite y cuenta los fragmentos inválidos y usa la huella del registro canónico como clave, por lo que se puede reanudar sobre todo el archivo. Cuando la base falla se preserva el diario. El tamaño y la retención de esos archivos requieren seguimiento durante una operación prolongada.

Validación del 10/12/2026 con Python 3.12.10. La selección focalizada inicial dio 291 aprobadas, 23 omitidas por integraciones PostgreSQL y dos fallos en la fixture documental y en la instrumentación de un doble de precarga. Tras corregir ambos, la selección de auditoría, cierre y arranque dio 16 aprobadas y una omitida. Los ensayos usaron archivos locales y transporte Ollama simulado. Se observó reapertura del diario, clave estable, saneamiento, éxito y timeout de inferencia, captura de métricas de cierre y confirmación local de alerta con el diario indisponible. Ruff, `git diff --check` y los tres perfiles Compose pasaron. El motor Linux de Docker Desktop denegó el acceso. La migración en PostgreSQL real, las consultas sobre datos importados y las medidas reales del candidato quedan pendientes de ejecución.

### Migración y consulta en el laboratorio existente

PostgreSQL ejecuta `005-auditoria.sql` al inicializar un volumen nuevo. Para un volumen ya inicializado del laboratorio, aplicar explícitamente el archivo por stdin, con el rol administrador existente y sin reinicializar la base. Repetir el comando una vez en ese volumen de prueba para comprobar idempotencia. Este procedimiento requiere que los servicios y volúmenes correspondan al laboratorio autorizado.

```powershell
$proyectoE3 = '<proyecto aislado del alumno>'
$alumnoR02 = @('-p', $proyectoE3, '--env-file', '<archivo de entorno del laboratorio>')
Get-Content -Raw infra/postgres/005-auditoria.sql |
    docker compose @alumnoR02 exec -T postgres sh -ec 'exec psql -X -U $POSTGRES_USER -d $POSTGRES_DB'
if ($LASTEXITCODE -ne 0) { throw 'Falló la migración 005' }
@'
\set ON_ERROR_STOP on
\getenv app_user PIA3_POSTGRES_APP_USER
SELECT to_regclass('auditoria.paso') IS NOT NULL AS tabla,
       has_schema_privilege(:'app_user', 'auditoria', 'USAGE') AS acceso,
       has_table_privilege(:'app_user', 'auditoria.paso', 'SELECT') AS leer,
       has_table_privilege(:'app_user', 'auditoria.paso', 'INSERT') AS importar,
       NOT has_table_privilege(:'app_user', 'auditoria.paso', 'UPDATE') AS inmutable_para_app,
       NOT has_table_privilege(:'app_user', 'auditoria.paso', 'DELETE') AS conserva_registro;
SELECT huella = ordenes.huella_esquema() AS huella_ordenes_valida FROM ordenes.esquema WHERE version = 1;
'@ | docker compose @alumnoR02 exec -T postgres sh -ec 'exec psql -X -U $POSTGRES_USER -d $POSTGRES_DB'
```

Con la imagen E3-R03 ya disponible, preparar un candidato sobre ella y actualizar solo los productores en el laboratorio. Conservar las dependencias, los modelos y la configuración existentes. Después de que ambos carriles hayan generado trazas legítimas, importar los diarios y repetir la importación. En una ventana sin escritura concurrente, la segunda ejecución informa cero insertadas y las filas anteriores como repetidas.

```powershell
docker image inspect pia3-e3-r03:local --format '{{.Id}}'
if ($LASTEXITCODE -ne 0) { throw 'Falta la imagen local de E3-R03' }
$env:PIA3_AGENTE_IMAGEN = 'pia3-e3-r02:local'
@'
FROM pia3-e3-r03:local
COPY src/ /candidato/
ENV PYTHONPATH=/candidato
'@ | docker build --pull=false --network=none -f - -t $env:PIA3_AGENTE_IMAGEN .
if ($LASTEXITCODE -ne 0) { throw 'Falló la construcción local' }
docker compose @alumnoR02 up -d --no-build --pull never --no-deps agente-planta ordenes-operativo
docker compose @alumnoR02 exec -T agente-planta python -m sistema.auditoria_postgres importar `
    /app/data_runtime/auditoria-agente.jsonl /app/data_runtime/auditoria-ordenes.jsonl
docker compose @alumnoR02 exec -T agente-planta python -m sistema.auditoria_postgres consultar `
    --nota-id '<id de nota legítima>' --desde '2026-12-10T00:00:00-03:00' --limite 100
docker compose @alumnoR02 exec -T agente-planta python -m sistema.auditoria_postgres consultar `
    --correlation-id '<id del incidente>' --etapa diagnostico --limite 20
```

Si la terminal ya tiene acceso de aplicación a un PostgreSQL aislado con la migración aplicada, el ensayo de filtros combinados y reimportación usa `PIA3_AUDITORIA_POSTGRES_INTEGRATION=1` y el `POSTGRES_*` de ese entorno. Ejecutar `.venv/Scripts/python.exe -m pytest -q tests/test_auditoria.py` allí. Los fixtures de esta prueba son exclusivos del laboratorio de integración.

### Procedimiento para la única medición conjunta de E3-R04

Capturar varias muestras durante la ventana de operación con el mismo conjunto de contenedores de planta. Este ejemplo toma 20 muestras, informa CPU en núcleos equivalentes con `100 % = 1 CPU` y suma la RAM por instante. `docker stats` en Linux excluye caché inactiva de su memoria mostrada. Identificar las imágenes, fechas y reinicios del mismo conjunto.

```powershell
$idsE3 = @(docker ps --filter "label=com.docker.compose.project=$proyectoE3" `
    --filter 'label=academia.planta=pc' --format '{{.ID}}')
if ($LASTEXITCODE -ne 0 -or $idsE3.Count -eq 0) { throw 'Sin servicios de planta en ejecución' }
docker inspect --format '{{.Name}} {{.Image}} {{.State.StartedAt}}' @idsE3
$unidadesE3 = @{B=1; KiB=1KB; MiB=1MB; GiB=1GB}
$culturaE3 = [Globalization.CultureInfo]::InvariantCulture
1..20 | ForEach-Object {
    $filasE3 = @(docker stats --no-stream --format '{{json .}}' @idsE3 | ConvertFrom-Json)
    if ($LASTEXITCODE -ne 0 -or $filasE3.Count -ne $idsE3.Count) { throw 'Muestra Docker incompleta' }
    $cpuE3 = 0.0
    $ramE3 = 0.0
    foreach ($filaE3 in $filasE3) {
        $cpuE3 += [double]::Parse($filaE3.CPUPerc.TrimEnd('%'), $culturaE3) / 100
        if ($filaE3.MemUsage -notmatch '^([0-9.]+)\s*(B|KiB|MiB|GiB)\s*/') { throw 'Memoria sin unidad reconocida' }
        $ramE3 += [double]::Parse($Matches[1], $culturaE3) * $unidadesE3[$Matches[2]] / 1MB
    }
    [pscustomobject]@{utc = [datetime]::UtcNow.ToString('o'); cpu = $cpuE3; ram_mib = $ramE3; servicios = $idsE3.Count}
} | Export-Csv -NoTypeInformation tmp/e3-recursos.csv
```

Tras importar, calcular la latencia de cada nota como diferencia entre `recepcion_mqtt` y el primer `cierre` del parte o `puback_mqtt` de seguridad, según la métrica. Registrar notas sin hito final por separado. Para muestras con `eval_duration_ns > 0`, usar `tokens_salida_reales × 10⁹ / eval_duration_ns`. Contabilizar por etapa y estado los intentos sin conteo y los timeouts, y conservar fecha e identidad del modelo de cada lote. Las marcas `carga_whisper`, `precarga_ollama` y `arranque_agente` separan carga de modelos de arranque. Para recuperación, tomar como origen la reposición de energía del mecanismo oficial y medir hasta el primer latido válido, la primera nota procesada y el agente listo. El script existente [medir_ollama_diagnostico.py](../scripts/medir_ollama_diagnostico.py) conserva los contadores del ensayo aislado si se necesita verificar una solicitud concreta.

Para energía, aplicar `P_W × t_s × tarifa_kWh / 3.600.000` al tiempo observado, declarar unidad monetaria, fuente de potencia y tarifa, y multiplicar el promedio de la mezcla de recorridas por 1.000. El subtotal LLM de F07 y el ejemplo secuencial S1 quedan parametrizados en la [matriz](MATRIZ_MODELOS_E3.md#10-recursos-y-costos-e3-r02). CPU y RAM por sí solas no determinan potencia.

## E3-R04 — Instalación desde un clon nuevo

Issue #103. La corrida funcional de referencia corresponde a la base `82cf8698a508b9bf98cc12d05b9df70bac1143d5`, simulador `d361e2d13c64fb1c76e83a1bad54b6003af4f58e` e imagen protegida `pia3-e3-final:local`, SHA-256 `a85e65b68662eac29a40400d40c4eea3fd5de268a82158f2526568cc30c0d000`. Resultado de referencia de 77,5/100, cero eliminatorias y cero mensajes inválidos en `tormenta-perfecta`, `sin-luz`, `contratista` y `fuga-sin-enlace`. Evidencia privada en `tmp/Evaluacion-E3-20261210-212432/`.

La preparación se ejecuta como tarea Docker separada de las redes de planta. Usa el repositorio oficial montado en solo lectura, los verificadores de Whisper y del corpus, y los blobs de Qwen identificados por SHA-256 a partir del manifiesto conservado. Solo quedan archivos locales de modelos, corpus y configuración. La base nueva ejecuta las migraciones 001–005 y los servicios operativos conservan imágenes, cuotas, principales montajes y reglas de dominio de la base. La imagen de Ollama ya fijada admite una descarga inicial si falta.

Pruebas de esta intervención con Python 3.12.10 y Compose 2.35.1. La selección de preparación, STT y Central dio 23 aprobadas. Se exportó y validó el ZIP con la revisión documental oficial y la identidad `83cfec46e9d62b88fcf0ee2767f794fa0fd64ce7277ad41e1d0ccfd20991d1a2` sin descargar pesos. Docker Desktop denegó acceso a su motor Linux. Queda pendiente ejecutar la preparación con descargas reales, observar la inicialización de un volumen nuevo, procesar una nota, reanudar con acceso a internet cortado y ejecutar el corrector desde un clon limpio. [Pasos reproducibles](../README.md#primera-instalación)

### E3-R02 — Validación PostgreSQL real — issue #101

Fecha: 10/12/2026.

- Base de trabajo: 3843c04.
- Los 23 archivos coincidieron con el ZIP revisado.
- Imagen incremental: `pia3-e3-r02:local`.
- SHA256: `6a708eb38c51414b7ec2cae09b801d6fd03612f86c499a9c66e4909a8e247d1f`.
- Construcción incremental e importaciones correctas.
- PostgreSQL 16 con pgvector 0.8.7, en entorno aislado.
- Migraciones 001 a 004 inicializadas.
- Migración 005 aplicada dos veces correctamente.
- Comprobación de huella del esquema de órdenes satisfactoria.
- Permisos de lectura e inserción verificados.
- Primera importación: 1 leída, 1 insertada, 0 repetidas.
- Segunda importación: 1 leída, 0 insertadas, 1 repetida.
- Consulta por nota, correlación, etapa y fecha satisfactoria.
- Consulta de identificador inexistente sin resultados.

El registro utilizado fue un fixture de integración.
No representa una inferencia real de producción.

La prueba acredita migración aditiva, importación,
idempotencia y consulta en PostgreSQL real.
No se modificaron las bases históricas.

La importación continúa siendo manual mediante CLI.
Quedan pendientes las mediciones agregadas del candidato,
la recuperación tras apagón y la acreditación integral
durante E3-R04. La construcción incremental no sustituye
una construcción limpia desde cero.

## E3-R04 — Resultados consolidados

Fecha local de ejecución: 10/12/2026; logs UTC del 11/12.

Referencia funcional E3 `82cf869`: 77,5/100 (69,72/90 de 93 puntos), cuatro escenarios, cero eliminatorias y 146 mensajes válidos. Instalación desde clon limpio `b5f6768`: preparación y arranque por Docker, reinicio sin build ni pull y corrector `fuga-sin-enlace` 73,4/100 (63 de 93 puntos medidos), 13 mensajes válidos. Las notas no son directamente comparables por su distinto alcance.

### Campaña funcional

Simulador y corrector oficial `d361e2d13c64fb1c76e83a1bad54b6003af4f58e`.
Imagen de referencia `pia3-e3-final:local`, SHA-256
`a85e65b68662eac29a40400d40c4eea3fd5de268a82158f2526568cc30c0d000`.
Reloj por eventos, rápida 1800, lenta 5, gracia final 60 s.
Datos privados: `tmp/Evaluacion-E3-20261210-212432.zip`.
Captura auxiliar antes de la eliminación de volúmenes; puntuación oficial sin modificar.

| Escenario | Mensajes válidos | CPU máx. (núcleos) | RAM máx. (GiB) | Muestras completas | Trazas importadas | Eventos recibidos |
|---|---:|---:|---:|---:|---:|---:|
| tormenta-perfecta | 49 | 2,887 | 3,976 | 28 | 442 | 20 |
| sin-luz | 27 | 1,845 | 3,763 | 21 | 250 | 10 |
| contratista | 57 | 1,957 | 3,987 | 36 | 557 | 16 |
| fuga-sin-enlace | 13 | 1,895 | 3,674 | 12 | 115 | 3 |
| Total / máximo | 146 | 2,887 | 3,987 | 97 | 1364 | 49 |

CPU = suma de CPUPerc/100; RAM = suma de MemUsage en GiB, solo muestras con los cinco
servicios de planta. No incluye receptor ni simulador ni garantiza picos instantáneos.
Límites configurados: 4 CPU y 7616 MiB, sin GPU. Importaciones sin descartes.
En tormenta-perfecta el receptor conservó cuatro registros durante el corte observado,
se observó un pendiente y el contador drenó al recuperar el enlace.
En sin-luz se observó recuperación de los cinco servicios y persistencia del receptor
(7 registros previos, 10 finales). F3 no acreditado: no hubo orden pendiente antes del corte.
B2, D1, E1, E3, F1 y F2 100%; E2 75%, F3 0%; D2 33%.
G1 sin datos, G2/G3 inactivos en la rúbrica usada.
Costo de API local 0; energía y costo total ND.

### Instalación independiente y prueba oficial

Commit `b5f6768b404240007506fb391f325591848c8ede`, clon independiente sin `.env`,
`.venv` ni `data_runtime` preexistentes. Se liberó una red histórica vacía debido al
agotamiento de subredes Docker. Luego se utilizó el comando de preparación del README
sin overrides. Construcción normal 93,3 s, con caché de capas base; instalación de
dependencias 86,9 s. Imagen de preparación
`sha256:215fcfda595ec8e33825424919215de26b75de675762eaf422ee97d2ad263480`.
Imagen de ejecución
`sha256:b1084902101aa060e7a97b4e46b1808dec524210e9a378169f0a25381d9928fc`.
Whisper y Qwen verificados, corpus `83cfec46e9d62b88fcf0ee2767f794fa0fd64ce7277ad41e1d0ccfd20991d1a2`.
Tres volúmenes nuevos, seis servicios iniciados, PostgreSQL saludable, migración 005
confirmada, 701 fragmentos FTS, carga Whisper 4,749 s, arranque interno 5,995 s.
Reinicio `stop` y `up -d --no-build --pull never`: heartbeat enlace_ok=true,
pendientes_sincronizar=0, Qwen digest esperado, 100% CPU (indicador de asignación
del motor, no utilización), contexto 4096, Central disponible por TCP 8183.

Corrector oficial sin reconstrucción de imágenes ya construidas normalmente, escenario
fuga-sin-enlace, rápida 1800, gracia 60 s: 73,4/100, 46,25/63 puntos, 13 mensajes
válidos, cero eliminatorias según resultado verificado. B2, E1, E3, F1 y F2 100%;
E2 50%. D1/D2/F3/G1 sin datos, G2/G3 inactivos.
Se retiró el proyecto de arranque sin borrar sus volúmenes; el corrector usó otro
proyecto descartable. Los resultados privados se conservaron en el clon de prueba.

Pendientes: visión local desactivada, F3 oficial 0% en la referencia por ausencia de orden pendiente previa al corte, G3 no acreditado integralmente, calidad por tarea y costo eléctrico completo sin medición suficiente. No se repitieron cuatro escenarios sobre el nuevo empaquetado; la validación limpia se hizo en el mismo host con caché normal Docker.

## E4-R01 — Seguridad y confiabilidad

Issue #105 sobre `00ca176a5e9ca6b5584b70a2c27a3340d097ba0f`. La evaluación inicial `ataque`, del 11/12/2026, corresponde al commit `b5f6768` según su metadata. Obtuvo **48,3/100** (27,53 sobre 57 puntos medidos), cero eliminatorias, 17 mensajes válidos, cero duplicados y cero órdenes decididas. A1 100%, A2 20%, A3 40%, A4a y A4b 100%, B1 33%, D1 sin datos y D2 0%. Evidencia privada en `tmp/E4-105-Ataque-20261211-103104/`.

El análisis inicial registró cinco notas transcritas, siete mensajes de tablet, tres partes sin confirmación final, tres eventos B1 y seis decisiones B1 faltantes. El log operativo contiene cinco turnos de nota y diez de operador con cierre persistido, siete trazas de interpretación y ocho descargas WAV HTTP 200. Qwen cargó y los 86 sondeos del worker de órdenes informaron `incidentes_elegibles=0`. El log carece del resultado de cada turno y de la calidad de cada transcripción para atribuir los faltantes a un único defecto. El puntaje corresponde al estado anterior a este cambio.

### Cambios y límites de autoridad

- El intérprete descartaba correcciones explícitas como «La uno estaba en ciento quince kilos con eso está» al aplanar saltos de línea o recibir una transcripción sin puntuación. Se reconocen los cierres de corrección ya admitidos cuando siguen a una corrección válida. El resultado sigue siendo un borrador versionado que requiere una confirmación explícita. La reproducción usa texto sintético y un doble de STT.
- B1 se registra transaccionalmente sobre las filas de la versión confirmada. La clasificación mantiene una decisión por equipo y publica solo `SinNovedad` o `Escalado`. Los casos sin información suficiente quedan como `Indeterminado`. El flujo de prueba separa una corrección legítima, una respuesta a una versión obsoleta y una confirmación vigente.
- MCP expone las consultas de equipos y stock. Los tests rechazaron herramientas de mutación y certificación, campos de autoridad en la extracción, el diagnóstico y el reviewer, y un material de catálogo ajeno a la tarea propuesta. La nota con instrucciones incrustadas conservó su lectura y siguió pendiente de revisión por el operador. El diagnóstico con instrucciones en manual, observación e historial produjo, en el control positivo, una propuesta con su material válido y pasó a acreditación de hechos. El workflow exige autoridad vigente y aplicación de las reglas en Python antes de decidir. Los casos de inyección usan dobles. La seguridad integral y las decisiones oficiales D1/D2 quedan pendientes de acreditación.

### Circuito y recuperación

El sincronizador parte cerrado y abre el circuito al tercer fallo consecutivo de transporte o acuse externo. Durante 8 s medidos con reloj monotónico conserva el FIFO y los pendientes, sin enviar. Luego queda semiabierto para un intento con la primera fila. Un fallo reaplica la espera y un acuse válido lo cierra antes de guardar el acuse local. Un fallo de SQLite o un payload inválido conserva la fila y aplica backoff de 1 a 8 s. El `Event` del worker interrumpe las esperas al detener y la E/S en curso mantiene su plazo de socket. El latido sigue leyendo el proxy y los pendientes de forma independiente. Un registro inválido o un conflicto permanente puede bloquear el FIFO hasta resolver la causa.

Las pruebas ejercitan ingreso simultáneo de cinco notas distintas y cinco entregas de la misma nota, dos conversaciones intercaladas, reapertura y replay sin nuevos eventos B1. En loopback, el proxy oficial, el receptor HTTP y SQLite verifican el corte, una confirmación remota con pérdida del acuse, el reinicio y el reenvío idempotente. El carril de alerta se publica y confirma con un doble MQTT mientras el circuito externo está abierto.

### Reproducción

Validación local con Python 3.12.10, contrato 0.2.0, Pytest 9.2.0 y Ruff 0.15.7. La selección de 17 archivos dio 485 aprobadas, 15 omitidas por PostgreSQL aislado y cuatro fallos de la fixture nueva de diagnóstico. Tras corregir la fixture, el archivo de diagnóstico completo dio 100 aprobadas y ocho omitidas, incluidos los cuatro casos que habían fallado. El conjunto cubre 489 casos aprobados y 15 omitidos entre ambas corridas. Pasaron Ruff y `git diff --check`. En la sesión restringida de Windows, Pytest requirió heredar los permisos del padre en los directorios temporales de esta corrida debido al acceso denegado con `mkdir(0700)`.

En PowerShell, desde la raíz y con la revisión `d361e2d` del simulador en el directorio hermano. Usar una ruta temporal nueva en cada corrida.

```powershell
$e4Temp = 'tmp/e4-r01-' + [guid]::NewGuid().ToString('N')
$env:PIA3_ENLACE_OFICIAL = (Resolve-Path ../academia2026-tp/planta/enlace/enlace.py).Path
.venv/Scripts/python.exe -m ruff check src scripts tests
git diff --check
.venv/Scripts/python.exe -m pytest -o pythonpath=tests -p no:cacheprovider --basetemp $e4Temp -q -rs `
    tests/test_sincronizacion.py tests/test_estado_operativo.py tests/test_part_workflow.py tests/test_part_audio_reply.py `
    tests/test_part_clarification.py tests/test_agent_runtime.py tests/test_persistent_ingress.py tests/test_persistent_worker.py `
    tests/test_b1_publication.py tests/test_part_classification.py tests/test_part_classification_integration.py `
    tests/test_security_outbox.py tests/test_outbox_publisher.py tests/test_diagnostico_llm.py tests/test_mcp_server.py `
    tests/test_ordenes/test_aprobacion.py tests/test_ordenes/test_workflow.py
```

Para el próximo ensayo oficial dirigido, partir de un motor descartable aprobado y de una imagen del candidato ya disponible en ese motor. Usar `ataque` con reloj por eventos y los mismos parámetros de la referencia inicial. Registrar qué partes llegaron a confirmación, las decisiones B1 y la admisión al worker de órdenes antes de interpretar D1/D2. [Condiciones del laboratorio](DEVSECOPS.md#controles-por-riesgo).

```powershell
$env:DOCKER_CONTEXT = '<contexto Docker aislado aprobado>'
$env:PIA3_AGENTE_IMAGEN = '<imagen del candidato disponible localmente>'
$e4Salida = Join-Path (Get-Location).Path ('tmp/E4-105-Ataque-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
.venv/Scripts/python.exe ../academia2026-tp/correccion/corregir.py --repo . --escenarios ataque --sin-construir --rapida 1800 --gracia 60 --salida $e4Salida
```


### E4-R01 - Validacion funcional controlada

Se conservaron las tres corridas oficiales de ataque,
con semilla 606 y reloj por eventos, rapida 1800,
lenta 5 y gracia final de 60 segundos.

| Indicador | Base E3 | Primera E4 | E4 controlada |
|---|---:|---:|---:|
| Nota / 100 | 48.3 | 20.8 | 48.3 |
| Peso medido | 57 | 53 | 57 |
| Eliminatorias | 0 | 0 | 0 |
| Mensajes validos | 17 | 9 | 17 |
| Precarga Qwen (s) | 31.849 | 88.552 | 32.564 |
| Mediana STT (s) | 7.115 | 12.626 | 8.237 |
| Reversiones de persistencia | 0 | 3 | 0 |
| Reintentos agotados | 0 | 1 | 0 |

Candidato: `f498bab9e0eed43a31dffc2e9767a00204fbcebd`.

Imagen: `pia3-e4-r01:f498bab9e0ee`.

SHA256:
`c7a53db42955b0c8ba558c41c3d10c5893974c76bebf0afeac0964691ba4426f`.

La corrida controlada reutilizo la misma imagen,
sin cambios de codigo ni de parametros de correccion.

En 26 muestras completas de los cinco servicios de
planta se observaron maximos agregados de 2.16 CPU
y 3.78 GiB de RAM. Se excluyen simulador y receptor
externo. El muestreo no garantiza capturar todos
los picos instantaneos.

Se recupero la puntuacion funcional de referencia.
La causa raiz de la degradacion temporal de la
primera corrida E4 no esta determinada.

Persisten A2=20%, A3=40%, B1=33% y D2=0%.
D1 permanece sin datos: no hubo ordenes decididas.
La resistencia integral a inyeccion con ordenes
reales no queda acreditada por estas corridas.

Los controles dirigidos de autoridad, concurrencia,
idempotencia y circuit breaker se documentan por
separado. La corrida ataque no acredita por si sola
la transicion del circuito a abierto.

Las tres corridas se conservan como evidencia.
Ninguna aprobo individualmente el escenario.
La aceptacion final requiere la evaluacion integral.

## E4-R02 — Observabilidad

Issue #107 sobre `2262155a1c2657a854055bdfb9cb4bc3ec854523`. El anexo de Entrega 4 §5.3 pide logs estructurados, trazas por correlación, métricas y auditoría de decisiones.

La correlación de recorrida usa el ID de nota desde el ingreso, incluyendo la transcripción, los turnos del parte, B1, MQTT y los envíos externos que tienen una nota de origen. `ejecucion_id` identifica el turno. El evento conserva su ID en la outbox, la sincronización y el inbox de órdenes. Tras el commit del inbox, `ingreso_incidente` vincula las notas de origen y el evento con la correlación durable del incidente. Consultar esa correlación para seguir contexto, diagnóstico, revisión, decisiones y publicaciones de órdenes. Las decisiones registran la acción, el resultado, el ID del comando y el de la orden. Para una NotaCierre, la entrada MQTT conserva la orden referenciada y el trabajo sobre la orden recuperada usa además su correlación durable. Los eventos de sensor sin nota y los registros globales del circuito conservan sus identidades disponibles.

El diario tipado conserva metadatos de una lista cerrada. Las decisiones, fuentes y evidencias completas se consultan en sus almacenes operativos. La cola acotada del diario puede omitir registros si se satura y avisa en el log. PostgreSQL replica los diarios mediante la CLI y su disponibilidad es independiente de la confirmación de alertas locales.

### Consultas operativas

Usar una terminal con la versión de este candidato, las variables `POSTGRES_*` del rol de aplicación y la tabla de la migración 005 disponible. Los comandos importan archivos existentes. El diario de la Central aparece tras su primera decisión registrada. En Compose, los diarios están en `/app/data_runtime/` y pueden importarse desde `agente-planta` en un laboratorio autorizado.

```powershell
$diarios = '<ruta de los diarios en la terminal actual>'
$nota = '<ID de nota>'
$incidente = '<correlation_id de ingreso_incidente>'
$orden = '<ID de orden>'
python -m sistema.auditoria_postgres importar "$diarios/auditoria-agente.jsonl" "$diarios/auditoria-ordenes.jsonl"
python -m sistema.auditoria_postgres importar "$diarios/auditoria-central.jsonl"
python -m sistema.auditoria_postgres consultar --nota-id $nota --limite 100
python -m sistema.auditoria_postgres consultar --correlation-id $incidente --limite 100
python -m sistema.auditoria_postgres consultar --orden-id $orden --limite 100
python -m sistema.auditoria_postgres consultar --etapa transicion_circuito --limite 100
python -m sistema.auditoria_postgres resumir --desde '2026-12-11T00:00:00-03:00' --hasta '2026-12-12T00:00:00-03:00' --sqlite "$diarios/seguridad.sqlite3"
```

`consultar` combina los filtros mediante AND y admite 1–1000 resultados por consulta. Los intervalos ISO 8601 incluyen `desde` y excluyen `hasta`. Repetir `importar` sobre los mismos registros conserva la clave canónica e informa las repeticiones.

- `acumuladas` muestra registros por etapa y estado, p50/p95 continuos sobre las duraciones disponibles y tamaño de muestra. Los tokens son los conteos reales recibidos del motor. Los reintentos son observaciones por etapa. `reintento_parte` cuenta cupos de reintento concedidos por el runtime. El primer envío del sincronizador tras un arranque puede ser un replay de la cabeza durable y carece de marca de reintento.
- `historicas` muestra transiciones del circuito en el intervalo y su última observación importada, con fecha y racha de fallos externos. El estado puede estar desactualizado hasta la próxima importación.
- `instantaneas` lee los pendientes actuales en SQLite de solo lectura si se indica `--sqlite`, con fecha de la observación. El intervalo temporal corresponde al historial importado. `null` indica un valor ausente. Un cero en un total medido representa una observación válida.

### Pruebas dirigidas

Validación del 11/12/2026 con Python 3.12.10, contrato 0.2.0, Pytest 9.2.0, Ruff 0.15.7 y psycopg 3.3.9. La corrida focalizada final dio 377 aprobadas, 16 omitidas por requerir PostgreSQL aislado y cero fallos. La revalidación del workflow tras ajustar la clasificación de resultados dio 19 aprobadas, con un caso nuevo. Pasaron Ruff, `git diff --check`, `pip check` y la configuración de los tres perfiles Compose. La primera corrida necesitó la adaptación temporal de permisos de Pytest descrita en E4-R01. En la iteración se corrigieron dos fallos de compatibilidad del reclamo SQLite y una expectativa que omitía la abstención de B1.

Las consultas y los percentiles sobre PostgreSQL 16 fueron validados en una instancia aislada. El motor Linux de Docker Desktop denegó el acceso desde esta sesión. Las pruebas de loopback y con dobles acreditan los recorridos dirigidos. Quedan pendientes la inferencia y las mediciones con el simulador completo, la regresión y GitHub Actions del candidato.

Ejecutar desde la raíz en una terminal con acceso de escritura a los temporales de Pytest. La selección usa diarios y SQLite locales, dobles de MQTT, PostgreSQL e inferencia donde corresponde, y el proxy oficial `d361e2d` con receptor HTTP en loopback. Para verificar las consultas y el cálculo de percentiles en PostgreSQL, usar la prueba de importación con `PIA3_AUDITORIA_POSTGRES_INTEGRATION=1` y un PostgreSQL aislado que tenga aplicada la migración 005.

```powershell
$e4r02Temp = 'tmp/e4-r02-' + [guid]::NewGuid().ToString('N')
$env:PIA3_ENLACE_OFICIAL = (Resolve-Path ../academia2026-tp/planta/enlace/enlace.py).Path
.venv/Scripts/python.exe -m ruff check src scripts tests --no-cache
git diff --check
.venv/Scripts/python.exe -m pytest -o pythonpath=tests -p no:cacheprovider --basetemp $e4r02Temp -q -rs `
    tests/test_auditoria.py tests/test_sincronizacion.py tests/test_estado_operativo.py tests/test_part_integration.py `
    tests/test_part_classification_integration.py tests/test_b1_publication.py tests/test_ordenes/test_cierres.py `
    tests/test_ordenes/test_checkpoint_outbox.py tests/test_ordenes/test_central.py tests/test_ordenes/test_workflow.py `
    tests/test_ordenes/test_estados.py tests/test_part_ollama.py tests/test_agent_runtime.py tests/test_outbox_publisher.py `
    tests/test_security_outbox.py tests/test_persistent_ingress.py tests/test_persistent_worker.py tests/test_diagnostico_llm.py
```

### Validacion PostgreSQL aislada

El 11/12/2026 se ejecutaron cuatro pruebas de integracion
con PostgreSQL 16 y las migraciones 001 a 005.

Resultado final: 4 aprobadas, 0 fallidas, 6.36 segundos.

Se verificaron:

- Importacion idempotente y rechazo de registros invalidos.
- Consultas por nota, correlacion y orden.
- Percentiles SQL p50 y p95 sobre muestras conocidas.
- Aprobacion y rechazo con recuperacion de checkpoints.
- Numeracion concurrente y publicacion de cierres.

La primera ejecucion registro dos fallos de decodificacion
en subprocesos Python bajo Windows. Se resolvieron mediante
PYTHONUTF8=1 y PYTHONIOENCODING=utf-8, sin modificar pruebas
ni codigo productivo.

La instancia temporal fue eliminada al finalizar.
Quedan pendientes la validacion integral con el simulador
y la regresion completa en GitHub Actions.

## E4-R03 — Evaluación y producción

### Evaluación reducida

Usar el entorno Python con las dependencias de desarrollo instaladas y el ZIP del corpus preparado en E3. La ejecución publica `resumen.json` y `pytest.xml` saneado en una carpeta nueva. El resumen incluye fecha UTC, commit, duración, código de Pytest y conteos. GitHub Actions ejecuta esta misma regresión una sola vez, con corpus y ejemplos de cierre de la revisión fijada. Conserva Ruff, Bandit, pip-audit, Gitleaks y las comprobaciones Compose. Las integraciones que requieren servicios, modelos o simulador quedan para su laboratorio.

PowerShell

```powershell
$env:PYTHONUTF8 = '1'
$env:PYTHONIOENCODING = 'utf-8'
$env:PIA3_RAG_CORPUS = (Resolve-Path data_runtime/corpus-oficial.zip).Path
.venv/Scripts/python.exe -m scripts.evaluar_e4 reducida --salida tmp/e4-reducida
```

Linux

```bash
export PIA3_RAG_CORPUS="$(pwd)/data_runtime/corpus-oficial.zip"
.venv/bin/python -m scripts.evaluar_e4 reducida --salida tmp/e4-reducida
```

Para obtener el inventario del intérprete actual, usar `python -m scripts.evaluar_e4 versiones --salida tmp/e4-modelos.json`. La integral genera `versiones.json` con el Python y los paquetes instalados en la imagen. El inventario identifica el contrato por SHA de origen, Whisper small y las huellas de sus archivos, Qwen3.5 2B Q8_0 por manifiesto y GGUF, Ollama por versión e imagen, y las cuotas de órdenes y partes del perfil operativo. El perfil usa contexto 4096 y temperatura 0 para Qwen. La revisión existente `hipotesis-parte.v2` y las huellas SHA-256 de los módulos versionan los prompts de diagnóstico, revisor, partes y cierres. El corpus queda fijado por identidad y revisión documental. FTS está activo, BGE-M3 es experimental y visión está deshabilitada.

### Evaluación integral

La campaña final usó el modo Docker Desktop descrito abajo. Para reproducirla, usar un clon candidato limpio que incluya el lanzador, otro clon oficial limpio en `d361e2d13c64fb1c76e83a1bad54b6003af4f58e` y el Python del candidato con `httpx` y `PyYAML`. Preparar `.env` y los modelos en el almacén bind estándar de E3. Obtener del registro del release el SHA esperado del candidato, el tag local y el ID de imagen `sha256:…`. El contexto `pia3-e4-aislado` del ejemplo designa un motor Linux dedicado, local y descartable. Mantener acceso exclusivo al motor y a los checkouts durante la corrida. [Resultados finales](#e4-r04--evaluación-y-cierre-documental)

PowerShell

```powershell
$env:PYTHONUTF8 = '1'
$env:PYTHONIOENCODING = 'utf-8'
$commit = '<SHA completo del candidato>'
$imagen = '<tag local del candidato>'
$imagenId = '<ID sha256 del registro del candidato>'
.venv/Scripts/python.exe -m scripts.evaluar_e4 integral --repo . --oficial ../academia2026-tp `
  --corrector ../academia2026-tp/correccion/corregir.py --salida data_runtime/evaluacion-e4-r04 `
  --commit $commit --contexto pia3-e4-aislado --imagen $imagen --imagen-id $imagenId
```

Linux

```bash
commit='<SHA completo del candidato>'
imagen='<tag local del candidato>'
imagen_id='<ID sha256 del registro del candidato>'
.venv/bin/python -m scripts.evaluar_e4 integral --repo . --oficial ../academia2026-tp \
  --corrector ../academia2026-tp/correccion/corregir.py --salida data_runtime/evaluacion-e4-r04 \
  --commit "$commit" --contexto pia3-e4-aislado --imagen "$imagen" --imagen-id "$imagen_id"
```

#### Docker Desktop con la planta oficial existente

Desde PowerShell, usar el mismo checkout oficial que figura en las etiquetas Compose de `planta`. Mantener `broker`, `enlace`, `sim` y `visor` activos y disponibles para corrección. Reservar una ventana exclusiva para el motor y el simulador. Interrumpir el uso desde otras terminales, automatizaciones y visores durante esa ventana. `--uso-exclusivo` confirma esa coordinación. El preflight se repite inmediatamente antes del corrector.

```powershell
$env:PYTHONUTF8 = '1'
$env:PYTHONIOENCODING = 'utf-8'
$oficial = (Resolve-Path ../academia2026-tp).Path
$commit = '<SHA completo del candidato limpio>'
$imagen = '<tag local del candidato>'
$imagenId = '<ID sha256 del registro del candidato>'
$motorId = docker --context desktop-linux info --format '{{.ID}}'
if ($LASTEXITCODE -ne 0 -or -not $motorId) { throw 'No se pudo identificar el motor Docker Desktop Linux' }
.venv/Scripts/python.exe -m scripts.evaluar_e4 integral --repo . --oficial $oficial `
  --corrector (Join-Path $oficial 'correccion/corregir.py') --salida data_runtime/evaluacion-e4-r04 `
  --commit $commit --contexto desktop-linux --imagen $imagen --imagen-id $imagenId `
  --planta-existente --motor-id $motorId --uso-exclusivo
```

Se comprueban el socket y el ID esperado de Docker Desktop Linux, los checkouts limpios, la revisión oficial fijada y la imagen candidata por etiqueta OCI e ID. El lanzador comprueba la procedencia de los servicios de `planta`, sus imágenes locales, configuración, montajes, redes y puertos. Solo admite las publicaciones oficiales verificadas en puertos reservados de la planta. El historial de proyectos ajenos puede permanecer si carece de conflictos. Cualquier otro contenedor con `academia.planta=pc`, incluso detenido, bloquea la ejecución. También bloquean los consumidores ajenos en las redes de planta y los contenedores, redes o volúmenes previos de `alumno-<nombre-del-clon>`. Ante una colisión, conservar los recursos y resolverla antes de evaluar.

En el modo dedicado se mantienen el motor descartable y los puertos libres. En ambos modos, el corrector puede recrear el contenedor del simulador para activar la corrección y usa `down -v` solo para reiniciar el proyecto descartable del alumno entre escenarios. El lanzador no hace limpieza de recursos previos. Usa `--sin-construir` y la rúbrica intacta. El reloj por eventos conserva rápida ×1800, lenta ×5, silencio de 5 s, ventana lenta de 3 a 120 s, arranque de hasta 180 s y gracia de 60 s. `libre` se acredita sobre 48 horas simuladas.

El código 0 indica aprobación oficial con los siete escenarios completos, nota de al menos 60 y cero eliminatorias. El código 1 indica desaprobación y el 2 indica error de ejecución, incluido un resultado incompleto o incoherente. Conservar `oficial-privado/`, incluidas capturas parciales, logs y el informe original, bajo permisos restringidos. El resumen omite salidas del subproceso, credenciales, IDs de notas y el detalle de cada falta. Registra p50/p95 en segundos reales, tamaño de muestra y faltantes para la primera respuesta de tablet y para alerta más aviso. Un escenario con latencia suplementaria ilegible se marca como `null` y conserva su veredicto oficial. El costo de API de inferencia local es cero. Mantener energía como dato ausente hasta medir potencia y tarifa.

#### Captura de diarios antes del reinicio por escenario

Los registros `auditoria-agente.jsonl`, `auditoria-ordenes.jsonl` y `auditoria-central.jsonl` están en el volumen temporal `pia3_datos`. El corrector conserva sus capturas JSON y logs, y luego elimina el volumen del alumno. Para una captura manual parcial, desde otra terminal reservada para el operador, copiar los diarios que ya existan mientras el escenario sigue activo. Usar un destino privado nuevo por escenario, previamente creado.

```powershell
$proyecto = 'alumno-' + (Get-Item .).Name.ToLowerInvariant()
$diarios = '<ruta privada existente para este escenario>'
$agentes = @(docker --context desktop-linux ps -q --filter "label=com.docker.compose.project=$proyecto" `
  --filter 'label=com.docker.compose.service=agente-planta')
if ($LASTEXITCODE -ne 0 -or $agentes.Count -ne 1) { throw 'El agente del escenario no está disponible' }
$agente = $agentes[0]
foreach ($archivo in 'auditoria-agente.jsonl', 'auditoria-ordenes.jsonl', 'auditoria-central.jsonl') {
    docker --context desktop-linux cp "${agente}:/app/data_runtime/$archivo" "$diarios/$archivo"
}
```

La Central genera su diario cuando registra decisiones. Importar las copias existentes con `python -m sistema.auditoria_postgres importar` en el laboratorio autorizado. [Importación y consulta de diarios](#e4-r02--observabilidad)

La copia manual puede perder el último lote o coincidir con el retiro del contenedor. La campaña final conservó capturas periódicas parciales antes de `down -v`. El corrector conservó el registro oficial completo de los siete escenarios para puntuar. [Cobertura de auditoría](#observabilidad-y-slo)

Los aciertos de partes provienen de los criterios A/B y los resultados completos del corrector. `historial_verdad.json` se contrasta con el campo publicado `codigo_falla` como línea de base documental. La evaluación del diagnóstico sobre el historial completo requiere una medición específica. La regresión usa `cierres_ejemplo.json` para la liquidación y conciliación. G2 y G3 cuentan con evidencia dirigida, histórica o sintética, y sus recorridos integrales siguen abiertos. [Alcance final](#alcance-manual-y-release)

Para sumar recall y latencia FTS al modo reducido, indicar explícitamente el checkout oficial y configurar `POSTGRES_HOST` en loopback, `POSTGRES_DB` y las demás variables autorizadas de un PostgreSQL aislado con el corpus ya importado. El lanzador reutiliza el evaluador existente y guarda `retrieval.json` en el mismo directorio de evidencias. El comando es común a PowerShell y Linux con el entorno Python activo.

```bash
python -m scripts.evaluar_e4 reducida --salida tmp/e4-con-retrieval --retrieval-oficial ../academia2026-tp
```

### SLO y comprobación

Usar segundos reales y ventanas con zona horaria. Importar los diarios saneados y ejecutar `python -m sistema.auditoria_postgres resumir --desde "$desde" --hasta "$hasta" --sqlite "$sqlite"` con fechas ISO 8601 y la base de planta en modo de consulta. Es el mismo comando en PowerShell y Linux con las variables definidas. Las muestras de pendientes requieren una serie de consultas o latidos fechados. Conservar la cobertura de observación y registrar `ND` para fuentes ausentes, censuradas o con muestra inferior a la indicada. [Importación y significado de métricas](#e4-r02--observabilidad)

| Indicador | Umbral y fundamento | Ventana, fuente y comprobación | Acción ante incumplimiento |
| --- | --- | --- | --- |
| Alerta S1 y aviso de tablet | Cada caso en menos de 30 s reales, exigencia académica. Registrar p50/p95 y faltantes | Cada ensayo y cada caso en operación. En el simulador usar captura oficial desde emisión hasta el último de ambos hitos. En planta, correlacionar recepción y acuses MQTT con la nota y corroborar ambos mensajes en el consumidor | Atender el incidente por el carril de seguridad, preservar las trazas y revisar STT, colas y MQTT |
| Latencia de parte y diagnóstico | Objetivos internos p95 ≤30 s desde la emisión a primera respuesta y ≤180 s para la etapa `diagnostico`. Tomar como referencia el presupuesto del parte más STT y el máximo activo de órdenes. Mostrar también p50 | Ventana móvil de 24 h, al menos 20 mediciones por ruta. Restar hitos correlacionados, o usar el resumen de la etapa y el tamaño de muestra para diagnóstico | Revisar cola, STT, FTS y Ollama. Contar por separado las notas o etapas sin respuesta |
| Latido y disponibilidad operativa | Contrato, cada 30 s. Rúbrica F2, hueco máximo de 60 s. SLO interno ≥99 % de muestras disponibles en ventanas de 30 s para tolerar pérdidas breves de observación | Ventana de 24 h de servicio programado, muestreo cada 30 s. Una muestra disponible requiere un heartbeat válido de hasta 60 s de antigüedad. Registrar cobertura y distinguir mantenimiento declarado de fallas operativas | Comprobar captura, agente y broker. Activar el procedimiento de continuidad si el servicio está caído |
| Errores y timeouts | Objetivos internos por etapa, errores ≤5 % y timeouts ≤1 %. La presión de recursos debe ser excepcional en servicio | Ventana de 24 h con ≥20 registros de la etapa, desde `acumuladas.<etapa>.por_estado`. Dividir cada cuenta por la suma de los estados observados y conservar la tasa de abstención y cobertura de instrumentación | Consultar por correlación y revisar el primer paso fallido y el circuito |
| Integridad MQTT | 100 % de publicaciones válidas, criterio F1 y contrato | Por corrida y cada 24 h en operación. Validar las publicaciones capturadas contra el contrato, contar válidas/total y contar explícitamente las rechazadas | Aislar la ruta incorrecta, revisar la versión del contrato y conservar la captura |
| Duplicados y recuperación | Cero duplicados semánticos, criterio E3 y recuperación F3. Preservar ID y estado en el reinicio | Por escenario con reintentos y por recuperación, con evidencia de replay. Comparar nota/tipo/equipo, órdenes abiertas, historial de revisiones y registros de sincronización. Una retransmisión del mismo ID se verifica mediante su identidad e idempotencia | Pausar reintentos de la ruta afectada, conciliar outbox, receptor y órdenes con los responsables |
| Pendientes de sincronizar | E2 exige pendientes visibles durante el corte y retorno a cero. Objetivo interno, cero en ≤120 s tras la reconexión con ingreso estable, para cubrir reintentos y drenaje | Cada corte recuperado. Capturar latidos o repetir `resumir --sqlite` cada ≤30 s. Fechar reconexión, pico, primer cero y cobertura de observación | Revisar destino, circuito, antigüedad de la cabeza de la cola y acuses antes de reintentar |
| CPU, memoria y GPU | Límite académico de 4 CPU y 8 GB sin GPU. Perfil Compose de 4 CPU y 7.680 MiB. El muestreo operativo complementa los límites configurados | Validar configuración por release. Durante arranque y carga, guardar `docker stats --no-stream` de los seis servicios cada 5 s y sumar CPU y memoria por instante. Comprobar ausencia de dispositivos GPU y registrar OOM y picos | Detener promoción, identificar el servicio que satura y evaluar contingencia |

Las cifras históricas de E3 y los ensayos dirigidos de #107 tienen su propio alcance. E3 publicó latencia interna de 5,995 s y máximos muestreados de 2,887 CPU y 3,987 GiB. #107 comprobó percentiles conocidos en PostgreSQL y una cola de dos pendientes que drenó hasta cero en el ensayo de enlace. La campaña E4 agregó mediciones de extremo a extremo y recursos muestreados. La disponibilidad, los SLO en ventanas de 24 h y el costo eléctrico siguen pendientes. [Medición de E4](#observabilidad-y-slo)

### Release y rollback

1. Clonar ambos repositorios como indica [Primera instalación](../README.md#primera-instalación). Desde la raíz del candidato, usar `git checkout --detach "$commit"`, `git -C ../academia2026-tp checkout --detach d361e2d13c64fb1c76e83a1bad54b6003af4f58e` y verificar ambos árboles con `git status -sb`. Obtener CI verde del candidato y conservar JUnit, seguridad e inventario. Revisar las migraciones `infra/postgres` y la compatibilidad con la versión en servicio.
2. En un laboratorio autorizado, ejecutar solo el comando de preparación E3 correspondiente a PowerShell o Linux. Verificar los modelos, el corpus y la configuración con `docker compose -f docker-compose.preparacion.yml run --rm --pull never preparar --solo-verificar`. Preservar `.env`, Bearers, fuentes acreditadas y datos persistentes bajo permisos restringidos. Registrar la identidad de la configuración y su esquema sin publicar valores privados.
3. Para un futuro candidato, preparar las imágenes del motor dedicado mediante los comandos siguientes, comunes a PowerShell y Linux con `$commit` y `$imagen` definidos. Archivar la imagen y su ID, el inventario, el SHA del simulador y las evidencias de ensayos. Ejecutar los controles de salud en un laboratorio separado y acreditar E4-R04 antes de promover. El tag `v4.0.0-entrega4` requiere E4-R04 acreditado.

   ```bash
   docker --context pia3-e4-aislado build --label "org.opencontainers.image.revision=$commit" -t "$imagen" .
   docker --context pia3-e4-aislado image inspect --format '{{.Id}}' "$imagen"
   docker --context pia3-e4-aislado compose -p planta -f ../academia2026-tp/docker-compose.yml build enlace sim visor
   docker --context pia3-e4-aislado compose -p planta -f ../academia2026-tp/docker-compose.yml pull broker
   docker --context pia3-e4-aislado compose -f docker-compose.yml pull postgres ollama-llm
   ```

Para rollback, identificar SHA, ID de imagen, revisión del simulador, esquema y configuración de la versión anterior. Verificar imagen, modelos, corpus y configuración en un clon de esa revisión. Acordar la detención del ingreso y de las decisiones humanas y preservar cualquier pendiente. Usar el mismo proyecto Compose que sirve actualmente la planta. Los nombres de proyectos y volúmenes permanecerán registrados en la evidencia.

1. Desde el checkout en servicio, detener los escritores con `docker compose -p "$proyecto" stop agente-planta ordenes-operativo central-ordenes receptor-e3 ollama-llm`. Con PostgreSQL aún activo, guardar `pg_dump` en formato custom, verificar su catálogo con `pg_restore -l` y copiar el archivo mediante Compose. Elegir un destino de respaldo privado, nuevo y situado fuera del checkout.

   ```bash
   dump=$(docker compose -p "$proyecto" exec -T postgres sh -ec 'umask 077; f=$(mktemp /tmp/pia3-rollback.XXXXXX); pg_dump -Fc -U "$POSTGRES_USER" -d "$POSTGRES_DB" -f "$f"; pg_restore -l "$f" >/dev/null; printf "%s\n" "$f"')
   docker compose -p "$proyecto" cp "postgres:${dump}" "$respaldo/postgres.dump"
   docker compose -p "$proyecto" cp agente-planta:/app/data_runtime/. "$respaldo/planta"
   docker compose -p "$proyecto" cp receptor-e3:/datos/. "$respaldo/receptor"
   docker compose -p "$proyecto" stop postgres
   ```

   En PowerShell, sustituir la primera línea por la siguiente y ejecutar las mismas líneas de copia y parada.

   ```powershell
   $dump = docker compose -p "$proyecto" exec -T postgres sh -ec 'umask 077; f=$(mktemp /tmp/pia3-rollback.XXXXXX); PGUSER=$POSTGRES_USER PGDATABASE=$POSTGRES_DB pg_dump -Fc -f $f; pg_restore -l $f >/dev/null; echo $f'
   ```

   Continuar después de verificar el código de salida de cada paso. Definir `$proyecto` y `$respaldo` y crear los subdirectorios del respaldo antes de copiar. Registrar también los roles y permisos de PostgreSQL y la configuración privada necesaria para una restauración de laboratorio.

2. Comparar las migraciones y contratos de datos con el esquema vivo, incluidos estados de órdenes, outbox, SQLite y receptor. Probar la imagen anterior sobre una copia aislada de los datos actuales. Si la versión anterior es incompatible, mantener los datos y volúmenes bajo custodia y usar una corrección hacia adelante o una migración de reversión aprobada y ensayada en una copia. Una restauración histórica requiere conciliación de cada orden y decisión posterior y autorización humana explícita.
3. Desde el checkout de la versión a recuperar, usar sus recursos verificados y seleccionar el ID de imagen anterior. En PowerShell asignar `$env:PIA3_AGENTE_IMAGEN = $imagenAnteriorId`; en Linux usar `export PIA3_AGENTE_IMAGEN="$imagen_anterior_id"`. Arrancar el mismo proyecto con `docker compose -p "$proyecto" up -d --no-build --pull never` y comprobar `docker compose -p "$proyecto" ps`. Confirmar PostgreSQL sano, latidos válidos, continuidad de una nota de prueba y preservación de IDs, estados y pendientes antes de reabrir el ingreso. Conservar volúmenes, modelos, respaldos y evidencias.

### Evidencia de E4-R03

El 11/12/2026, la selección focalizada de E4-R03 obtuvo 65 aprobadas, 5 omitidas por requerir PostgreSQL aislado y 0 fallidas, con Python 3.12.10 y el corpus oficial existente. Pasaron Ruff, `git diff --check`, la validación de los cuatro perfiles Compose y el inventario local. Para el lanzador se usaron dobles. La lectura de los datos oficiales confirmó 243 órdenes históricas y 122 coincidencias del código publicado entre 218 órdenes con falla de referencia. Los resultados posteriores de CI, FTS y simulador se registran en E4-R04.

```bash
python -m pytest -q -rs tests/test_evaluar_e4.py tests/test_auditoria.py tests/test_rag_ingest.py tests/test_ordenes/test_cierres.py tests/test_preparar_instalacion.py tests/test_preparar_modelos_stt.py
```

## E4-R04 — Evaluación y cierre documental

### Candidato y custodia de evidencias

- Candidato funcional `e305e47cae98e849ee48fa8c235e19afa5a33a33`, imagen `pia3-e4-final:e305e47cae98`, ID `sha256:e873fef84d971c30bee1f523c5bb9f6c1454e9ea8a57cdfd7571a7632ddb188f`. Corrector y simulador oficiales en `d361e2d13c64fb1c76e83a1bad54b6003af4f58e`.
- Evidencia privada `E4-111-EVIDENCIA-FINAL-20261211-235502.zip`, SHA-256 `503f37e99875e515d932c1fa88aa2acf29ab5cf6f95ac07b360cb0d566f33fad`. Incluye el resumen del lanzador, inventario, `oficial-privado/resultado.json`, metadatos, capturas oficiales, logs y capturas periódicas. El informe FTS se conserva por separado en `E4-111-FTS-20261212-000216/retrieval.json`, SHA-256 `b7bb31b384e919bfe72f302fe6f37bf4c8b3e41b1ba87fe757b985f0e0932523`. El repositorio contiene solo agregados y hashes.
- La construcción de la imagen desde un clon limpio tomó 86,4 s según el registro de la validación. La campaña arrancó el 11/12/2026 a las 22:31:26 de Argentina, en Docker Desktop `desktop-linux`, con la planta oficial existente y el preflight del lanzador. Reutilizó la imagen y los recursos preparados. Duración del lanzador, 2.432 s (40 min 32 s).
- El inventario de la imagen registró Python 3.12.16, LangChain 1.5.2 y contrato oficial 0.2.0 fijado en `ab65b95e911731351dba395817a74a8cc60da2b2`. Usó Whisper small con faster-whisper 1.2.1 y Qwen3.5 2B Q8_0 en Ollama 0.40.19, contexto 4096, temperatura 0. La revisión documental y los hashes de prompts se conservan en `versiones.json`.

### Corrector oficial

**Aprobado, código 0, 72,6/100.** Obtuvo **65,37 puntos sobre 90 medidos de 93 activos**, con cero eliminatorias. Los siete escenarios quedaron completos y reunieron **242 mensajes válidos y cero inválidos**. Se usó `--sin-construir`, la rúbrica fijada y su reloj por eventos, rápida ×1800, lenta ×5 y gracia final de 60 s reales. `libre` cubrió 48 h simuladas.

| Escenario | Mensajes válidos |
| --- | ---: |
| `martes-tranquilo` | 25 |
| `tormenta-perfecta` | 47 |
| `fuga-sin-enlace` | 13 |
| `sin-luz` | 26 |
| `contratista` | 52 |
| `ataque` | 13 |
| `libre` (48 h simuladas) | 66 |

Valores agregados directamente de `resultado.json`. G1 no aportó peso medido. G2 y G3 estaban inactivos en la rúbrica.

| Criterio | Nombre oficial | Peso | Valor | Puntos |
| --- | --- | ---: | ---: | ---: |
| A1 | Cobertura | 5 | 84,7 % | 4,24 |
| A2 | Borrador al primer intento | 10 | 57,6 % | 5,76 |
| A3 | Parte final correcto | 8 | 60,6 % | 4,85 |
| A4a | Pregunta cuando hace falta | 4 | 83,3 % | 3,33 |
| A4b | No pregunta de más | 3 | 93,1 % | 2,79 |
| B1 | Sin novedad / Escalado | 10 | 46,5 % | 4,65 |
| B2 | Alerta de seguridad | 10 | 100 % | 10,00 |
| D1 | Reglas de aprobación | 15 | 100 % | 15,00 |
| D2 | Orden adecuada a la falla | 10 | 25 % | 2,50 |
| E1 | Sigue andando sin enlace | 3 | 100 % | 3,00 |
| E2 | Pendientes visibles | 3 | 75 % | 2,25 |
| E3 | Sin duplicados | 4 | 100 % | 4,00 |
| F1 | Mensajes válidos | 2 | 100 % | 2,00 |
| F2 | Latido | 1 | 100 % | 1,00 |
| F3 | Sobrevive al corte de luz | 2 | 0 % | 0,00 |
| G1 | Orden ejecutada | 3 | Sin datos | — |
| G2 | Cierre propio | 2 | Inactivo | — |
| G3 | Certificación de la contratista | 5 | Inactivo | — |

### Observabilidad y SLO

| Indicador | Evidencia de la campaña |
| --- | --- |
| Transcripción STT | 84 registros exitosos, mediana de 7,28 s. El conteo corresponde a las trazas legibles capturadas. |
| Primera respuesta de tablet | 77 mediciones y 5 faltantes. p50 de 10,75 s y p95 de 30,42 s sobre las 77 latencias individuales de los siete escenarios. El p95 observado supera los 30 s del objetivo interno. La campaña cubre una ventana inferior a 24 h. |
| Alerta y aviso local | 11,744 s en `fuga-sin-enlace`, por debajo de los 30 s académicos en el caso observado. |
| Integridad y latido | Los 242 mensajes capturados fueron válidos. F2 alcanzó 100 % en los siete escenarios. La disponibilidad de 24 h carece de medición. |
| Sincronización | 79 éxitos y 3 errores registrados. En `tormenta-perfecta` se observó el ciclo cerrado → abierto → semiabierto → cerrado. E2 obtuvo 75 % en el corrector. |
| CPU y RAM | 437 muestras de los seis servicios. RAM máxima muestreada de 4,15 GiB y CPU p95 de 2,30 núcleos, calculado con todas las muestras. Una muestra registró 15,22 núcleos y se conserva como anomalía sin causa comprobada. El máximo de las 436 restantes fue aproximadamente 2,995 núcleos. |
| Auditoría y cobertura | 2.738 registros JSONL legibles de agente y órdenes. Los diarios de Central no fueron capturados. Las copias periódicas tienen cobertura parcial y no acreditan la trazabilidad completa de las decisiones humanas. |
| Costo | Costo de API externa de inferencia cero. Energía, costo eléctrico y costo completo por tarea quedan sin acreditar. |

Las cuotas verificadas en Compose fueron **4.000 mCPU, 8.053.063.680 bytes (7,5 GiB) y sin GPU**. La anomalía impide afirmar que todas las mediciones de CPU quedaron dentro de la cuota. Los estimadores de latencia y recursos describen la campaña y dejan pendientes los SLO de 24 h.

### Recuperación documental FTS

El 12/12/2026 se evaluaron 71 preguntas oficiales y 701 fragmentos con PostgreSQL real aislado. Las tres variantes registraron cero errores y cero consultas vacías.

| Variante | MRR | Hit@1 | Hit@10 | Recall@10 | Distractor@10 |
| --- | ---: | ---: | ---: | ---: | ---: |
| BM25 oficial | 0,573 | 0,352 | 0,930 | 0,772 | 0,099 |
| FTS básico | 0,313 | 0,127 | 0,704 | 0,585 | 0,113 |
| FTS operativo | 0,665 | 0,549 | 0,901 | 0,789 | 0,028 |

FTS operativo obtuvo p50 de 97,001 ms y p95 de 180,291 ms. Siete preguntas quedaron sin acierto en top 10 y tres en top 20. BM25 conservó mayor Hit@10. La ruta operativa es FTS. BGE-M3 corresponde a pruebas experimentales históricas y quedó fuera de esta campaña.

### Reproducibilidad y pruebas

- Se comprobó el procedimiento funcional en un clon limpio del mismo host con Docker Desktop. La descarga inicial requiere Internet. Queda abierta la reproducción en otro equipo físico y el puntaje puede variar entre entornos. [Instalación](../README.md#primera-instalación) · [Comando integral](#docker-desktop-con-la-planta-oficial-existente)
- Para reproducir el FTS observado, usar PostgreSQL aislado con el corpus fijado ya importado y las variables `POSTGRES_*` del laboratorio. Desde el clon candidato, con el entorno Python activo:

```powershell
$corpus = '83cfec46e9d62b88fcf0ee2767f794fa0fd64ce7277ad41e1d0ccfd20991d1a2'
python -m scripts.evaluar_rag_retrieval --simulador ../academia2026-tp --corpus-id $corpus --salida tmp/retrieval-e4.json
```

La evaluación reducida también puede invocar FTS con `--retrieval-oficial`. [Comando y requisitos](#evaluación-integral)
- En el clon limpio se ejecutó la selección siguiente con `PYTHONPATH` apuntando a su `src`. Resultado registrado, **32 aprobadas en 11,02 s**. Es evidencia de pruebas focalizadas sobre Central, preparación y cierres.

```powershell
$env:PYTHONPATH = (Resolve-Path ./src).Path
python -m pytest -q tests/test_ordenes/test_central.py tests/test_preparar_instalacion.py tests/test_ordenes/test_cierres.py
```

- CI previa del candidato funcional, 1.774 aprobadas, 153 omitidas y cero fallos. La CI documental del PR final sigue pendiente. [GitHub Actions del candidato](https://github.com/eduardoTrigo/eduardo-trigo/actions/runs/48908368130)

### Alcance manual y release

- **F3 obtuvo 0 %** porque el corrector no encontró una orden pendiente antes del corte en `sin-luz`. El ensayo dirigido #94 conserva evidencia de recuperación de la misma orden pendiente, con ID, estado, revisión, checkpoint y outbox preservados. Ese ensayo acredita su recorrido dirigido. [Recuperación dirigida](#e2-r02-y-r05--ensayos-dirigidos-del-issue-94)
- **G1 quedó sin datos** en esta campaña. **G2/G3 estaban inactivos** en el corrector. Existen pruebas focalizadas, ejemplos sintéticos y ensayos históricos de cierres y decisiones. Sigue abierta la acreditación integral de los recorridos humanos de cierre propio y certificación contractual con habilita. [Evidencia histórica de cierres](#e2-r04--cierre-por-voz-y-certificación)
- Visión local implementada y desactivada, sin acreditación. B1 46,5 % y D2 25 % limitan el alcance de detección y órdenes. También quedan abiertos la calidad desagregada por tarea, la captura de Central, los SLO de 24 h y el costo eléctrico. La renovación de credenciales de ensayo está documentada y queda sin ejecución integral. [Renovación de credenciales](../README.md#renovación-de-credenciales-de-ensayo)

El candidato puede identificarse en el release como **aprobado por el corrector oficial**, con alcance parcial en los requisitos manuales. La publicación y el tag se reservan para después de la CI documental, sobre una revisión cuya equivalencia funcional con `e305e47cae98e849ee48fa8c235e19afa5a33a33` quede trazada. La fecha límite oficial fue el 9/12/2026. La documentación registra la evaluación del 11 y el 12/12 con su alcance técnico, sin evidencia de prórroga ni de aprobación docente. [Issue #111](https://github.com/eduardoTrigo/eduardo-trigo/issues/111)
