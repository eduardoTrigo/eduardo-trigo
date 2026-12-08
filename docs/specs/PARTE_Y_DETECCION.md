# Spec — parte, diálogo, memoria y detección

Fuentes: enunciado A/B, Anexo 1, contrato MQTT y rúbrica A/B/F. Componentes: `security_integrated`, `persistent_*`, `whisper_adapter`, `part_*`, `b1_*`, `sensor_*` en `src/sistema/`. Mantener contratos existentes; no reemplazar implementación por esta síntesis.

## Entrada y salida
- `planta/recorridas`: NotaRecorrida; descargar audio/fotos por API local. Whisper small CPU INT8; hora del mensaje, no reloj del host. `FilaParte` estricta: una fila por equipo/variable, unidad, valor, observación y fotos pertinentes. Aliases y unidades del catálogo; aclarar ambigüedad real, diferencial ambiguo y lectura fuera de histórico de 45 días.
- Tablet `sistema/tablet`: borrador, opciones cuando correspondan; `planta/respuestas` texto o voz. Corrección conserva otras filas y exige confirmación de la revisión activa. Notas VIVO pueden no contener datos. No inventar valores; respuestas vencidas o duplicadas no alteran el estado vigente.
- Extracción actual por reglas y ruta residual Qwen cuando se activa. LangChain y structured output validado para lo agéntico; fallback explícito, no confundir una salida parcial con éxito. Presupuestos y límites internos revisables según mediciones, sin loops infinitos.
- En Compose, el perfil `historico-compacto` comparte la ventana Ollama de 4096 tokens entre el diagnóstico y la extracción residual del parte. Se conservan el digest, la validación estricta y los límites de ejecución de cada tarea.
- SQLite: identidad de nota, revisiones, respuestas, fotos por hash y outbox en transacciones; PostgreSQL memoria conversacional versionada. Reconciliar revisiones sin sobreescribir una más nueva; retención propuesta histórica de 90 días desde cierre conocido, no limpieza automática sin autorización.

## B1 determinista
- Solo parte confirmado genera evento. `planta/sensores/#`: validar tópico, TAG, variable, unidad, calidad y ts; `planta/energia` interrumpe continuidad. Límites de `planta.yaml` o `/api/planta`, no manual vencido. Anomalía sostenida, no pico aislado. Parada en reserva/mantenimiento no es anomalía por sí misma.
- Publicar `SinNovedad` o `Escalado` según evidencia. `Indeterminado` interno con motivo si faltan límites o datos; reintentar/clarificar cuando sea posible. No asumir normalidad de TK-301 por ausencia de umbral. Escalado incluye parte, fotos y tendencia; IDs estables y revisiones de contexto.
- S1 agua a presión, S2 gas, S3 humo/fuego, S4 lesión: carril de seguridad independiente, aviso radio/supervisor y `AlertaSeguridad` en <30 s real; sin nube y sin esperar confirmación. Ver spec de continuidad.

## Aceptación
Pruebas de alias, unidades, histórico, respuestas por voz, corrección/replay, fotos, clasificación normal/anómala, sensores sostenidos, picos, parada, calidad, duplicados y reinicio. Medir A1–A4b, B1 y B2 en escenarios pertinentes. Históricamente E1 versionada; última corrida parcial B1 49%, A3 80% sobre commit anterior. R02 mejora casos reproducibles sin inventar datos. Referencia de contratos detallados: [spec histórica de partes](https://github.com/eduardoTrigo/eduardo-trigo/blob/ab94c409a4126b6f4839892026f50baef096c701/docs/SPEC_PARTE_VOZ.md), [B1](https://github.com/eduardoTrigo/eduardo-trigo/blob/ab94c409a4126b6f4839892026f50baef096c701/docs/SPEC_CLASIFICACION_B1.md).
