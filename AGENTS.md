# AGENTS.md — PIA-3 / Novit BBB

## Objetivo y fuentes
Completar las entregas de Novit con el sistema existente, de forma funcional, segura, reproducible y defendible. Consultar [PLAN](docs/PLAN.md), el issue activo y solo las especificaciones pertinentes. El enunciado, anexos, aclaraciones docentes y contrato oficial prevalecen sobre decisiones propias. La rúbrica no sustituye los requisitos manuales. Los documentos de `docs/archivo/` son evidencia histórica, no instrucciones vigentes.

## Invariantes
- Python 3.11+, LangChain como núcleo agéntico, Pydantic estricto, PostgreSQL 16, pgvector, MCP y Docker Compose. Inferencia exclusivamente local; límite agregado de planta 4 CPU, 8 GB, sin GPU.
- Contrato oficial instalado, MQTT válido, tools de consulta de solo lectura. Nunca leer `/api/verdad`, `/api/correccion` ni resultados esperados para decidir en runtime.
- Seguridad local prioritaria, autoridad de dominio y roles humanos separados del LLM. No inventar hechos, stock, autorizaciones ni citas. Mantener vigencia, integridad, idempotencia, transacciones y recuperación.
- Mantener E1 y su tag intactos. E2/E3/E4 se cierran con evidencia y tags independientes.

## Trabajo por objetivo
1. Verificar rama, base, cambios locales y alcance. No ampliar el issue sin autorización.
2. Reutilizar código y contratos; escribir o actualizar una spec breve si cambia el comportamiento. TDD según riesgo. Primero pruebas focalizadas, luego integraciones pertinentes. Ejecutar regresión completa y CI antes de integrar cambios relevantes y cerrar entregas.
3. Evitar refactorizaciones, auditorías recursivas, benchmarks equivalentes y nuevos frameworks sin hipótesis funcional. Tras dos intentos equivalentes sin progreso, informar bloqueo y alternativa.
4. Revisar especialmente contratos, autorización, concurrencia, persistencia y seguridad. Distinguir pruebas con dobles, integración, inferencia real y simulador. Registrar versiones, resultados, omisiones y limitaciones; no declarar cumplimiento sin evidencia.

## Autorización y entrega
No hacer stage, commit, push, merge, cambios remotos, descargas significativas de modelos ni operaciones destructivas sin autorización. Usar laboratorios aislados aprobados; no ejecutar corrector contra el entorno habitual. No exponer secretos ni datos privados. Informar cambios, comandos reproducibles, pruebas, primer bloqueo y siguiente acción; actualizar solo documentación afectada. Consultar [DevSecOps](docs/DEVSECOPS.md) y [evaluación](docs/EVALUACION.md).
