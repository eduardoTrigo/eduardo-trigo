# Validación de continuidad operativa · Issue #33

Validación del 28 de noviembre de 2026 en la rama `feat/33-offline-heartbeat`, con base `ddd0bebeea6e7fc826ae97fa69b61e0653d207a7` y cambios locales. Las fuentes de requisitos fueron el apartado E del Enunciado, el Anexo Entrega 1 y el contrato, el simulador y la rúbrica de la referencia oficial `d361e2d`. [Issue #33](https://github.com/eduardoTrigo/eduardo-trigo-Novit2026/issues/33) · [Especificación](SPEC_CONTINUIDAD_OPERATIVA.md)

## Inspección y pruebas automatizadas

- El Dockerfile arranca `python -m sistema.security_integrated`. Ese punto de entrada y `sistema.main` entregan al mismo ciclo MQTT la captura del monitor. El ciclo conserva el contrato, tópicos, QoS e identidad y se detiene antes de cerrar MQTT.
- La versión de desarrollo usó Python 3.12.10 y `planta_contrato` 0.2.0. La primera ejecución de las pruebas nuevas falló al importar el módulo todavía ausente. La selección focalizada posterior pasó **129 casos** de sondeo, contrato, flujo de partes, publicaciones B1 y sensores, incluyendo timeout, respuesta inválida, vencimiento, conteo desconocido y ciclo de vida.
- La suite habitual con el corpus oficial local obtuvo **918 aprobadas, 23 omitidas y cero fallos** en 514,31 s. Las exclusiones habituales requirieron una imagen habilitada para MCP (2), un simulador para las tools (1), PostgreSQL con migraciones para memoria e infraestructura (10), o un entorno de ingesta y recuperación RAG con el corpus cargado (10).
- Inspección del flujo de datos. SQLite mantiene notas, partes y outboxes. Las tres outboxes entregan por MQTT a la LAN y la cola de revisiones entrega a PostgreSQL en la misma red. La lista de fuentes de sincronización externa está vacía.

## Entorno aislado

Se usó Docker 28.1.1 y Compose 2.35.1 con un proyecto separado, `pia3-issue33`, con broker, proxy y simulador oficiales y una instancia de PostgreSQL con pgvector. Dos subredes privadas explícitas permitieron aislar el ensayo tras agotarse el grupo automático de Docker. Los puertos publicados del laboratorio se limitaron a loopback. El simulador carecía de acceso al socket de Docker. El agente conservó el comando de su imagen y leyó el código candidato desde un montaje de solo lectura. SQLite, PostgreSQL y medios utilizaron volúmenes nuevos. Se reutilizó únicamente la caché existente de Whisper en solo lectura con `HF_HUB_OFFLINE=1`.

El destino de sondeo `probe:9443` estaba en la red de control del proyecto, fuera de la LAN del agente. El ensayo actuó sobre el enlace mediante la API de control del simulador aislado y leyó publicaciones mediante `/api/registro` y un suscriptor MQTT. El agente usó el proxy de planta para todos los sondeos.

## Latidos del arranque habitual

El corte duró **60,497 s**. El suscriptor recibió los latidos con QoS 1 y el simulador validó los cuatro payloads. La identidad fue `Eduardo-Trigo` en todos los casos. El timestamp de la tabla es el campo UTC del payload.

| Fase | `ts` UTC | `enlace_ok` | `pendientes_sincronizar` |
| --- | --- | --- | --- |
| Antes | `2026-11-29T01:12:44.569572Z` | `true` | 0 |
| Durante | `2026-11-29T01:13:14.568072Z` | `false` | 0 |
| Durante | `2026-11-29T01:13:44.566178Z` | `false` | 0 |
| Después | `2026-11-29T01:14:14.564676Z` | `true` | 0 |

Los intervalos de emisión calculados por timestamp del payload fueron de **29,998 a 29,999 s**. En el registro del simulador fueron de **30,130 a 30,148 s**. La captura completa se conserva en `tmp/issue33/latidos-sin-dobles.json`.

## Pruebas con audio y alcance

Los primeros ensayos usaron WAV sintéticos con el STT real. El agente descargó y transcribió notas y descargó una foto durante el corte. Algunas muestras cambiaron términos determinantes para el extractor o las reglas. En una muestra S1, Whisper produjo «chobo de agua presión» y el detector dejó la nota sin alerta. Este resultado limita la evidencia sobre exactitud de STT con voz sintética.

El endpoint de notas en vivo genera IDs `VIVO-*`. El runtime del parte deriva deliberadamente esas notas a revisión manual. Para ejercer la confirmación por tablet se inyectaron notas MQTT de contrato oficial con IDs de recorrida de prueba y medios servidos por el simulador. La prueba dirigida mantuvo la descarga, la validación WAV y la inferencia local y entregó al pipeline transcripciones de referencia para las dos muestras. El ajuste se aplicó solo mediante un montaje del laboratorio.

## Continuidad, persistencia y recuperación

| Verificación durante el corte | Resultado |
| --- | --- |
| Parte ordinario | `NOTA-I33-1795917127688993400` produjo un borrador válido para B-103 parada en reserva. La confirmación de tablet dejó el parte confirmado y B1 publicó `SinNovedad` para B-103. El JPEG quedó registrado por hash en SQLite con 676 bytes. |
| Condición insegura | `NOTA-I33-1795917127733958000` generó `AlertaSeguridad` S2 y aviso de tablet con instrucción de radio. El simulador validó ambos mensajes. Desde la recepción de la nota por el observador MQTT hasta el registro del simulador transcurrieron 5,261 s para la alerta y 5,261 s para el aviso. |
| Memoria con enlace caído | El parte confirmado alcanzó la revisión 7 en SQLite y PostgreSQL. Con PostgreSQL detenido, una tercera nota obtuvo borrador y conservó la revisión local 4 con revisión sincronizada 0. Tras reiniciar PostgreSQL, ambas bases convergieron en la revisión 4 mientras el enlace seguía caído. |
| Contador y latidos | Los dos latidos de corte declararon `false` y cero transferencias externas. Tras reabrir el enlace se observó `true` y cero. La revisión pendiente de PostgreSQL correspondió a trabajo local. |

Tras restablecer el enlace, el agente terminó de forma controlada con `SIGTERM` y retomó la misma base al reiniciar. SQLite devolvió `integrity_check=ok`. Conservó tres notas con un intento cada una, una fila para la respuesta y cinco publicaciones en estado `enviado`. Al reenviar las tres notas y la respuesta, el registro conservó los mismos cinco IDs sin publicaciones adicionales. El protocolo QoS 1 conserva la posibilidad de retransmitir el mismo ID si un reinicio interrumpe la confirmación local posterior al ACK.

## Alcance de los resultados

- **F2** verificado con el arranque habitual y el proxy oficial. **OFF-1 y E1** verificados en el flujo dirigido con transcripciones de referencia. Los mensajes válidos y la alerta S2 aportan evidencia local a F1 y B2.
- **E2** parcial. El contador representa la ausencia de transferencias externas en este despliegue. La acumulación y posterior entrega requieren un destino externo operativo.
- **E3** corroborado para el replay y las notas del ensayo. La calificación oficial, las eliminatorias EL-1 y EL-2 con la imagen candidata, la voz de campo y el arranque sin una caché de modelos quedan para verificaciones posteriores.

El procedimiento y los registros locales están en `tmp/issue33/`. `validar.py` contiene el ensayo, `compose.yaml` y `compose-controlado.yaml` definen el laboratorio, `latidos-sin-dobles.json` guarda el ciclo habitual, `evidencia.json` guarda el ciclo dirigido y `agente-primer-ciclo.log` registra el cierre controlado. Al finalizar, el agente, el simulador, PostgreSQL y el broker del laboratorio salieron con código 0. El proxy y el destino de prueba agotaron el plazo de parada de Docker y salieron con código 137. Se conservaron los volúmenes y la planta de desarrollo siguió activa.
