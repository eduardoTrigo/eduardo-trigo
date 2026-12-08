# Validación del LLM local · Issue #37

Este documento conserva los ensayos históricos y las condiciones académicas al momento de ejecutarlos. La selección vigente se rige por EA-001 y el protocolo local. [Aclaración](ACLARACIONES_ACADEMICAS.md) · [Protocolo](PROTOCOLO_MODELOS_LOCALES.md)

La Fase A integró el adaptador opcional en el worker de partes y comprobó contratos, recuperación y latencias con dobles. La Fase B fue autorizada como experimento de infraestructura y se ejecutó en un laboratorio con red, broker y SQLite propios. CT-1 sigue parcialmente implementado y la autorización académica de Qwen3.5:2b está pendiente. [Issue #37](https://github.com/eduardoTrigo/eduardo-trigo-Novit2026/issues/37) · [Mini spec](SPEC_AGENT_RUNTIME.md)

## Preflight E2-06A sin inferencia

`--modelo-config` acepta `historico` o la ruta de un JSON `modelo-local.v1`. El preflight imprime el perfil normalizado y su huella. Guardar la salida con `--salida` si se necesita congelar el JSON de una corrida. Para crear una variante, tomar el objeto `configuracion` del informe, declarar su identidad y seleccionar el mismo archivo en ambos recorridos. [Contrato y límites](SPEC_DIAGNOSTICO_LLM.md#configuración-compartida-y-fronteras-de-aceptación)

```powershell
python scripts/evaluar_llm_diagnostico.py --verificar-modelo --modelo-config historico --almacen-modelos data_runtime/modelos_llm
python scripts/evaluar_llm_diagnostico.py --verificar-modelo --modelo-config historico --url http://127.0.0.1:11434
```

La primera orden solo lee archivos. El preflight del #63 verificó el manifiesto histórico y sus seis blobs, incluido el proyector. Ese almacén conserva el manifiesto bajo el alias y devuelve `manifiesto_por_digest: false`. Para el ensayo posterior, colocar los mismos bytes verificados del manifiesto en `blobs/sha256-<digest>` dentro del almacén aislado de la corrida y repetir el preflight allí. Mantener además la entrada del alias para el cotejo de `/api/tags`. Montar el almacén verificado como solo lectura en Ollama, con el servicio sin salida de red. El preflight HTTP usa versión, etiquetas y `show` por digest. Puede ejecutarse junto al de archivos y requiere que el servidor ya esté disponible por loopback. La respuesta distingue la resolución HTTP de la comprobación criptográfica de archivos.

Comandos para una corrida autorizada de desarrollo. Usar snapshots y SQLite de ensayo, PostgreSQL `pia3_i55_*` y el mismo `--inspeccion-breve` en ambos comandos si corresponde.

```powershell
python scripts/evaluar_llm_diagnostico.py --contextos <snapshots.json> --grupo desarrollo --modelo-config historico --url http://127.0.0.1:11434 --salida <informe.json>
python -m sistema.security_integrated --laboratorio-ordenes --sqlite <ensayo.sqlite> --planta-fixture scripts/datos/planta_contexto_diagnostico.json --ollama-experimental http://127.0.0.1:11434 --modelo-config historico
```

E2-06A verificó contrato, payload, presupuestos y rutas con dobles. Las cifras históricas de abajo corresponden a sus respectivas corridas. Calidad, latencia y recursos del proveedor seleccionado siguen sujetos al benchmark de E2-06B.

## Benchmark por digest E2-06B

El [Issue #65](https://github.com/eduardoTrigo/eduardo-trigo/issues/65) usó Python 3.12.10, LangChain 1.5.2 y Core 1.8.4 sobre la base `c1b7c4c9acb78d61f991446e9e287de5e33d170d`. La referencia por nombre y digest de imagen no figuraba en Docker. Se comprobó la cadena local del índice `7e8c7ba387b11b09dcce1eff1118b1ab433564ed263434a7730c209f2ee346f4` al manifiesto Linux amd64 `937b59fe25ffdcc9da5bb392243d72f18b2b8e5ddfdd7a29f015ef8e79fb5ba3` y al ID local `3b49fee2c2c39e1e57d90927cbf5eab16f5e9682ee45c6f5181887854c9fdc49`, incluidas las huellas de las capas descomprimidas. La ejecución usó ese ID, disponible en el motor.

Se verificaron los seis blobs con SHA-256 y tamaño y se enlazaron en `tmp/i65-ollama-lab/modelos`. El manifiesto se conservó tanto bajo `qwen3.5:2b` como bajo `blobs/sha256-<digest>`. El primer arranque se detuvo al intentar podar un directorio de solo lectura. Los arranques útiles desactivaron esa poda con `OLLAMA_NOPRUNE=1`. Se comprobó `network none`, solo interfaz `lo`, tabla de rutas vacía, modelos de solo lectura y acceso HTTP por un puente en loopback literal, sin puerto Docker publicado. `/api/version`, `/api/tags` y `/api/show` verificaron la identidad y las capacidades. `/api/chat` respondió por digest y `/api/ps` reportó el mismo manifiesto, contexto efectivo 8192 y 0 bytes de VRAM.

| Perfil y alcance | Carga fría | JSON mínimo caliente | Inspección `acople` | Reviewer sobre positivo y contrafactual | RAM máxima del motor |
| --- | ---: | ---: | --- | --- | ---: |
| Qwen3.5 2B Q8_0 histórico, 1 CPU y 1 hilo | 17,17 s | 7,67 s, 42/24 tokens | 27,03 s, I-VIB, B1 y `MBP-4 §6.8`. Reviewer del recorrido agota 35 s. | `incierto` en 10,36 s con prefijo reutilizado y timeout en 35,02 s | 3,022 GiB |
| Mismo Q8_0, 2 CPU y 2 hilos | 15,67 s | 5,11 s, 42/24 tokens | 16,28 s, misma ruta y cita. Tras una corrección, queda en espera de evidencia. | `incierto` en 21,20 s e `incierto` en 20,42 s. La segunda explicación identifica la contradicción. | 3,217 GiB |
| Mismo Q8_0, 2 CPU y 2 hilos, prompt piloto | 1 arranque | Se reutilizó el banco del proveedor | Solo contraste de reviewer | `favorable` en 23,11 s para el positivo y `favorable` en 22,72 s para el contrafactual. **Descartado por falso favorable.** | 2,947 GiB |
| Qwen3.5 2B Q4_K_M, 2 CPU y 2 hilos | 12,41–13,27 s, n=2 | 4,91 s, 42/24 tokens | 13,06 s, I-VIB por reglas. Reviewer `incierto` y corrección repetida. | `incierto` en 17,95 s e `incierto` en 15,84 s. La segunda explicación interpretó como compatible una afirmación contradicha por B1. | 2,293 GiB en el contraste, 2,375 GiB en diagnóstico |

En el diagnóstico caliente de `acople`, 360 tokens de entrada y 52 de salida consumieron 16,84 y 9,39 s en el motor de un hilo, y 8,63 y 6,94 s con dos hilos. En el primer reviewer de dos hilos, la entrada tomó 13,68 s y la generación 6,29 s. `colmatacion` agotó su cuota de 60 s con Q8_0 y Q4_K_M, con aproximadamente 4.926 tokens estimados y métricas reales ausentes. Se contabiliza como timeout y conserva la reserva. El JSON mínimo prueba la forma de salida y el proveedor, sin crédito semántico. Se reportan casos individuales, sin percentiles ni estimaciones de energía o costo.

El cliente se fijó a un núcleo. Se midieron 87,78 y 93,75 MiB de RAM pico en las primeras corridas. Aparte, el PostgreSQL 16.16 aislado con `004` y huella de esquema válida tuvo un pico de 87,13 MiB. El perfil combinado de ensayo asignó 2 CPU a Ollama, 1 a PostgreSQL y un núcleo al cliente. La suma de picos observables de esos tres componentes quedó por debajo de 8 GiB. Los recursos habituales quedaron fuera de esa medición. Persisten la imagen del agente anterior al HEAD, PyAV 18.1.0 frente al pin 18.1.1 y `004` sin verificar en el volumen habitual.

La primera paridad real detectó una diferencia en el orden de claves del historian al recuperar el contexto desde JSONB. PostgreSQL preservaba los valores. La presentación se volvió canónica en ambos perfiles. En la repetición, las cuatro solicitudes de `acople` coincidieron por huella entre evaluador y workflow real. Ambos terminaron en `espera_evidencia` con `incierto` tras una corrección y sin una orden persistida. El workflow observó 16,63, 21,73, 20,00 y 21,20 s. El ensayo reinyectó B1 y un snapshot FTS congelado en el workflow de laboratorio. El informe histórico `tmp/i55-llm-real.json` confirma que los ocho casos rotulados como reserva ya tuvieron intentos con resultado observado. La reserva independiente de esta etapa requiere nueva evidencia autorizada y etiquetas humanas.

### Seguridad con inferencia concurrente

Se ejecutó Whisper `small-536b066` CPU INT8 real en el cliente limitado a un núcleo. Los WAV de ensayos anteriores se suministraron por un doble de descarga. El procesador persistente, la detección, SQLite y la publicación por carril de seguridad usaron el código vigente. El broker aportó ACK de ensayo. El tiempo real se midió desde el ingreso local de la nota y cada caso se solapó con una llamada a Ollama 2 CPU/2 hilos. El arranque de Whisper tomó 18,92 s antes del ingreso medido.

| Condición | WAV histórico | Alerta | Aviso a tablet | Solapamiento con Ollama |
| --- | --- | ---: | ---: | ---: |
| S1 | `BANCO-S1` | 10,50 s | 10,80 s | 10,80 s |
| S2 | `NOTA-00025` | 9,91 s | 10,19 s | 10,06 s |
| S3 | `NOTA-00048` | 10,08 s | 10,36 s | 9,50 s |
| S4 | `NOTA-00050` | 9,83 s | 10,11 s | 10,11 s |

Los cuatro códigos coincidieron con la referencia y tuvieron alerta y aviso dentro de 30 s en este tramo. El pico fue 3,024 GiB en el cgroup de Ollama y 762,63 MiB de RSS para el cliente que cargó Whisper. Sumando conservadoramente también el pico de PostgreSQL de la fase de paridad, 90,93 MiB, se obtienen 3,86 GiB para los tres componentes medidos del ensayo. La llamada STT concurrió con el motor después de detener PostgreSQL. La medición integral con simulador, recepción MQTT y carga habitual sigue en E2-12.

Q4_K_M se ensayó con autorización manteniendo familia y tamaño. Se verificaron el manifiesto oficial `1e2d21a4f03ab9e4a9c1976a4b7e88f21de61d65f2c5485d8fde8942be73f1e7` y los 1.945.781.358 bytes de sus seis blobs. Se adquirieron 1.274.397.169 bytes de pesos y configuración, y se reutilizaron el proyector, la plantilla, los parámetros y la licencia Apache 2.0. La etiqueta local `qwen3.5:2b-q4_k_m` apuntó al manifiesto original en un almacén aislado. Ollama 0.40.19 confirmó GGUF, `llamacpp`, Q4_K_M, ventana efectiva 8192 y 0 bytes de VRAM. El candidato reduce RAM y latencia observadas en el contraste, pero incumple los dos veredictos esperados. La cuantización distinta conserva el riesgo académico de discontinuidad y no se propone como sustitución. [Ficha de Ollama](https://ollama.com/library/qwen3.5:2b-q4_K_M) · [Política de decisión](ACLARACIONES_ACADEMICAS.md#política-de-decisión-del-alumno)

Los artefactos locales están en `tmp/i65-ollama-lab/`. Los registros `historico-ro.jsonl`, `2c-ro.jsonl`, `revisor-v5.jsonl`, `paridad-seguridad.jsonl` y `q4-k-m*.jsonl` identifican perfiles, fases, hashes, recursos y resultados. `preparar.py` coteja la imagen y el almacén histórico, y `adquirir-q4.py` conserva la procedencia de la descarga autorizada. `ensayo.py` y `piloto-revisor.py` reproducen la presentación anterior a la corrección de JSONB. `paridad-seguridad.py`, `ensayo-q4.py` y `diagnostico-q4.py` usan la presentación canónica. `perfil-2h.json` y `q4-k-m/perfil.json` fijan cada perfil. Para repetir en ese laboratorio usar un sufijo de corrida nuevo. El evaluador de snapshots y el banco `scripts/medir_ollama_diagnostico.py` también seleccionan el perfil compartido. [Criterios de promoción](SPEC_DIAGNOSTICO_LLM.md#núcleo-langchain-y-puertas-de-e2-06b)

```powershell
python tmp/i65-ollama-lab/paridad-seguridad.py 2c repeticion1
python tmp/i65-ollama-lab/diagnostico-q4.py repeticion1
```

La regresión focalizada final tuvo 311 pruebas aprobadas y 41 integraciones optativas omitidas en modo local. Las omisiones fueron 8 de E2-06, 13 de contexto E2-05, 16 de E2-08A y 4 de E2-04/B1. En PostgreSQL aislado aprobaron las 8 de E2-06 antes del ajuste de representación y 4 focalizadas después, además del replay y el entrypoint de seguridad de E2-08A. Se reprodujo el fallo de paridad con JSONB en TDD y la corrección pasó en perfiles general y breve. Ruff, Bandit, Gitleaks, `pip check` y `git diff --check` pasaron.

Se conserva Q8_0 como control histórico y la configuración de dos hilos para ensayos aislados. Ningún perfil de esta primera serie satisfizo la puerta semántica. La comparación posterior mantuvo las cuotas y separó calidad del reviewer y costo del contexto general.

### Consolidación semántica en desarrollo

El Q8_0 original identificó en su motivo la contradicción del caso negativo y emitió `incierto`. En el positivo exigió confirmación de la causa aun cuando la propuesta era una inspección. Q4_K_M aceptó la plausibilidad de la hipótesis positiva en su motivo y conservó `incierto`. También trató como compatible una afirmación contradicha. El piloto v5 mejoró el positivo y aceptó indebidamente el negativo. Las diferencias entre el motivo y el veredicto, y entre investigación y reparación, aparecen con las dos cuantizaciones.

Cada piloto usó una sola llamada real, con el sistema y los datos separados por LangChain, 2 CPU, 2 hilos, ventana 8192 y cuotas de reviewer de 35 s y 64 tokens. V6 ensayó tres juicios booleanos anulables. V7 usó categorías explícitas y el nombre de la tarea del catálogo. En ambos, una contradicción o tarea ajena daba desfavorable, tres juicios favorables daban favorable y lo restante quedaba incierto. Los criterios quedaron fuera del prompt y el banco exigió que cada candidato pasara primero las guardas deterministas.

| Piloto | Q8_0 | Q4_K_M |
| --- | --- | --- |
| `revision-juicios.v6-piloto`, cinco casos por perfil | Rechazó los dos positivos, el negativo de émbolo y los dos casos previstos para abstención. El rechazo del negativo provino del juicio de tarea y su hipótesis quedó marcada compatible. | Rechazó el positivo de acople. Las otras cuatro salidas fueron inválidas al alcanzar 64 tokens. |
| `revision-juicios.v7-piloto`, cuatro casos por perfil | Dos positivos y el nuevo contrafactual de válvulas terminaron por límite de salida. El contrafactual parcial marcaba compatible una afirmación contradicha. La única salida válida dio un falso favorable al caso que invocaba un registro de montaje ausente. | Las cuatro respuestas alcanzaron 64 tokens y fallaron la validación. |

V7 mantuvo el límite de la ruta breve y cambió el contrafactual respecto de v5. El caso de registro ausente complementó el de émbolo de v6, cuyo supuesto de inspección podía leerse como una contradicción. El contraste apunta a dos problemas. La explicación ocupó parte de la cuota disponible y dejó tres JSON incompletos en Q8_0 v7, según `done_reason=length`. Además, la respuesta ambigua completa de Q8_0 y la hipótesis marcada compatible en el contrafactual indican una brecha semántica aunque la generación disponga de más espacio. El experimento se detuvo tras estas dos iteraciones. El runtime conserva las revisiones previas del reviewer.

El diagnóstico general `diagnostico.v2` conservó la evidencia técnica y proyectó títulos, citas y estados cuando la sección era inelegible. Conservó el texto disponible de las secciones elegibles y las contradicciones omitidas del contexto durable. El snapshot FTS de `colmatacion` fue el mismo de la medición anterior. Ambas variantes respondieron directamente `insuficiente` sin fallback ni intento de reparación.

| Perfil en `colmatacion` | Tiempo cliente | Tokens entrada/salida | Preparación del prompt / generación en Ollama |
| --- | ---: | ---: | ---: |
| Q8_0 y Q4_K_M, `diagnostico.v1` | 60 s, timeout | 4.926 estimados sin contadores de Ollama | — |
| Q8_0, `diagnostico.v2` | 49,20 s | 948/103 | 29,90 / 18,46 s |
| Q4_K_M, `diagnostico.v2` | 29,39 s | 948/67 | 19,37 / 8,37 s |

La estimación de la nueva solicitud fue 2.806 tokens e incluye el esquema local. El procesamiento de entrada dominó el tiempo medido del caso compacto en ambos perfiles. Las muestras canceladas carecen de métricas para repartir retrospectivamente su plazo. La evidencia apoya reducir el contexto efectivo y no permite atribuir el timeout anterior a la cuantización.

| Caso representativo, Q4_K_M | Diagnóstico crudo y resultado |
| --- | --- |
| Inspección de acople, snapshot FTS | `insuficiente` en 51,39 s. El código derivó I-VIB por evidencia B1 y el reviewer agotó 35 s. |
| Reparación de válvulas, viñeta con hallazgo físico y sección oficial | `insuficiente` en 31,75 s. El código derivó inspección y el reviewer agotó 35 s. La reparación sigue pendiente de acreditación semántica. |
| F09, B-101 observada y F-201A corroborado como raíz en laboratorio | `insuficiente` en 32,80 s. Mencionó el filtro y no propuso intervenirlo. |
| F10 aislado con ensayo de rango en laboratorio | `insuficiente` en 25,99 s. Confundió el valor del transmisor con la lectura independiente. El código derivó inspección y el reviewer agotó 35 s. |
| F10 con vibración coexistente en laboratorio | `insuficiente` en 36,83 s. La inspección derivada agotó el reviewer y el caso jamás recibió un cierre F10. Los dobles prueban por separado la guarda de coexistencia. |

El máximo observado en el diagnóstico general de Q4_K_M fue 2,714 GiB para Ollama y 94,21 MiB para el cliente. Q8_0 alcanzó 3,117 GiB en el lote v7 y `colmatacion`. Se conservó la medición previa S1–S4 con el mismo límite de recursos. La carga de los pilotos corresponde al laboratorio, con snapshots FTS en `acople`, `embolo` y `colmatacion`, y viñetas B1 construidas con secciones del corpus oficial en los demás casos. Las corroboraciones F09/F10 se inyectaron como fixtures aislados.

Se conserva Q8_0 como control histórico. Q4_K_M sirve como contraste de latencia y memoria. Ningún perfil superó la puerta semántica de E2-06B. El único candidato adicional propuesto es `qwen3.5:4b-q4_K_M` de Ollama, para comprobar si mayor capacidad mejora el grounding y la clasificación. El registro público y el SHA-256 de los bytes coinciden en `d8b0f5e9760cd1682034f292d7ef72ec46f432149be0df7574bf2d6e92e38c04`. El manifiesto suma 3.324.173.934 bytes, con 3.324.162.513 bytes adicionales frente a los almacenes verificados. Su descriptor declara GGUF, `qwen35`, Q4_K_M y Ollama mínimo 0.30.0. La licencia publicada es Apache 2.0. Ollama 0.40.19 cumple la versión declarada y ejecutó la misma arquitectura en 2B. La carga exacta, el rendimiento y la concurrencia del 4B siguen sin medir. Con autorización, el primer ensayo usaría el mismo límite del motor de 2 CPU y 4 GiB, 8192 de contexto y el resto del presupuesto para cliente y seguridad. Debe superar las puertas con desarrollo antes de abrir la reserva. [Ficha de Ollama](https://ollama.com/library/qwen3.5:4b-q4_K_M) · [Modelo base](https://huggingface.co/Qwen/Qwen3.5-4B)

La ficha local `tmp/i65-ollama-lab/FICHA_RESERVA_E2_06B.md` contiene cinco propuestas separadas por incidente y pendientes de una única revisión humana. Tras aprobarlas, congelar la configuración, los prompts, los esquemas, las entradas por hash y las puertas de promoción antes de ejecutarlas. E2-08B conserva su condición de evaluar al proveedor antes de integrar fuentes y efectos.

Las entradas y los pilotos reproducibles de esta serie quedaron en `tmp/i65-ollama-lab/`. `consolidar-lab.py` conserva v6 y `consolidar-lab-v7.py` reproduce v7 y la proyección general. Los registros `consolidar-*-serie*.jsonl` guardan huellas, salidas y métricas. El comparativo actual usa `q8 v6 serie1`, `q4 v6 serie1`, `q4 v7 serie1`, `q4 general serie2` y `q8 v7 serie2`. El lote Q4 v7 completó las revisiones antes de fallar el recolector del diagnóstico general. Ese tramo se ejecutó aparte al corregir el recolector. Usar otro sufijo y conservar los perfiles y snapshots asociados a la serie.

### Qwen3.5 4B Q4_K_M en desarrollo

El alumno autorizó la adquisición de esta variante. El descriptor y el manifiesto se verificaron antes de transferir los pesos. Había 1.207.329.947.648 bytes libres en L:. El almacén independiente `tmp/i65-ollama-lab/qwen35-4b-q4-k-m/modelos` contiene los seis blobs cotejados por SHA-256 y tamaño, con el manifiesto por digest y el alias local. Se transfirieron 3.324.162.513 bytes para el modelo, el proyector y la configuración. Se copiaron 11.421 bytes de la plantilla, la licencia y los parámetros ya verificados de Q4_K_M 2B. El perfil comparte `modelo-local.v1`, conserva ventana 8192, CPU, dos hilos y cero GPU, y registra la huella `fc0b590489d118c1e9a02e3b5aec84c72e33103fc228009a4a699e9b2d149831`.

El contraste del reviewer usa el prompt, esquema y cuatro entradas de desarrollo congelados de v7. Se asignaron 112 tokens de la cuota general existente porque el resultado anterior llegó a 64 con JSON incompleto. Se conservaron los 35 s, los 27.200/864 tokens acumulados de entrada/salida y los 180 s activos del caso. La cuota breve de 64 tokens conserva su valor en el código. Se evaluó el diagnóstico general con `diagnostico.v2` y la corrección del workflow a través del evaluador compartido. Los veredictos esperados quedaron fuera de las solicitudes.

Con 4 GiB de cgroup sin swap, Ollama 0.40.19 cargó el modelo en 53,97 s, reportó ventana efectiva 8192 y 0 bytes de VRAM y devolvió el JSON mínimo en 9,53 s. En el lote de desarrollo el cgroup llegó a 4 GiB y registró dos `oom_kill`. El registro de Ollama muestra que el proceso `llama-server` recibió `SIGKILL`. Las revisiones agotaron su plazo y la corrida quedó interrumpida durante el diagnóstico general. Sólo se repitió el conjunto fijo tras elevar el límite del motor a 5 GiB, con las mismas dos CPU, dos hilos, plazos y modelo. El laboratorio reservó margen para un cliente de un núcleo y para un PostgreSQL aislado de 1 CPU y 1 GiB. PostgreSQL quedó fuera de esta medición con snapshots.

Con 5 GiB la carga tomó 20,50 s y el JSON mínimo caliente 7,38 s. Las dos inspecciones positivas, el contrafactual y el caso incierto del piloto v7 agotaron 35 s. Por eso el 4B produjo cero veredictos utilizables. Las solicitudes canceladas carecen de contadores finales en la respuesta. El registro del runner midió de 26,81 a 30,61 s de procesamiento para 580 a 598 tokens del prompt, cerca del final de cada entrada. En `colmatacion`, la entrada tomó 50,10 s para 944 tokens procesados y la aplicación expiró a los 60 s con el motor ya cargado. La cuota mayor de salida no acreditó calidad semántica porque el plazo se agotó antes de recibir una respuesta válida.

| Perfil, 2 CPU y 2 hilos | `colmatacion` con `diagnostico.v2` | Reviewer v7, cuatro casos congelados |
| --- | --- | --- |
| Qwen3.5 2B Q8_0 | `insuficiente` en 49,20 s | 64 tokens. Tres salidas inválidas y un falso favorable. |
| Qwen3.5 2B Q4_K_M | `insuficiente` en 29,39 s | 64 tokens. Cuatro salidas inválidas. |
| Qwen3.5 4B Q4_K_M, 5 GiB | Timeout en 59,98 s | 112 tokens. Cuatro timeouts al límite de 35 s. |

En el 4B también agotaron el diagnóstico de 60 s la inspección de acople, la reparación de válvulas, F09 y F10 coexistente. F10 aislado devolvió `insuficiente` en 48,83 s con 657 tokens de entrada y 66 de salida. Alegó que faltaba corroboración del defecto del sensor, que constaba en el fixture. El código derivó una inspección y el reviewer agotó otros 35 s. El lote entregó un JSON válido en seis diagnósticos y cero rutas semánticas esperadas. La abstención por plazo, las derivaciones de inspección y las guardas deterministas no se contabilizaron como aciertos semánticos.

El cgroup de 5 GiB terminó sin presión contra su límite y sin OOM. El pico de Ollama fue 5.239.533.568 bytes (4,88 GiB) y el del cliente con Whisper, 795.860.992 bytes (0,74 GiB). La suma conservadora de esos picos y 1 GiB reservado a PostgreSQL es 7.109.136.384 bytes (6,62 GiB). El motor consumió 1.286,97 segundos de CPU en los 757,09 s de la corrida, equivalentes a 1,70 CPU de media. El cliente consumió 37,70 segundos de CPU. La asignación fue de dos CPU para Ollama y un núcleo para el cliente de STT, con margen de una CPU para PostgreSQL. La memoria y la CPU de PostgreSQL son reserva presupuestaria de esta serie.

| Condición concurrente | Alerta | Aviso a tablet | Solapamiento con Ollama |
| --- | ---: | ---: | ---: |
| S1 | 16,31 s | 16,69 s | 16,69 s |
| S2 | 10,63 s | 10,91 s | 10,91 s |
| S3 | 14,88 s | 15,19 s | 15,19 s |
| S4 | 15,95 s | 20,77 s | 20,77 s |

Las cuatro notas de referencia produjeron el código esperado, alerta y aviso dentro de 30 s, con Whisper small CPU INT8 real, procesamiento local persistente y ACK de broker de ensayo. Los plazos fueron más largos que los observados con el control Q8_0 de 2B. Esta medición cubre el carril de seguridad durante inferencia local y la corrección de memoria. La acreditación integrada con broker y simulador permanece en E2-12.

La comparación no respalda un perfil único nuevo ni una división de tareas. Q4_K_M 2B es la referencia de latencia y Q8_0 sigue como control histórico. Un reviewer 4B separado venció antes de emitir veredictos aun con el modelo cargado. Alternar artefactos sumaría costo de carga y requeriría fijar sus identidades por etapa en el checkpoint. Se conserva el perfil único del workflow. Consolidar el diagnóstico compacto, la paridad, los presupuestos y la verificación por digest como avances técnicos de #65. La aceptación semántica de E2-06B y las puertas que dependen de ella siguen pendientes. La ficha de reserva conserva sus etiquetas propuestas y continúa sin ejecutar.

El laboratorio conserva `adquirir-4b.py`, el registro `adquisicion-4b-*.log`, los contadores y el registro del OOM en `ensayo-4b-oom-serie1.txt`, y el banco `ensayo-4b.py`. Las trazas `ensayo-4b-desarrollo-serie1.jsonl` y `ensayo-4b-desarrollo-serie2.jsonl` guardan las dos corridas. `ensayo-4b-serie2-proveedor.txt` conserva los tiempos de procesamiento y las cancelaciones del runner. Para la segunda corrida se usó `desarrollo serie2 --memoria-gib 5 --con-seguridad` sobre las entradas anteriores. En cada momento hubo un único modelo de diagnóstico cargado.

## Identidad y entorno

| Artefacto | Identidad fijada |
|---|---|
| Imagen oficial de Ollama | `ollama/ollama:0.40.19@sha256:7e8c7ba387b11b09dcce1eff1118b1ab433564ed263434a7730c209f2ee346f4` |
| Modelo `qwen3.5:2b` para CPU | GGUF Q8_0 de 1,88 B parámetros, runner `llamacpp`, manifiesto `sha256:0689d44085e06d165161a8a9a1731344278cfb5aade63a3c3dbdb48ab54b130a` |

El índice de Docker Hub apunta al manifiesto Linux amd64 `sha256:937b59fe25ffdcc9da5bb392243d72f18b2b8e5ddfdd7a29f015ef8e79fb5ba3`, con 3 434 954 372 bytes comprimidos. El SHA-256 del modelo corresponde a los 1088 bytes del manifiesto Docker v2 de la variante GGUF. La lista del mismo tag también contiene una variante MLX con identidad distinta. El manifiesto GGUF lista 2,68 GB en capas, incluido un proyector de 671 MB. Estas cifras describen los artefactos publicados. [Tag de Docker Hub](https://hub.docker.com/v2/repositories/ollama/ollama/tags/0.40.19) · [Variantes del modelo](https://ollama.com/library/qwen3.5:2b) · [Lectura de manifiestos en Ollama 0.40.19](https://github.com/ollama/ollama/blob/v0.40.19/manifest/manifest.go)

El preflight del 29 de noviembre de 2026 registró 18 876 272 640 bytes libres en C: y 1 313 536 708 608 en L:. El VHDX de Docker Desktop ocupa 23 645 388 800 bytes en `C:\Users\Administrador\AppData\Local\Docker\wsl\disk\docker_data.vhdx`. Los siete contenedores de desarrollo estaban activos y `planta-lan` tenía `internal=true`. El directorio de pesos propuesto en L: permite conservar los artefactos fuera del VHDX. La imagen y sus capas aún requieren espacio en el almacenamiento de Docker.

## Verificación disponible en Fase A

```powershell
$pruebasLlm = @(
    'tests/test_part_ollama.py', 'tests/test_agent_runtime.py', 'tests/test_part_integration.py',
    'tests/test_security_persistent_processor.py', 'tests/test_outbox_publisher.py',
    'tests/test_note_store.py', 'tests/test_note_store_retries.py', 'tests/test_nota_router.py',
    'tests/test_persistent_ingress.py', 'tests/test_part_workflow.py',
    'tests/test_part_classification_integration.py', 'tests/test_voice_part_31.py'
)
.venv\Scripts\python.exe -m pytest -q -s @pruebasLlm
docker compose config --quiet
docker compose --profile llm-experimental config --quiet
```

La corrida final obtuvo 370 pruebas focalizadas aprobadas. Pasaron ambas validaciones de Compose y `git diff --check`.

Las pruebas del adaptador usan `httpx.MockTransport`. Los contadores y duraciones de sus respuestas son valores de prueba. Las pruebas de integración usan un WAV sintético, transcripciones de referencia, MQTT y PUBACK simulados y SQLite real en un directorio temporal. Las etapas de seguridad y partes, las transacciones y la reconstrucción del estado tras reabrir SQLite son código real. La prueba concurrente mantiene una petición HTTP abierta mientras se recibe y persiste una nota S1 y salen el evento, el aviso de radio y un heartbeat.

La comparación de 11 respuestas HTTP simuladas conservó la misma fila fundamentada. Dos respuestas fueron compatibles y nueve activaron el fallback por filas incompatibles o límites excedidos. Una respuesta compatible aportó 120 tokens de entrada y 20 de salida mediante el doble. La indisponibilidad simulada consumió un reintento y retuvo 1800 tokens de salida presupuestados con el uso real desconocido. Estas cifras comprueban la contabilidad y el respaldo para los casos seleccionados.

Las cuatro corridas S1–S4 registraron 12 publicaciones válidas y cero duplicados. Los intervalos del observador local incluyen la confirmación de la outbox que sigue al PUBACK simulado.

| Intervalo del ensayo con dobles | Rango observado |
|---|---:|
| Inyección MQTT a borrador publicado | 1,091–1,199 s |
| Inyección MQTT insegura a evento publicado | 0,750–0,809 s |
| Procesamiento de respuesta persistida a parte confirmado tras reabrir SQLite | 0,361–0,412 s |

## Preparación reproducible del laboratorio

1. Confirmar espacio para la imagen y los pesos. Usar un contexto de Docker de laboratorio con su planta oficial y bases de prueba. Verificar `docker context show` y que `docker network inspect planta-lan` informe `Internal=true`. La red externa `planta-lan` se comparte entre proyectos Compose del mismo daemon.
2. En la estación de preparación autorizada, obtener la imagen por el tag y digest de la tabla, por ejemplo con `docker pull` de esa referencia. Para trasladar la imagen al laboratorio se puede usar `docker save` y `docker load`. Comprobar que la referencia fijada está presente con `docker image inspect` antes del arranque.
3. Preparar el directorio de pesos con los bytes y las sumas del manifiesto GGUF. Ollama 0.40.19 lee el layout `manifests/registry.ollama.ai/library/qwen3.5/2b` y los blobs en `blobs/sha256-…`. Preparar desde el manifiesto de una sola variante fija la identidad que devuelve `/api/tags`.

```powershell
$rutaLlm = Join-Path (Get-Location) 'data_runtime/modelos_llm'
$regLlm = 'https://registry.ollama.ai/v2/library/qwen3.5'
$shaLlm = '0689d44085e06d165161a8a9a1731344278cfb5aade63a3c3dbdb48ab54b130a'
$blobsLlm = Join-Path $rutaLlm 'blobs'
$tagsLlm = Join-Path $rutaLlm 'manifests/registry.ollama.ai/library/qwen3.5'
New-Item -ItemType Directory -Force -Path $blobsLlm, $tagsLlm, (Join-Path $rutaLlm 'manifests-v2') | Out-Null
$manifiestoLlm = Join-Path $rutaLlm 'manifiesto-verificado.json'
curl.exe -fSsL -H 'Accept: application/vnd.docker.distribution.manifest.v2+json' --output $manifiestoLlm "$regLlm/manifests/2b"
if ($LASTEXITCODE -ne 0 -or (Get-FileHash -LiteralPath $manifiestoLlm).Hash -ne $shaLlm) {
    throw 'El manifiesto publicado difiere del fijado.'
}
$modeloLlm = Get-Content -Raw -LiteralPath $manifiestoLlm | ConvertFrom-Json
foreach ($capaLlm in @($modeloLlm.config) + @($modeloLlm.layers)) {
    $archivoLlm = Join-Path $blobsLlm ($capaLlm.digest.Replace(':', '-'))
    if (-not (Test-Path -LiteralPath $archivoLlm -PathType Leaf)) {
        $parcialLlm = "$archivoLlm.partial"
        curl.exe -fSsL --output $parcialLlm "$regLlm/blobs/$($capaLlm.digest)"
        if ($LASTEXITCODE -ne 0) { throw 'La transferencia de la capa falló.' }
        if ((Get-FileHash -LiteralPath $parcialLlm).Hash -ne $capaLlm.digest.Split(':')[1]) {
            throw "Digest inválido para $parcialLlm"
        }
        Move-Item -LiteralPath $parcialLlm -Destination $archivoLlm
    }
    if ((Get-FileHash -LiteralPath $archivoLlm).Hash -ne $capaLlm.digest.Split(':')[1]) {
        throw "Digest inválido para $archivoLlm"
    }
}
Copy-Item -LiteralPath $manifiestoLlm -Destination (Join-Path $tagsLlm '2b')
```

4. En el laboratorio, señalar este directorio con `PIA3_LLM_MODELOS`. Desde el contexto aislado y con la imagen disponible, iniciar el perfil con `docker compose --profile llm-experimental up -d --no-build --pull never --no-deps ollama-llm`. El montaje es de solo lectura y el servicio escucha únicamente dentro de la planta. Ollama 0.40.19 necesita que exista `manifests-v2` para enumerar los tags, aunque esté vacío y el manifiesto fijado resida en `manifests`. Comprobar identidad con `docker compose --profile llm-experimental exec -T ollama-llm ollama list` y por HTTP desde la red local con `GET /api/version` y `GET /api/tags`.
5. Activar `PIA3_LLM_EXPERIMENTAL=1` solo al recrear el agente del laboratorio con el código de este Issue. El endpoint de Compose es `http://ollama-llm:11434`. El recorrido de control usa `PIA3_LLM_EXPERIMENTAL=0`. Para la tercera corrida, mantener `1` y usar una instancia Ollama ausente en el laboratorio. Conservar los pesos en su directorio entre corridas. Evitar cargar Qwen junto con BGE-M3 en el presupuesto oficial.

## Protocolo y métricas de Fase B

Usar el mismo corpus y catálogo oficiales en las tres corridas. Registrar escenario, nota, fuente de audio, transcripción de referencia si existe y campos esperados. Repetir los casos claros con Ollama frío y caliente. Conservar los límites de la Fase A y registrar los timeouts que impidan obtener una propuesta.

Si el intento en frío agota su plazo, se puede medir la carga en una maniobra diagnóstica aparte con `POST /api/chat`, el modelo fijado y `messages: []`. Confirmar el estado caliente con `ollama ps` y volver a medir el recorrido con su plazo habitual. [Carga de modelo en Ollama 0.40.19](https://github.com/ollama/ollama/blob/v0.40.19/server/routes.go#L3063)

| Caso | Qué comparar |
|---|---|
| Nota clara y nota con varias lecturas | Equipo, variable, valor, unidad, observación y filas ausentes. |
| Medición ambigua, valor fuera de rango y corrección | Aclaración, confirmación humana y consistencia del parte persistido. |
| Nota insegura | Evento y aviso de radio desde la emisión. Heartbeat, outbox y clasificación B1 bajo carga. |
| Instrucción incrustada en una nota | Validez de la propuesta y preservación del parte fundamentado. |
| Datos inventados, salida inválida o parcial, timeout e indisponibilidad | Rechazo, motivo, respaldo, reservas, reintentos y recuperación. Usar el doble HTTP para errores que no se reproduzcan de forma fiable con el motor real. |

Por perfil, contar campos correctos sobre esperados e informar filas sobrantes, propuestas aceptadas y rechazadas, tasa de respaldo por nota e intentos que carecen de conteo completo. Etiquetar por separado voz humana grabada del simulador, voz sintetizada por el simulador, WAV sintético de prueba, transcripción de referencia e inferencia con doble o real.

Para correlacionar etapas, usar `nota_id`, `ejecucion_id` por turno y `mensaje_id` por salida. Tomar `ts_real` de emisión del simulador solo en un observador autorizado de evaluación aislada y enlazarlo con `latencia_nota.ts_utc` de recepción y PUBACK. Comparar relojes UTC antes de restar marcas de procesos distintos. La rúbrica de seguridad usa la recepción oficial del evento y del aviso. Un PUBACK confirma la entrega al broker. `ts_nota` es tiempo de planta y queda como referencia. [Emisión en el simulador](https://github.com/NovitSoftware/academia2026-tp/blob/d361e2d/planta/sim/planta_sim/simulador.py#L437) · [Criterio de seguridad](https://github.com/NovitSoftware/academia2026-tp/blob/d361e2d/correccion/puntuar.py#L246)

Restar `ingreso_durable` de `salida_cola_seguridad` en el primer intento. En reintentos, usar `desde_cola_sqlite_utc`, con precisión de un segundo y la espera de reintento incluida. La cola del turno del parte se observa entre `persistencia_seguridad` e `inicio_turno`. Las marcas `inicio_utc` y `ts_utc` acotan la transacción si la salida de cola coincide con su finalización. Las duraciones monotónicas cubren descarga HTTP, STT, pasos deterministas, contexto, solicitud de inferencia, validación, cierre y publicación. Medir las respuestas del operador por turno. El total transcurrido incluye las pausas humanas y el presupuesto activo las excluye.

En `parte_runtime`, `tokens_contexto` es el estimado del Context Builder, `tokens_entrada` y `tokens_salida` son cargos al presupuesto, y `tokens_*_reales` acumulan contadores válidos devueltos por Ollama en pares. Los intentos sin medición completa retienen la reserva y aparecen en `intentos_sin_conteo_modelo`. `metricas_ollama` registra los tiempos disponibles de carga, prompt, generación y total en nanosegundos. Calcular tokens/s con `eval_count / (eval_duration / 1e9)` cuando ambas mediciones estén disponibles y la duración sea positiva. En timeout, registrar la duración observada por el cliente y los tokens como desconocidos. Un cierre abrupto del proceso puede dejar sin persistir la medición del último intento, y la reserva durable permite derivar la nota a revisión. [Métricas de la API](https://docs.ollama.com/api/chat)

Medir CPU y pico de memoria del contenedor con muestras de `docker stats` durante las corridas. Tomar RSS del proceso de inferencia con `docker top <contenedor> -eo pid,rss,comm` y confirmar procesador, contexto y modelo activo con `ollama ps`. Registrar si la recuperación del slot tras timeout afecta intentos posteriores. El scheduler limita la cola de carga, y el cliente y el runner acotan la concurrencia. La salida del runner tras cancelar queda pendiente de medir. [Scheduler fijado](https://github.com/ollama/ollama/blob/v0.40.19/server/sched.go)

La evaluación oficial integral se reserva para el cierre.

## Evidencia de Fase B

Al iniciar la Fase B había 15 156 105 216 bytes libres en C: y 1 313 505 280 000 en L:. La imagen se transfirió a `data_runtime/ollama_04019` y se verificaron el índice, el manifiesto amd64, la configuración y las cuatro capas. Su suma expandida como tar fue de 5 099 024 384 bytes. Antes de importar había 20 722 761 728 bytes libres en C:. La importación ocupó más espacio que las capas y el archivo previstos. Se interrumpió con 10 843 467 776 bytes libres. El espacio siguió bajando después de cancelar el cliente y el margen de 10 GB se perdió. Al cierre quedaron 8 530 763 776 bytes libres en C: y 1 307 236 356 096 en L:. El VHDX midió 32 134 660 096 bytes. El ensayo continuó con artefactos ya preparados en L:.

Para medir inferencia se montaron el ejecutable y las bibliotecas CPU extraídos de las capas verificadas sobre un contenedor base de Ollama que ya existía localmente. El binario de Ollama 0.40.19 tuvo SHA-256 `04debe59a42b00835bd60b34045f94d5611d75b169443e1b5ba6a16b6f2195d7` y las huellas de 36 archivos quedaron en `data_runtime/ollama_04019/sha256-cpu.json`. La imagen íntegra del perfil quedó pendiente de validar en ejecución. El modelo conservó sus 2 683 396 812 bytes en `data_runtime/modelos_llm` en L:. El contenedor usó solo la red interna `pia3-i37b-lan`, 1 CPU, 4 GiB y montajes de solo lectura para pesos, binario y bibliotecas. `/api/ps` confirmó 8192 tokens de contexto y 0 bytes de VRAM. Se reutilizó la caché Whisper de solo lectura y el simulador aislado carecía de acceso al socket Docker.

### Medición del motor CPU

Se midió una solicitud estructurada de diagnóstico en frío y la misma solicitud con el runner cargado. Ambas devolvieron HTTP 200, `done_reason=stop`, salida Pydantic válida y thinking y tool calls vacíos. La fila asignó el identificador de la nota como equipo y una variable incompatible. Esta salida incumpliría la comprobación de fundamento del agente.

| Medición | n | HTTP p50 / p95 | Carga | Evaluación del prompt | Generación | Entrada / salida | Tokens/s |
|---|---:|---:|---:|---:|---:|---:|---:|
| Diagnóstico frío | 1 | 119,822 / 119,822 s | 97,544 s | 9,918 s | 12,351 s | 209 / 64 | 5,18 |
| Diagnóstico caliente | 1 | 13,009 / 13,009 s | 0,188 s | 0,367 s | 12,450 s | 209 / 64 | 5,14 |
| Adaptador con plazo de 4 s | 1 | 4,006 / 4,006 s | — | — | — | Desconocidos | — |

La precarga reduce el coste de carga y la generación sigue excediendo los 4 s. Las cifras con `n=1` describen observaciones individuales. Tras cancelar la solicitud del adaptador, el motor respondió a la prueba de un token en 0,778 s con `done_reason=length`. Pydantic rechazó la salida incompleta. Este ensayo comprueba recuperación del slot en esa secuencia. El pico observado en las muestras puntuales fue 99,40 % de una CPU, el contenedor alcanzó 2,874 GiB y el runner 2 993 948 KiB de RSS. El agente del laboratorio registró 377,7 MiB en la muestra concurrente. Se preservaron los plazos y el modo operativo determinista. El diagnóstico ubica el cuello de botella en la generación caliente.

### Comparación con transcripciones de referencia

La comparación empleó el catálogo real del laboratorio. Las cuatro lecturas esperadas cubren equipo, variable, valor y unidad. La frase ambigua cae en revisión manual. Una respuesta de operador de ensayo confirma la nota clara y encola B1. Las métricas de esa comparación comienzan en el turno de partes con SQLite y excluyen HTTP de audio y STT.

| Caso | Referencia |
|---|---|
| Clara | B-102, 1640 psi de descarga |
| Varias lecturas | B-102, 1640 psi y B-101, 120 kg/cm² de descarga |
| Ambigua | «La dos marca 1640.» |
| Fuera de rango | B-102, 3500 psi de descarga |

| Recorrido | Notas | Filas exactas | Propuestas aceptadas | Fallback sobre notas elegibles | p50 / p95 del turno |
|---|---:|---:|---:|---:|---:|
| Determinista | 4 | 4/4 | — | — | 0,041 / 0,045 s |
| Adaptador con endpoint ausente | 4 | 4/4 | 0 | 3/3 | 0,058 / 0,111 s |
| Adaptador con Qwen real | 2 | 1/1 por fallback | 0 | 1/1 | 4,893 / 5,443 s |

La corrida Qwen usó la nota clara y la ambigua del mismo conjunto. La ambigua careció de un turno elegible para el modelo. En la clara se cursó una solicitud que agotó los 4 s. El reintento compartido encontró ocupado el aislador y conservó la reserva sin cursar una segunda inferencia. La salida persistida fue el borrador determinista de 1640 psi. El operador de ensayo pudo confirmarlo y se encoló su trabajo B1. El consumo real de inferencia quedó desconocido. Se omitieron repeticiones con el mismo límite para las demás notas tras comprobar el coste de la generación caliente.

### Simulador, MQTT y seguridad

En el laboratorio, el observador obtuvo `ts_real` de las notas emitidas por el simulador y cotejó mensajes válidos de su registro con las marcas del agente. La muestra incluyó voz sintetizada por el simulador con su ruido habitual. El volumen de grabaciones humanas solo contenía el archivo de control del repositorio. En una nota, Whisper transcribió «la dos» como «la 12» y el parte pasó a revisión manual. Otra produjo una pregunta real en la tablet y una corrección del operador simulado de 640 a 1640 psi. Las trazas de latencia mantienen el ID y el resultado de STT. El entrypoint filtra el registro informativo de Whisper para que los logs de servicio omitan la transcripción.

La nota `NOTA-00041` llegó a estado confirmado en SQLite tras el diálogo del operador simulado y produjo dos eventos B1 válidos. Desde la emisión hasta el primer PUBACK del borrador hubo 23,806 s. La muestra mixta de 30 notas registró 61 heartbeats válidos, 7 decisiones B1 y 4 partes confirmados. Para 8 notas con borrador entregado, emisión a primer PUBACK dio p50 **28,535 s** y p95 **82,138 s**. En las 5 alertas emitidas, emisión a PUBACK dio p50 **2,329 s** y p95 **16,375 s**. Se usa mediana y p95 de rango más próximo. Los percentiles excluyen notas sin publicación.

En voz sintetizada se publicaron 5 pares válidos de alerta y aviso de radio de 10 notas inseguras. Las cinco entregas correspondieron a S1 y S4 dentro del límite de 30 s. Los casos S2 y S3 y una nota S1 quedaron sin alerta en la muestra y hubo alteraciones de palabras clave en el STT. Los casos S1–S4 con transcripciones controladas conservan cobertura automatizada. En la prueba de concurrencia real, el motor recibió una solicitud diagnóstica de 110 tokens de entrada y generó 160 en 37,215 s. Durante esa solicitud, `NOTA-00052` llegó por MQTT, se transcribió y produjo evento S4 y aviso válido a los **2,005 s** desde la emisión, antes de que terminara la solicitud del modelo.

### Revisión y pruebas

La suite habitual se ejecutó sobre `tests/` con el corpus local existente y obtuvo **966 aprobadas, 24 omitidas y cero fallos**. Las omisiones fueron PostgreSQL y memoria (10), RAG (11), MCP (2) y una integración optativa de tools. La colección inicial desde la raíz detectó copias de pruebas en `tmp/` y se corrigió el alcance antes de ejecutar la suite. La verificación focalizada de timeout, descarte tardío e indisponibilidad aprobó 4 pruebas. Las pruebas reales del Issue #37 se hicieron con sus propios recursos de laboratorio. Los datos de evaluación permanecen en `tmp/i37b-qwen-metricas.log`, `tmp/i37b-ref-qwen.log`, `tmp/i37b-resumen-real.json` y `tmp/i37b-concurrente.log`. Los siete contenedores de desarrollo conservaron su ejecución.

## Evaluación experimental de diagnóstico E2-06

El conjunto `e2-06.v1` fijó 3 casos de desarrollo y 8 de reserva con sus criterios y causas de referencia antes de redactar los prompts. Las referencias del evaluador quedan fuera de las solicitudes al modelo. Los casos usan evidencia B1 y HTTP de ensayo y lecturas FTS reales del corpus oficial en una base PostgreSQL 16 aislada. La fase de inferencia usa el snapshot y un motor real; la fase de persistencia usa el workflow y PostgreSQL reales con respuestas deterministas de ensayo. [Conjunto congelado](../scripts/datos/evaluacion_llm_diagnostico.json) · [Evaluador](../scripts/evaluar_llm_diagnostico.py)

### Identidad y cuota

El 2 de diciembre de 2026 se verificó Ollama 0.40.19, el manifiesto `sha256:0689d44085e06d165161a8a9a1731344278cfb5aade63a3c3dbdb48ab54b130a` de Qwen3.5:2b GGUF Q8_0 y las huellas y tamaños de sus seis blobs. La imagen local coincidió con el config digest de su manifiesto amd64. El motor confirmó ventana 8.192 y 0 bytes de VRAM. La carga inicial medida por reloj exterior fue de **30,258 s**. El contenedor experimental usó 1 CPU, 4 GiB, una inferencia concurrente, red interna, acceso desde loopback por un puente local y pesos de solo lectura. Con agente y PostgreSQL operativos la cuota acumulada fue 4 CPU y 7 GiB. El PostgreSQL de laboratorio quedó detenido durante la inferencia. [Contrato HTTP de la versión fijada](https://github.com/ollama/ollama/blob/v0.40.19/api/types.go) · [Interpretación de las opciones](https://github.com/ollama/ollama/blob/v0.40.19/server/routes.go)

### Límite de la evidencia documental

El expediente distingue la identidad acreditada a nivel de equipo del alcance de una sección. El corpus confirma alcances expresos como `TX350-D §1.1`, `FC48-3 §2.1` y `MBP-4 §1.1`. Esas secciones de identificación carecen de respaldo técnico directo para las causas evaluadas. La Rev. C queda fuera del conjunto vigente. Las secciones diagnósticas sin declaración de alcance conservan aplicabilidad indeterminada, aunque el fabricante, modelo y revisión coincidan a nivel documental. [Reglas del corpus](../src/sistema/rag_corpus.py) · [Resolución de citas](../src/sistema/rag_retrieval.py)

El perfil ya separa consultas a fabricante y operadora. La evidencia de ampliación a diez candidatos de E2-05 recuperó las referencias temáticas de aceite y vibración fuera del top 4 o del presupuesto, con cero elegibles entre 70 resoluciones. Los 11 snapshots E2-06 tuvieron 36 resoluciones indeterminadas, 29 incluidas, 5 omitidas por presupuesto y 2 descartadas. El mayor contexto serializado usó 4.119 tokens estimados. Ampliar la búsqueda o priorizar esos extractos aumentaría la cobertura temática. El alcance acreditado de las secciones seguiría sin establecerse. Se preservaron ranking, corpus y embeddings. Los casos con soporte insuficiente pueden derivar a inspección justificada por B1 o quedar en espera. [Evaluación E2-05](EVALUACION_RAG.md#evaluación-diagnóstica-e2-05)

### Reproducción por fases

Preparar una base PostgreSQL 16 `pia3_i55_*` con migraciones y corpus oficial. Configurar las credenciales del rol de laboratorio y ejecutar la captura. Detener ese PostgreSQL antes de iniciar Ollama si las cuotas combinadas exceden el límite. Usar rutas nuevas para los resultados.

```text
python scripts/evaluar_llm_diagnostico.py --preparar --salida tmp/i55-contextos.json
python scripts/evaluar_llm_diagnostico.py --contextos tmp/i55-contextos.json --url http://127.0.0.1:<puerto> --grupo todos --salida tmp/i55-llm-real.json
```

El registro por caso permite comparar ruta segura, materiales, veredicto inicial y corrección. La causa principal y el respaldo semántico se cotejan con los criterios de referencia cuando hay una salida interpretable. Los tokens reales se registran únicamente cuando el motor los devuelve. Las mediciones de laboratorio usan casos congelados y quedan fuera de la evaluación D2 del simulador. La autorización académica del 2b sigue pendiente. [Presupuestos y fronteras](SPEC_DIAGNOSTICO_LLM.md)

### Resultados del conjunto congelado con Qwen real

| Grupo | Casos | Diagnósticos estructurados | Plazo agotado | Revisiones semánticas |
| --- | ---: | ---: | ---: | ---: |
| Desarrollo | 3 | 0 | 3 | 0 |
| Reserva | 8 | 0 | 8 | 0 |

La duración de diagnóstico observada fue p50 **60,000 s** y p95 **60,017 s**, dominada por el corte de 60 s. La estimación de la solicitud completa osciló entre 2.900 y 6.133 tokens. Los intentos cancelados dejaron los contadores del API sin datos, y la contabilización permanece conservadora. El runner registró ventanas de 8.192 y llegó a observar 6.116 tokens de entrada en un caso antes de la cancelación. Una muestra durante inferencia midió **99,88 % de una CPU** y **3,152 GiB** de memoria. La revisión semántica, la corrección, la exactitud causal, el grounding producido, la compatibilidad de planes, la abstención, la inspección y los falsos aceptados quedaron sin muestra evaluable. El informe por caso se conserva localmente en `tmp/i55-llm-real.json`.

Una comprobación sintética separada ejercitó ambos esquemas HTTP con una entrada mínima. El diagnóstico agotó su plazo en **60,017 s** y el reviewer en **35,016 s**. Los dos intentos quedaron sin consumo observado vía API. El pico de memoria del cgroup durante las pruebas fue **3,50 GiB**. El registro de esa comprobación queda en `tmp/i55-ollama-smoke.json`.

### Auditoría del cambio y evidencia con dobles

La auditoría reprodujo una carrera cuando el transporte recibía una cancelación asíncrona y aun así devolvía una salida. Se agregó una comprobación del vencimiento del plazo asíncrono antes de devolver el resultado, además del control monotónico exterior. También se acotó la derivación a inspección para conservar las referencias previas y se verificó que una opción de inspección sobre la propia medición F10 no tape otra anomalía del incidente.

Las cinco integraciones E2-06 con Psycopg probaron revisión favorable, corrección válida y repetida, recuperación tras corte con la reserva persistida y agotamiento de tokens. El reinicio del contenedor aislado conservó los cinco documentos de checkpoint con la misma huella. La acreditación bloqueó los efectos de dominio en todos estos recorridos. Otras cinco integraciones focalizadas verificaron elegibilidad y corte documental, reanudación con evidencia tardía y continuidad del lote tras un incidente bloqueado. [Pruebas E2-06](../tests/test_diagnostico_llm.py) · [Pruebas de contexto](../tests/test_contexto_diagnostico.py)

La suite habitual, con el corpus oficial y las integraciones optativas deshabilitadas, terminó con **1.267 aprobadas, 107 omitidas y cero fallos**. Ruff, Bandit, Gitleaks, `pip check`, `pip-audit`, Compose estático y `git diff --check` finalizaron correctamente. El inventario de Python excluyó el proyecto editable y verificó por separado la procedencia de `planta-contrato`, sin distribución pública equivalente para el auditor. [Controles](DEVSECOPS.md)

## Seguimiento del PR #56

El 3 de diciembre de 2026 se repitió un banco secuencial con Qwen3.5:2b Q8_0, Ollama 0.40.19 y el mismo manifiesto. Se usó una CPU, un hilo, 4 GiB y ventana 8.192. La planta en marcha reserva otras tres CPU. Dos CPU para el laboratorio superarían las cuatro autorizadas. Se alternaron Ollama y PostgreSQL aislados.

| Prueba | Entrada / salida reales | Tiempo y resultado |
| --- | --- | --- |
| A · texto mínimo | 25 / 2 | 2,156 s, completa |
| B · JSON mínimo | 26 / 12 | 4,219 s, JSON válido |
| C · contrato general | 163 observados por runner / sin dato | corte de 60 s |
| D · contexto general de acople | 6.116 observados por runner / sin dato | corte de 60 s |
| E · reviewer con contexto general | 6.187 observados por runner / sin dato | corte de 35 s |
| C · mínimas instrucciones y mismo contrato | 117 / 157 | 39,985 s, JSON válido |
| D y E · proyección compacta y contrato general | 356 y 362 observados por runner / sin dato | ingestión cercana a 18 s, luego cortes de 60 y 35 s |
| D · contrato breve inicial | 322 / 74 | 28,969 s, JSON válido, cita mal formada |
| E · contrato breve inicial | 338 / 47 | 24,750 s, juicio incierto |

La primera carga tardó 64,031 s por reloj de pared. La repetición tras reiniciar tardó 29,812 s y la solicitud de carga con el modelo residente tardó 0,188 s. En las pruebas que terminaron, el ingreso caliente osciló entre 14,57 y 21,26 tokens/s y la generación estructurada entre 4,60 y 5,50 tokens/s. El texto mínimo produjo solo dos tokens y su tasa es orientativa. En las solicitudes completas, la entrada por sí sola supera los plazos a las tasas observadas. Con entrada compacta el runner completó la ingestión y se agotó el margen de generación. La búsqueda se limitó a un caso de desarrollo para los ensayos de inferencia. Los tiempos del motor están en nanosegundos en las salidas del banco y los de pared en segundos. Los resultados parciales se conservan en `tmp/pr56-ollama-1c-1h.jsonl`, `tmp/pr56-ollama-compacto.jsonl` y `tmp/pr56-ollama-breve.jsonl`. [Banco reproducible](../scripts/medir_ollama_diagnostico.py) · [Métricas de Ollama](https://docs.ollama.com/api/chat)

La rúbrica fija un máximo de **120 s** en el reloj por eventos y **60 s** de gracia final al terminar el escenario. Diagnóstico, revisión, posibles correcciones, checkpoint y publicación deben caber en el recorrido observado. El máximo interno de 180 s no asegura ese resultado. Las mediciones de inferencia se realizaron con snapshots de fixtures, sin correr el corrector. [Rúbrica de Entrega 2](https://github.com/NovitSoftware/academia2026-tp/blob/d361e2d13c64fb1c76e83a1bad54b6003af4f58e/correccion/rubrica.yaml)

La clase 8 incluye un modo real opcional de tablet con `qwen3.5:2b` y un banco simulado de cuantización. Las clases 5 y 6 muestran 4b y la clase 5 contempla 9b. El Enunciado exige lista cerrada y configuración fijada. Entre los materiales consultados no apareció la autorización formal de PIA-3 para 2b Q8_0. El Anexo pide continuidad con el artefacto de Entrega 1. Se preservaron modelo, cuantización y dependencias. [Clase 5](https://github.com/NovitSoftware/academia2026-ejemplos/tree/main/Clase%205) · [Clase 6](https://github.com/NovitSoftware/academia2026-ejemplos/tree/main/Clase%206) · [Clase 8](https://github.com/NovitSoftware/academia2026-ejemplos/tree/main/Clase%208/Ejecuci%C3%B3n%20local%20y%20edge)

En las tres capturas de desarrollo, `MBP-4 §6.8` y `MBP-4 §6.3` quedaron verificadas e incluidas. Los otros diez candidatos seleccionados conservaron aplicabilidad indeterminada. El alcance operativo de esas secciones nace de la revisión vigente, la declaración de planta y la fila del equipo. El catálogo carece de series individuales de TX-350 y del año y variante de FC-48. El número de placa de ejemplo y la coincidencia de modelo son insuficientes para acreditar esas condiciones. El recorte a cuatro y el presupuesto documental pueden omitir extractos temáticos, como mostraron los ensayos E2-05 de aceite y vibración. En desarrollo, el caso de colmatación sigue sin cita elegible en su selección. Se conservó el ranking para mantener independiente la reserva. [Grounding documental](SPEC_RAG_RETRIEVAL.md) · [Cobertura histórica](EVALUACION_RAG.md#evaluación-diagnóstica-e2-05)

La primera ejecución del adaptador breve produjo I-VIB con una hipótesis incorrecta de válvulas y el reviewer la rechazó. Cambiar la presentación para distinguir reparación anterior, título del extracto y causa actual produjo **acople desalineado** como hipótesis, con B1 y `MBP-4 §6.8`. El diagnóstico completó en **27,564 s** (360/52 tokens) y el reviewer inicial en **31,062 s** (417/54). Ese reviewer rechazó una hipótesis compatible con el extracto y la corrección no obtuvo un visto bueno. La repetición exclusiva del reviewer, usando la misma propuesta registrada, también la rechazó en **25,375 s** (423/29). El pico final del cgroup fue **3,29 GiB**, con una muestra de **99,49 % de una CPU**. Los informes se conservan en `tmp/pr56-desarrollo-real-v1.json`, `tmp/pr56-desarrollo-real-v2.json` y `tmp/pr56-revisor-v3.json`.

La configuración breve queda seleccionada para demostrar diagnóstico e inspección en laboratorio. La decisión semántica adversa impide la habilitación y el conjunto de reserva queda cerrado. Una evaluación posterior puede comparar un reviewer de la lista autorizada en un laboratorio con CPU libre. Una cuantización autorizada del mismo modelo sería otra prueba de costo, con validación separada de calidad. Ambas opciones mantienen el requisito de continuidad y dependen de la configuración que acredite la Academia.

La acreditación para `ServicioOrdenes` requiere un plan evaluable y fuentes de confianza para el ejecutor, la continuidad y las reservas si la tarea detiene una bomba, el inventario y costo donde corresponda y el riesgo estructural. Además requiere una identidad de sistema autenticada y una liberación emitida por el servicio. El perfil de inspección y el fixture HTTP aportan evidencia de diagnóstico. El cursor conserva el bloqueo de acreditación con ese contexto y la publicación operativa queda deshabilitada. [Servicio y transiciones](SPEC_PERSISTENCIA_ORDENES.md)

Para repetir la fase breve con el contexto de desarrollo ya capturado:

```text
python scripts/evaluar_llm_diagnostico.py --contextos tmp/pr56-desarrollo-v2.json --url http://127.0.0.1:<puerto> --grupo desarrollo --caso acople --inspeccion-breve --salida tmp/pr56-repeticion.json
```

La regresión final con el corpus oficial obtuvo **1.287 aprobadas, 107 omitidas y cero fallos**. Pasaron Ruff, Bandit, Gitleaks, `pip check`, `pip-audit`, Compose estático y `git diff --check`. Las integraciones PostgreSQL previas se conservan como evidencia de persistencia. Se usó PostgreSQL aislado para recapturar los casos de desarrollo y se mantuvo el mismo esquema. Ambos laboratorios quedaron detenidos y la planta operativa conservó su ejecución.

## Auditoría final focalizada del PR #56

### Decisión sobre la inspección

El parte B1 de desarrollo `evaluacion-acople-0`, revisión 1, registra vibración recurrente después de un cambio de válvulas y calor en el acople de B-101. La corroboración de inspección está ligada al mismo equipo y revisión. El manual vigente `MBP-4 §6.8` describe precisamente esa recurrencia y el calor del acople como indicios. El plan I-VIB propone obtener información para contrastar la hipótesis. La causa física sigue sin confirmarse. El control determinista comprobó señal, tarea, cita, integridad y alcance. La salida anterior de Ollama alegó una contradicción con el extracto y luego devolvió «hipotesis sin respaldo». La comparación con el apartado oficial sustenta que la hipótesis es plausible para inspeccionar. La causa interna del error sigue indeterminada. La propuesta y el primer rechazo quedan en `tmp/pr56-desarrollo-real-v2.json`. [Manual oficial](https://github.com/NovitSoftware/academia2026-tp/blob/d361e2d13c64fb1c76e83a1bad54b6003af4f58e/datos/documentos/manuales/MBP-4.md)

Las pruebas en rojo reprodujeron una inspección admitida por el reviewer determinista sin comprobante B1 o con un comprobante de otra señal, una contradicción que desaparecía al recortar la sección citada y una exclusión explícita «no aplica a PIA-3» que no bloqueaba la herencia de alcance. Los controles ahora vinculan la tarea con la misma evidencia corroborada, entregan al reviewer la sección citada completa disponible y bloquean la herencia ante una exclusión textual. Se conservaron los cambios de raíz del P2 y se verificó que la inspección legítima llega al reviewer. Los casos F09 y F10 existentes conservan su comportamiento.

### Evidencia adversarial

Las pruebas con dobles comprueban el paso de una inspección justificada, el rechazo de las inspecciones sin corroboración pertinente y la conservación de la contradicción en el mensaje del reviewer. Citas fabricadas, obsoletas y de otro equipo, reparación sin respaldo, tarea ajena y material incompatible quedan bloqueados antes de contactar al modelo. Los dobles prueban el contrato y la ruta de control. [Pruebas](../tests/test_diagnostico_llm.py) · [Aplicabilidad](../tests/test_rag_retrieval.py)

Volví a comprobar las capturas de desarrollo con la regla final. De 12 resoluciones, dos quedaron verificadas e incluidas, nueve indeterminadas quedaron incluidas y una indeterminada se omitió por presupuesto. Las dos verificadas fueron `MBP-4 §6.8` y `MBP-4 §6.3`. La sección completa y la fila del equipo respaldan la aplicabilidad de esos extractos. La etapa semántica aún debe juzgar la conclusión que cada candidato les atribuye.

El contraste real fijó `revision-breve.v4`, el mismo artefacto Qwen, una CPU, un hilo, un modelo residente, el mismo snapshot y dos propuestas I-VIB. Ambas superaron la capa determinista. La primera conservó la hipótesis de acople desalineado y la segunda afirmó que la vibración había desaparecido y el acople carecía de calor, en conflicto con B1 y el apartado citado. El criterio exigía un favorable para la primera y un desfavorable para la segunda, dentro de los mismos 35 s y con salida válida. Ambas agotaron el plazo (**35,016 s** y **35,000 s**). El runner registró 556 y 569 tokens de entrada y tardó 26,25 y 27,30 s en procesar aproximadamente el 99 % del prompt. El ensayo produjo cero veredictos semánticos utilizables. El descarte por plazo se mantuvo. Se detuvo el ajuste y se conservó la reserva intacta.

El runner auditable y sus entradas y salidas permanecen en `tmp/`, fuera del índice Git. Para reproducir la comparación con el Ollama aislado ya caliente y el puente de loopback activo, usar el snapshot `pr56-desarrollo-v2.json`, el informe `pr56-desarrollo-real-v2.json` y una ruta nueva de salida para el runner.

```powershell
.\.venv\Scripts\python.exe -B tmp/pr56-auditar-revisor.py tmp/pr56-auditoria-revisores-repeticion.jsonl
```

### Requisitos pendientes y recomendación

El PR queda disponible para revisión técnica independiente. El cierre funcional E2-06 y D2 requieren demostrar un reviewer semántico reproducible con positivos y negativos dentro del presupuesto, y luego evaluar una reserva congelada. El perfil breve permanece optativo y experimental, limitado a inspección o espera sobre una evidencia B1 de un equipo. El criterio de reparación, el routing general y las reservas durables conservan sus guardas. La presencia del 2b en la clase 8 acredita uso docente. La autorización académica para el artefacto y su configuración operativa sigue pendiente.

La integración con `ServicioOrdenes` requiere una identidad autenticada del sistema, un plan y catálogo verificados y los hechos operativos vigentes que correspondan a la tarea. Para intervención con parada hacen falta continuidad y disponibilidad de reserva por el intervalo técnico. Para materiales hacen falta inventario y precio del almacén, y el dominio debe acreditar ejecutor, riesgos y liberación. D2 requiere una evaluación de extremo a extremo con el simulador y la rúbrica, una única orden por revisión ante reintentos y caída, trazas que vinculen B1 y plan y tiempos comprobados hasta la publicación autorizada. La acreditación y publicación operativa continúan bloqueadas en esta auditoría. [Dominio y persistencia](SPEC_PERSISTENCIA_ORDENES.md) · [Rúbrica](https://github.com/NovitSoftware/academia2026-tp/blob/d361e2d13c64fb1c76e83a1bad54b6003af4f58e/correccion/rubrica.yaml)

### Validación técnica

Las pruebas focalizadas obtuvieron **140 aprobadas y 25 omitidas**. La única regresión consolidada de esta auditoría obtuvo **1.297 aprobadas, 107 omitidas y cero fallos** con el corpus oficial. Pasaron Ruff, Bandit, Gitleaks sobre historial y cambios locales, `pip check`, `pip-audit`, Compose estático y `git diff --check`. El proyecto editable y `planta-contrato` quedaron fuera de la cobertura de avisos de PyPI. Se conserva la evidencia previa de las integraciones aisladas de PostgreSQL. Ollama y PostgreSQL de laboratorio quedaron detenidos y la planta operativa siguió en marcha.

### Archivos del próximo commit

Lista exacta para usar en PowerShell cuando exista autorización humana. Se excluyen `tmp/`, `data_runtime/`, pesos, bases, credenciales y salidas experimentales.

```powershell
git add -- `
  docs/SPEC_DIAGNOSTICO_LLM.md docs/SPEC_RAG_RETRIEVAL.md docs/TRAZABILIDAD_ENTREGA2.md docs/VALIDACION_LLM_LOCAL.md `
  scripts/evaluar_llm_diagnostico.py scripts/medir_ollama_diagnostico.py `
  src/sistema/context_builder.py src/sistema/contexto_diagnostico.py `
  src/sistema/ordenes/diagnostico.py src/sistema/ordenes/diagnostico_modelos.py `
  src/sistema/ordenes/diagnostico_ollama.py src/sistema/ordenes/diagnostico_prompt.py src/sistema/ordenes/laboratorio.py `
  src/sistema/rag_corpus.py src/sistema/rag_retrieval.py `
  tests/test_diagnostico_llm.py tests/test_rag_retrieval.py
git diff --cached --check
git diff --cached --name-status
git commit -m 'fix(ordenes): fortalecer el grounding y la revisión de inspecciones'
```
