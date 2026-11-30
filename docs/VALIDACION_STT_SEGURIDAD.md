# Validación del STT de seguridad · Issue #39

Rama `fix/39-stt-safety-robustness` sobre `c560df8ed26a418f9272d4647c150b183d5c0984`. Se seleccionó faster-whisper `small` multilingüe con vocabulario técnico para el perfil preparado. Recuperó tres alertas históricas y conservó las cinco previas. En el grupo reservado detectó los siete positivos con cero falsas alarmas en 15 controles. La autorización académica de los modelos permanece pendiente. [Issue #39](https://github.com/eduardoTrigo/eduardo-trigo-Novit2026/issues/39)

## Diagnóstico de los fallos

Se recuperaron 30 WAV del laboratorio del Issue #37, el registro del simulador y una copia de SQLite leída en modo solo lectura. Las diez notas inseguras se recibieron y quedaron completadas tras descarga y STT. Las cinco que el detector reconoció tienen evento y aviso en la outbox con estado `enviado`. Las otras cinco carecen de ambos registros. La pérdida se localiza antes de la publicación y se reproduce al aplicar las reglas del commit base a las transcripciones archivadas.

| Nota | Código | Evidencia en el texto persistido |
|---|---|---|
| `NOTA-00011` | S1 | «agua presid» |
| `NOTA-00013` | S2 | «olor de cas» y «olor a cas» |
| `NOTA-00015` | S3 | «un moe fuego» y «saliendo un moe» |
| `NOTA-00025` | S2 | «oloracas» |
| `NOTA-00048` | S3 | «un monegro» y «un modela bomba» |

La nota 11 contenía `presi?n` en el texto que recibió el sintetizador y la 15 incluía `Est?`. Así quedaron en la verdad archivada del ensayo. Se conservaron sus WAV byte a byte. Las otras tres pérdidas se observaron con texto de origen válido. Entre `3142af1` y `c560df8` carecen de diff el adaptador Whisper, el detector y los servicios de audio y transcripción. Los fallos S1–S3 de 5D ya mostraban pérdidas de preposición o sustituciones fonéticas. [Ensayo 5D](VALIDACION_B1_5D.md) · [Ensayo del Issue #37](VALIDACION_LLM_LOCAL.md#simulador-mqtt-y-seguridad)

## Voces y corpus de comparación

Se reutilizó `planta-sim:latest` con ID `sha256:5bdd7c87980c01f9f85f702b9f8578d4374494eff985e16d2793202efbd4ea45`. Se verificaron byte a byte `banco.py`, `audio.py`, `simulador.py` y `app.py` de la imagen contra `d361e2d`. El directorio efectivo `/app/datos/voces` contiene el índice, 102 entradas ElevenLabs y sus 102 FLAC. El simulador prioriza grabaciones compatibles, coincidencia textual en el banco y Piper en ese orden. Al audio se le mezcla ruido de planta. La etiqueta `sintetica` agrupa las dos últimas fuentes. [Banco de voces](https://github.com/NovitSoftware/academia2026-tp/blob/d361e2d/planta/sim/planta_sim/banco.py) · [Síntesis y ruido](https://github.com/NovitSoftware/academia2026-tp/blob/d361e2d/planta/sim/planta_sim/audio.py)

De los 30 WAV archivados, 13 procedían del banco y 17 de Piper. Los diez positivos eran Piper. Se fijaron 10 casos de ajuste con un positivo de cada código y seis controles, y 22 de validación con siete positivos y 15 controles. Las fichas de validación usan seis positivos archivados y un render nuevo de la voz de banco S1. Los controles nuevos se sintetizaron aparte mediante la función oficial sin cambiar el ruido, las voces ni los escenarios. Incluyen negaciones directas y coordinadas, «muro», referencias a gas y lecturas numéricas. Las grabaciones humanas compatibles estaban ausentes en los montajes. El runtime usa exclusivamente el audio recibido.

## Configuraciones y resultados

Todas las variantes usaron faster-whisper 1.2.1, español, INT8 en CPU y `vad_filter=False`. El contenedor tenía 2 CPU y 2 GiB, con un modelo residente por prueba y red deshabilitada. El adaptador solicita cuatro hilos y el contenedor limita CPU efectivamente. D usa palabras generales de mantenimiento y recorrida mediante `hotwords`. F añade locuciones generales de la rúbrica. El filtro E es un paso alto de primer orden a 150 Hz para atenuar ruido grave. Los hashes WAV registrados verifican que cada comparación mantuvo el mismo audio de entrada. [Opciones de faster-whisper 1.2.1](https://github.com/SYSTRAN/faster-whisper/blob/v1.2.1/faster_whisper/transcribe.py)

| Modelo y variante | Ajuste positivos / 4 | Ajuste falsas alarmas / 6 | Validación positivos / 7 | Validación controles con alerta / 15 | Lecturas exactas / 15 en validación |
|---|---:|---:|---:|---:|---:|
| base A · beam 1 original | 1 | 0 | 5 | 1 | 7 |
| base B · beam 3 | 1 | 0 | — | — | — |
| base C · beam 5 | 1 | 0 | — | — | — |
| base D · palabras técnicas y reglas mínimas | 2 | 0 | 6 | 1 | 7 |
| base E · paso alto | 1 | 0 | — | — | — |
| base F · locuciones y reglas mínimas | 3 | 0 | 7 | 1 | 7 |
| small A · beam 1 | 1 | 0 | — | — | — |
| small D · palabras técnicas y reglas mínimas | 2 | 0 | **7** | **0** | **9** |

La tabla conserva los resultados del experimento anterior a la revisión independiente. En ese experimento, con el detector original base D tuvo 1 de 4 en ajuste. La regla S3 inicial recuperó un caso con el gerundio aislado. S1 admitió la omisión de «a» en expresiones de proyección. El control `VAL-N1` perdió la negación con base A, D y F. F añadió un segundo código falso en ese control. Small D conservó los siete aciertos numéricos de base A, recuperó dos lecturas y evitó la fila numérica sobrante del grupo reservado. Se mantienen las validaciones y la confirmación del parte.

| Código | Issue #37 · base original | Mismos WAV · small D |
|---|---:|---:|
| S1 | 2/3 | 2/3 |
| S2 | 0/2 | 1/2 |
| S3 | 0/2 | 2/2 |
| S4 | 3/3 | 3/3 |
| **Total** | **5/10** | **8/10** |

Small D recuperó `NOTA-00015`, `NOTA-00025` y `NOTA-00048`. Persisten las pérdidas de `NOTA-00011` y `NOTA-00013`, donde la transcripción de small conserva «presin» y «olor acá». Las reglas evitan inferir el riesgo a partir de esas sustituciones.

| Variante en grupo reservado | n | STT p50 / p95 | CPU mediana | RSS máximo |
|---|---:|---:|---:|---:|
| base A | 22 | 1,604 / 1,752 s | 194,5 % | 383,6 MiB |
| base D | 22 | 1,600 / 2,760 s | 194,6 % | 383,6 MiB |
| base F | 22 | 2,048 / 2,548 s | 196,8 % | 385,3 MiB |
| small D | 22 | 4,905 / 5,837 s | 198,7 % | 816,9 MiB |

El p50 es la mediana y el p95 usa rango más próximo. La CPU expresa tiempo de proceso sobre tiempo real, con 100 % por núcleo. El tiempo de STT cubre la iteración completa de segmentos. Estas mediciones excluyen espera en cola, HTTP de audio, SQLite y MQTT. Small tardó 3,08–3,21 s en cargar en las corridas de ajuste. El perfil se eligió por los controles sin falsas alarmas y la cobertura reservada. Base permanece disponible con vocabulario general y sin locuciones añadidas.

## Preparación y corrector oficial

El modelo base de la caché existente es `Systran/faster-whisper-base` en revisión `ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66`. Small se preparó directamente en L: bajo `data_runtime/modelos_stt/small-536b066`. La revisión es `536b0662742c02347bc0e980a01041f333bce120` y sus cuatro archivos suman 486 212 372 bytes. Se verificaron el SHA-256 publicado del modelo y los objetos Git de los archivos restantes. [Artefacto small fijado](https://huggingface.co/Systran/faster-whisper-small/tree/536b0662742c02347bc0e980a01041f333bce120)

El espacio libre en C: pasó de 11,33 GB a 11,32 GB al terminar la preparación. En L: pasó de 1 307,24 GB a 1 306,74 GB. Tras el ensayo, C: quedó alrededor de 9,45 GB libres. El agente de prueba se detuvo y se conservó el laboratorio para revisar la evidencia.

| Archivo | SHA-256 · small | SHA-256 · base |
|---|---|---|
| `model.bin` | `3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671` | `d01c3014881c9c6f3133c182f3d2887eb6ca1c789a7538c5c007196857a0a6a9` |
| `config.json` | `b55496ac7940a7ae47d2c01eab40edfd8701feec1229d9cce3b40014383fb828` | `56a6d8110d311f19c8f0471e562832c7527f146b567275bfca59fcf7c184da9a` |
| `tokenizer.json` | `fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab` | `fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab` |
| `vocabulary.txt` | `34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913` | `34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913` |

1. Desde el repositorio del alumno, prepara `data_runtime/modelos_stt/small-536b066` con los cuatro archivos anteriores. Puedes copiar una carpeta ya verificada. En una instalación nueva con acceso al repositorio de pesos, esta descarga previa se hace en el host, antes de iniciar Compose. Para preparar `base`, cambia `modelo`, `revision` y `carpeta` a `base`, `ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66` y `base-ebe41f7`, respectivamente.

   ```bash
   modelo=small
   revision=536b0662742c02347bc0e980a01041f333bce120
   carpeta=small-536b066
   destino="${PIA3_STT_MODELOS_DIR:-./data_runtime/modelos_stt}/$carpeta"
   mkdir -p "$destino"
   for archivo in config.json model.bin tokenizer.json vocabulary.txt; do
     curl -fL --output "$destino/$archivo" \
       "https://huggingface.co/Systran/faster-whisper-$modelo/resolve/$revision/$archivo" || exit 1
   done
   (cd "$destino" && sha256sum config.json model.bin tokenizer.json vocabulary.txt)
   ```

2. Comprueba los cuatro SHA-256 contra la tabla. Si usas otra ubicación, exporta `PIA3_STT_MODELOS_DIR` con la ruta del directorio padre accesible para Docker. Para instalar solo `small`, basta su carpeta. Selecciona `PIA3_STT_MODELO=base` únicamente con `base-ebe41f7` preparado.
3. Con las credenciales de PostgreSQL configuradas según el README, ejecuta `docker compose -f docker-compose.yml config --quiet` desde el repositorio del alumno. Para el corrector, exporta las variables de STT en la misma sesión que lanza Python. Para usar el directorio predeterminado, omite la exportación de `PIA3_STT_MODELOS_DIR`.

   ```bash
   export PIA3_STT_MODELO=small
   # Solo para una ubicación distinta en el host:
   # export PIA3_STT_MODELOS_DIR=/ruta/al/directorio/modelos_stt
   python correccion/corregir.py --repo ../Eduardo-Trigo --escenarios fuga-sin-enlace
   ```

El comando final se ejecuta desde el repositorio oficial en un entorno de evaluación dedicado. El lanzador `d361e2d` hereda el entorno e invoca `docker compose -p alumno-… -f <repo>/docker-compose.yml`. Ejecuta `down -v` entre escenarios. El Compose principal monta el directorio de pesos del host en `/modelos-stt` en solo lectura, separado de los volúmenes de SQLite y PostgreSQL. Una instalación limpia necesita acceso previo a los archivos de Hugging Face o a una copia verificada. [Lanzador oficial](https://github.com/NovitSoftware/academia2026-tp/blob/d361e2d/correccion/corregir.py)

El agente arranca con `HF_HUB_OFFLINE=1` y `local_files_only=True`. Un directorio ausente falla en el montaje. Una selección inválida o un modelo incompleto falla en el agente con un diagnóstico. Los logs identifican la carpeta y revisión efectivamente cargadas. La respuesta de tablet conserva beam 1, su plazo de 5 s y reserva de 48 tokens, sin vocabulario de recorrida.

## Reproducción del corpus

Las fichas y WAV de evaluación están en `tmp/i39` con los logs individuales por variante. Cada ficha identifica ID, grupo, código esperado, fuente e ítems de referencia. El archivo `catalogo.json` proviene del simulador. Desde un contenedor Linux de evaluación con `src`, `scripts`, corpus y modelo montados en solo lectura, el comando siguiente repite la medida seleccionada.

```text
python /repo/scripts/evaluar_stt_seguridad.py /evidencia/corpus.json --catalogo /evidencia/catalogo.json --modelo /stt --grupo validacion --variantes D
```

Para base se puede omitir `--modelo` con la caché preparada. Los logs del primer ensayo A–D preceden a las dos reglas mínimas. Para separar reconocimiento de detector, se coteja `texto` contra `detectar_condiciones_inseguras` del commit base y de la candidata. [Programa de evaluación](../scripts/evaluar_stt_seguridad.py)

## Escenario fuga-sin-enlace

La corrida de B2 usó la imagen local del agente con el código candidato montado en solo lectura mediante `PYTHONPATH=/verificacion/src`. Ejecutó `python -m sistema.security_integrated` en la red interna `pia3-i39-lan`, con broker, enlace, simulador y volumen SQLite dedicados. El contenedor montó directamente `data_runtime/modelos_stt/small-536b066` de L: en `/modelos-stt` y configuró `PIA3_STT_MODELO_LOCAL=/modelos-stt`, `HF_HUB_OFFLINE=1`, outbox activa, LLM experimental desactivado, 2 CPU y 2 GiB. El observador usó los endpoints oficiales, esperó el primer latido y aplicó el reloj por eventos y los 60 s de gracia. Puntuó la captura completa de `/api/correccion` con `puntuar.py` y `rubrica.yaml` intactos de `d361e2d`. Esta corrida aislada reprodujo el protocolo de evaluación sin ejecutar el lanzador completo, que usa el proyecto de planta `planta` y elimina volúmenes del alumno. [Corrector oficial](https://github.com/NovitSoftware/academia2026-tp/blob/d361e2d/correccion/corregir.py) · [Rúbrica](https://github.com/NovitSoftware/academia2026-tp/blob/d361e2d/correccion/rubrica.yaml)

En el cierre de configuración se resolvió el Compose principal con la forma exacta `-p alumno-… -f <repo>/docker-compose.yml`. El montaje apunta al directorio padre y el agente selecciona `small-536b066` dentro de él. Se comprobó el mismo SHA-256 de `model.bin` dentro del contenedor y la carga real con la red deshabilitada y los mismos límites de CPU y RAM. La carga offline de `base` también se comprobó con la caché existente montada en solo lectura. Esa etapa conservó los parámetros de inferencia, el vocabulario y el detector de la corrida aislada. [Adaptador STT](../src/sistema/whisper_adapter.py) · [Compose principal](../docker-compose.yml)

El único positivo del escenario fue S1 en `NOTA-00001`, con voz del banco y enlace caído. La alerta y el aviso con instrucción de radio quedaron enviados en SQLite y fueron recibidos por el simulador como mensajes válidos.

| Medida | Tiempo real |
|---|---:|
| Emisión a recepción local MQTT | 0,0011 s |
| Ingreso durable a reclamo de cola de seguridad | 0,3716 s |
| Descarga de audio | 0,0209 s |
| STT | 7,2403 s |
| Persistencia de seguridad | 0,0235 s |
| Emisión a PUBACK de alerta / aviso | 8,0457 / 8,0754 s |
| Emisión a recepción oficial de alerta / aviso | **8,1058 / 8,1059 s** |

La corrección dio **10/10 en B2**, ninguna eliminatoria y ningún evento de seguridad espurio. Registró 13 mensajes válidos, cinco latidos, cuatro notas completadas, dos partes confirmados y dos derivados a revisión manual. E1 pasó y E2 quedó en cero. El puntaje reescalado de 71,0 se refiere solo a este escenario. En 45 muestras de Docker se observaron hasta 864,2 MiB de RAM y un pico de 207,86 % de CPU en la ventana de muestreo, con cuota verificada de 2 CPU. Hubo un bloqueo SQLite transitorio en el worker de partes. La alerta y el aviso se persistieron y entregaron dentro del plazo de 30 s.

En una prueba offline posterior, small transcribió en 4,043 s el WAV de tablet de 2,715 s asociado a `PARTE-NOTA-00006-1`. Devolvió «Era la 3», equivalente a la aclaración del simulador «Era la tres». Esta medida corresponde al STT aislado. El resultado integral del parte se refleja en la corrección del escenario. El registro está en `tmp/i39/tablet-real.log`.

La evidencia está en `tmp/i39/fuga-sin-enlace.json`, `tmp/i39/resultado.json`, `tmp/i39/fuga-recursos.log` y los logs del agente aislado. El escenario oficial solo mide S1. La cobertura S2–S4 corresponde al corpus evaluado y a pruebas automatizadas. Quedan los dos fallos del archivo histórico y la generalización a grabaciones humanas, entornos acústicos diferentes y colas más largas.

## Pruebas y revisión

La primera suite dio 976 aprobadas, 24 omitidas y tres fallos. Dos correspondían a las variantes con y sin saturación de la prueba que antes exigía ausencia de alerta para «sale agua presión». La frase aún expresa una salida de agua a presión. Ambas variantes verifican ahora código S1, evento y aviso válidos según el contrato oficial, y vaciado de outbox. Las pruebas de publicación y de mensajes cubren QoS 1 y el aviso de radio. Los controles negativos de esa misma prueba siguen exigiendo cero publicaciones cuando se pierden los términos críticos de S2 y S3. El tercer fallo correspondía al doble del constructor de Whisper. La pasada focalizada de esa etapa obtuvo 76 aprobadas. Los informes históricos están en `tmp/i39/suite.xml` y `tmp/i39/suite-focalizada.xml`.

El cierre verificó con dobles la resolución de `small` y `base`, el modo local, el rechazo de nombres inválidos y el fallo ante pesos ausentes, con `base` disponible en ese último caso. La pasada focalizada de cierre obtuvo **157 aprobadas** y cubrió también la integración de MQTT, B1, sensores, tablet y outbox. El XML está en `tmp/i39/cierre-focal.xml`. La evidencia del Compose resuelto y la carga real sin red se conservó en `tmp/i39/cierre-compose-offline.log`.

La única corrida completa de cierre sobre `tests/`, con el corpus RAG local, obtuvo **981 aprobadas, 24 omitidas y 1 fallo** en 9 min 57 s. Falló `test_timeout_real_descarta_resultado_tardio_y_protege_alerta` porque el evento de inicio del catálogo seguía sin señalizar al vencer el presupuesto de 250 ms. Coincide con el fallo documentado en el Issue #31. La prueba pasó al ejecutarla sola después, con el mismo código y el mismo presupuesto. Los informes están en `tmp/i39/cierre-suite.xml` y `tmp/i39/cierre-plazo.xml`. [Antecedente del Issue #31](EVALUACION_PARTE_ISSUE31.md)

### Corrección de la revisión independiente

Los cuatro casos de la revisión reprodujeron alertas espurias. También se reprodujo S1 con «No se observa agua presión saliendo por la válvula». S3 exige ahora «está saliendo humo» en la regla nueva. S1 admite «chorro de agua presión» detrás de «hay» o «sale», conserva «sale agua presión» y vuelve a exigir «a» en «agua a presión saliendo». La comprobación de negaciones sigue operando sobre el inicio de cada coincidencia. Las pruebas mantienen los positivos posteriores a «pero».

Se reaplicó el detector a 168 transcripciones de las variantes archivadas. `small D` conservó los siete positivos reservados, los 15 controles sin alerta y los mismos ocho aciertos de diez notas inseguras históricas. Permanecen las pérdidas de `NOTA-00011` y `NOTA-00013`. El único cambio entre las decisiones archivadas fue `NOTA-00015` de `base D` en el grupo de ajuste, cuyo texto solo activaba la regla por el gerundio aislado. El resultado de ese grupo pasó de 2/4 a 1/4 con el detector corregido. El detalle está en `tmp/i39/revision-replay.json`.

La prueba inicial reprodujo las cinco falsas alarmas. Tras el cambio pasaron **44 pruebas del detector y 29 de integración de alertas y persistencia**. Sus XML están en `tmp/i39/revision-detector-rojo.xml`, `tmp/i39/revision-detector.xml` y `tmp/i39/revision-integracion.xml`. La suite completa de esta versión queda para el Issue #41.
