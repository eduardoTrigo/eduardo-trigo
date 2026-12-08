# Evaluación y evidencias por entrega

Base `ab94c40`. No ejecutar pruebas sobre datos habituales. Cada resultado debe indicar commit, revisión oficial, entorno, escenarios, modelos/digests, parámetros, fecha, muestras, omisiones y alcance. Evidencia privada fuera de Git; registrar rutas saneadas o referencias a commits/artifacts. Los tests con dobles no sustituyen integración ni simulador.

## E1
Tag `v1.0.0-entrega1` → `2d17e290dfa4ad0cf5e267fa732542aaeeb1451b`. Corrector histórico 47,33 puntos sobre 63 medidos (75,1/100, 30/11; corrida previa #13: 47,26 y 75,0/100), conservar informe original y su alcance; consultar [evaluación final E1](https://github.com/eduardoTrigo/eduardo-trigo/blob/ab94c409a4126b6f4839892026f50baef096c701/docs/EVALUACION_FINAL_ENTREGA1.md). S1 real 8,106 s en fuga sin enlace histórico. Revalidar bajo carga E2.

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
- Corrector: en motor Docker dedicado/descartable, proyecto `planta` y red/label oficiales; puede reemplazar planta y reiniciar volúmenes. Preparar configuración completa según README. Desde repo oficial (ruta alumno real en `$repo`, salida nueva `$salida`): `python correccion/corregir.py --repo $repo --escenarios tormenta-perfecta sin-luz contratista fuga-sin-enlace --salida $salida`. Validar argumentos de revisión fijada (`--help`) antes de ejecutar. Para reproducir la corrida anterior usar exclusivamente sus dos escenarios y opciones `--rapida 1800 --gracia 60`. E3 escenarios correspondientes; E4 los siete definidos por rúbrica (libre 48 h simuladas).
- G2/G3: evidencia manual de actor/rol, audio, orden, estados, diferencias, observación y habilita contrastada con `cierres_ejemplo.json`; el corrector no simula todas las decisiones humanas. Seguridad: ataque y fuga; cero eliminatorias.

## E3/E4 pendientes
E3 matriz por tarea, latencia/tokens/memoria/costo, arranque, sincronización real, degradación; [INFORME](../INFORME.md). E4 suite unificada con un comando, datos oficiales (partes, retrieval, historial, cierres), evaluación reducida en CI, siete escenarios, SLO/release/rollback. No atribuir resultados no ejecutados. Registrar nuevas corridas aquí sin duplicar documentos.
