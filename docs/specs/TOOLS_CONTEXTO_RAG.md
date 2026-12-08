# Spec — tools, contexto, MCP y RAG

Fuentes: enunciado C/§4, anexos E1/E2, contrato y clases 2–4. Componentes `plant_tools`, `plant_tool_models`, `plant_tool_http`, `mcp_server`, `context_builder`, `contexto_diagnostico*`, `rag_*`.

## Tools y autoridad
Consultas de equipos, historian, historial de órdenes, inventario, stock, materiales, catálogo y manuales: solo lectura, Pydantic estricto (`extra="forbid"`), errores tipados, timeout y reintentos acotados. API oficial para equipos/límites/tendencias, catálogo oficial para materiales/tareas, fuentes operativas para saldo y ejecutor; RAG no reemplaza estos hechos. MCP stdio `python -m sistema.mcp_server` expone consultas, sin tools de aprobación.

## Context Engineering
Construir contexto tipado por tarea, incidente, equipo y revisión. Separar instrucciones de datos no confiables (voz, manuales, historial, fotos). Seleccionar parte confirmado, evidencia B1, historial y tendencias relevantes, citas y hechos autorizados. Conservar corte temporal, calidad, cobertura, procedencia, vigencia y motivos de faltantes. No mezclar referencias futuras o ajenas. Compactar priorizando evidencia útil; no truncar silenciosamente datos necesarios para una decisión. Registrar presupuesto y abstención.

La presentación operativa del diagnóstico general usa hasta tres extractos elegibles y conserva las referencias B1, el historial disponible, las contradicciones y las faltas de fuente. El checkpoint conserva el contexto completo validado para el caso. El límite de entrada y los plazos del perfil siguen vigentes cuando la evidencia acotada supera el presupuesto.

## Ingesta y retrieval
- PostgreSQL 16/pgvector, migración 003; corpus oficial versionado, chunks con fabricante, equipo, documento, sección, cita y vigencia. Conservar revisiones históricas, excluir Rev. C vencida y secciones ajenas (TX-250/500, FC-24/96, PIA-1/2). Códigos de fabricante a F01–F10 según MBP-4 §6.
- BGE-M3 F16 1024 dimensiones acreditado en laboratorio (701 vectores). FTS operativo actual; coseno y RRF medidos, no acreditar su activación por mera presencia de índice. Selección según evidencia y presupuesto; verificar citas exactas, aplicabilidad y contenido. Cada conclusión referencia evidencia y sección real.
- Evaluación oficial 71 preguntas `evaluacion/retrieval.json` contra BM25 (hit@5 0,85, recall@5 0,66); registrar Rev. C antes de D, latencias, métricas. [EVALUACION](../EVALUACION.md) conserva resultados existentes. No ajustar runtime usando `/api/verdad`.

## Aceptación
Tests de tool/MCP, esquema, errores, aislamiento, recuperación de citas vigentes, corpus oficial, indexación pgvector y calidad por método. Reutilizar evaluación #67; activar vectorial cuando aporte valor y no comprometa seguridad. Referencias detalladas: [indexación histórica](https://github.com/eduardoTrigo/eduardo-trigo/blob/ab94c409a4126b6f4839892026f50baef096c701/docs/SPEC_RAG_INDEXACION.md), [retrieval histórico](https://github.com/eduardoTrigo/eduardo-trigo/blob/ab94c409a4126b6f4839892026f50baef096c701/docs/SPEC_RAG_RETRIEVAL.md).
