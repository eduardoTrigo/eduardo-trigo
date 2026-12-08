# Decisiones vigentes y aclaraciones académicas

Registro de realineación aprobado por el alumno el 7/12/2026. Las decisiones anteriores se conservan históricamente; no se renumeran ni se presentan como nuevos requisitos. Fuentes: enunciado §4–6, anexos E1–E4, contrato y rúbrica oficiales, clases y demos de Novit. Ante conflicto, aclaración posterior docente modifica solo su alcance expreso.

| ID | Decisión vigente | Motivo / límite |
|---|---|---|
| EA-001 | Inferencia exclusivamente local. | Jonathan Velázquez, 4/12/2026: «No hay lista cerrada al final, la idea es que trabajen con modelos locales únicamente». Sustituye lista cerrada y nube para inferencia; no elimina visión, sincronización, routing o medición. Captura privada custodiada por alumno. |
| RB-01 | Conservar cinco servicios propios, Python, LangChain, Pydantic, PostgreSQL/pgvector, MQTT, MCP, Docker; SQLite local existente. | Requisitos y base funcional; no migración general a LangGraph/OpenSpec ni stack de métricas obligatorio. |
| RB-02 | Qwen3.5 2B Q8_0 histórico inicialmente; Whisper small INT8; BGE-M3 para indexación/evaluación. | Anexo 2 pide LLM de E1. Sustituir solo por evidencia y decisión documentada; EA-001 no confirma específicamente esa sustitución. No se exige autorización académica individual sin nueva evidencia. |
| RB-03 | FTS rápido para diagnóstico; semántica/híbrido si beneficio y presupuesto. | Mantener indexación pgvector, metadatos, recall y vigencia. No presentar FTS como búsqueda vectorial. |
| RB-04 | Reviewer efectivo de citas, vigencia y materiales en código; revisión semántica selectiva cuando aporta valor. | Anexo 2 no obliga un segundo LLM para todo caso. El cambio de puertas actuales es trabajo R02, no realizado por esta documentación. No aprobar reparación sin evidencia. |
| RB-05 | Visión local; veto estructural y abstención conservados. | Ensayos Qwen visual negativos. Presupuesto 15 s interno revisable; alerta <30 s real sí exigida. Alternativa solo con hipótesis y evidencia. |
| RB-06 | Autoridad de dominio, stock, reserva, ejecutor, roles, contrato y revalidación conservados. | Datos faltantes no se inventan. No rebajar seguridad para subir nota. |
| RB-07 | Sincronización externa propuesta: receptor autorizado sin inferencia, transferencias por proxy. | E3; pendiente diseño/implementación. No contar cola LAN como transferencia externa ni falsear `pendientes_sincronizar`. |
| RB-08 | Simplificar docs y revisiones; pruebas focalizadas, regresión/CI antes de merge relevante y cierre. | Reducir consumo. Mantener evaluación separada, revisión crítica, versiones de modelos/prompts y autorización de operaciones destructivas. |
| RB-09 | Tags independientes; preservar E1. | Releases por entrega con evidencia, no por cantidad de tests. |

## Ambigüedades no resueltas
- Continuidad exacta del LLM E1 al cambiar modelo; justificar cualquier cambio y registrar riesgo.
- Cómo demostrar sincronización con inferencia toda local: receptor de operadora propuesto, no requisito de proveedor específico.
- Fuentes de stock, asignación de ejecutor, horas/ventanas y autorizaciones: catálogo y API no acreditan todos los hechos comerciales; usar fuentes legítimas y decisiones humanas autenticadas.
- G2/G3 requieren demostración manual; corrector no simula todos los roles. F09 puede requerir otro TAG; documentar discrepancia con D2 si existe.

## Referencias
[Contrato](https://github.com/NovitSoftware/academia2026-tp/blob/main/docs/contrato.md) · [Rúbrica](https://github.com/NovitSoftware/academia2026-tp/blob/main/correccion/rubrica.yaml) · [Clases](https://github.com/NovitSoftware/academia2026-ejemplos) · [Histórico EA-001](https://github.com/eduardoTrigo/eduardo-trigo/blob/ab94c409a4126b6f4839892026f50baef096c701/docs/ACLARACIONES_ACADEMICAS.md).
