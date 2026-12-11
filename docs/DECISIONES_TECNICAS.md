# Decisiones vigentes y aclaraciones académicas

Registro de realineación aprobado por el alumno el 7/12/2026. Las decisiones anteriores se conservan históricamente; no se renumeran ni se presentan como nuevos requisitos. Fuentes: enunciado §4–6, anexos E1–E4, contrato y rúbrica oficiales, clases y demos de Novit. Ante conflicto, aclaración posterior docente modifica solo su alcance expreso.

| ID | Decisión vigente | Motivo / límite |
|---|---|---|
| EA-001 | Inferencia exclusivamente local. | Jonathan Velázquez, 4/12/2026: «No hay lista cerrada al final, la idea es que trabajen con modelos locales únicamente». Sustituye lista cerrada y nube para inferencia; no elimina visión, sincronización, routing o medición. Captura privada custodiada por alumno. |
| RB-01 | Conservar la base funcional: Python, LangChain, Pydantic, PostgreSQL/pgvector, MQTT, MCP y Docker Compose. Cinco servicios actuales; SQLite transitorio en los carriles existentes. | Decisión del alumno 9/12: migración selectiva por componente cuando se demuestre contención o pérdida, con pruebas de equivalencia y rollback; sin migración masiva ni nuevos frameworks. |
| RB-02 | Qwen3.5 2B Q8_0 histórico inicialmente; Whisper small INT8; BGE-M3 para indexación/evaluación. | Anexo 2 pide LLM de E1. Sustituir solo por evidencia y decisión documentada; EA-001 no confirma específicamente esa sustitución. No se exige autorización académica individual sin nueva evidencia. |
| RB-03 | FTS rápido para diagnóstico; semántica/híbrido si beneficio y presupuesto. | Mantener indexación pgvector, metadatos, recall y vigencia. No presentar FTS como búsqueda vectorial. |
| RB-04 | Reviewer efectivo de citas, vigencia y materiales en código; revisión semántica selectiva cuando aporta valor. | Anexo 2 no obliga un segundo LLM para todo caso. El cambio de puertas actuales es trabajo R02, no realizado por esta documentación. No aprobar reparación sin evidencia. |
| RB-05 | Visión local; veto estructural y abstención conservados. | Ensayos Qwen3.5 visual y Moondream negativos. Candidato autorizado por el alumno el 9/12: Qwen2.5-VL 3B Q4_K_M en Ollama, todavía no evaluado. Un modelo residente a la vez, cuotas 4 CPU/8 GB y cero GPU. Presupuesto visual interno revisable; alerta <30 s real sí exigida. Integrar solo con evidencia positiva. |
| RB-06 | Autoridad de dominio, stock, reserva, ejecutor, roles, contrato y revalidación conservados. | Datos faltantes no se inventan. No rebajar seguridad para subir nota. |
| RB-07 | Réplica externa de metadatos de alertas y eventos B1 por el proxy oficial, con SQLite persistente en ambos extremos. | El latido cuenta eventos sin acuse externo. E4-R01 abre el circuito del sincronizador tras tres fallos externos y espera 8 s monotónicos antes de probar con la primera fila pendiente. Un acuse válido cierra el circuito. SQLite y la validación de datos conservan el backoff local de 1–8 s. [Diseño y evidencia](EVALUACION.md#e4-r01--seguridad-y-confiabilidad). |
| RB-08 | Simplificar docs y revisiones; pruebas focalizadas, regresión/CI antes de merge relevante y cierre. | Reducir consumo. Mantener evaluación separada, revisión crítica, versiones de modelos/prompts y autorización de operaciones destructivas. |
| RB-09 | Tags independientes; preservar E1. | Releases por entrega con evidencia, no por cantidad de tests. |
| RB-10 | E4-R02 reutiliza los diarios JSONL tipados y la tabla `auditoria.paso` para trazas y métricas. | La nota y el incidente conservan sus identidades. El commit del inbox vincula evento, notas e incidente. La Central usa un diario propio sobre el volumen existente. La réplica y los percentiles se consultan fuera del procesamiento operativo. [E4-R02](EVALUACION.md#e4-r02--observabilidad). |

## Criterio operativo aprobado por el alumno (9/12/2026)
- Priorizar exclusivamente E2 hasta su cierre académico; mantener E3/E4 pendientes.
- Workflow fijo: ingreso validado, recuperación de evidencia, candidatos y faltantes; LangChain y el LLM local ordenan o cuestionan causas y pueden abstenerse. El reviewer comprueba citas, vigencia, aplicabilidad y materiales; Python construye la orden desde el catálogo y aplica las cinco reglas de aprobación, veto y roles. No reemplazar el análisis por respuestas prefijadas ni usar verdad del corrector.
- Conservar lo acreditado. Reparar o sustituir un componente aislado cuando el defecto se reproduzca; preferir parche manual, Codex solo si es necesario. Los cambios propuestos no constituyen acreditación.

## Ambigüedades no resueltas
- Continuidad exacta del LLM E1 al cambiar modelo; justificar cualquier cambio y registrar riesgo.
- Cómo demostrar sincronización con inferencia toda local: receptor de operadora propuesto, no requisito de proveedor específico.
- Fuentes de stock, asignación de ejecutor, horas/ventanas y autorizaciones: catálogo y API no acreditan todos los hechos comerciales; usar fuentes legítimas y decisiones humanas autenticadas.
- G2/G3 requieren demostración manual; corrector no simula todos los roles. F09 puede requerir otro TAG; documentar discrepancia con D2 si existe.

## Referencias
[Contrato](https://github.com/NovitSoftware/academia2026-tp/blob/main/docs/contrato.md) · [Rúbrica](https://github.com/NovitSoftware/academia2026-tp/blob/main/correccion/rubrica.yaml) · [Clases](https://github.com/NovitSoftware/academia2026-ejemplos) · [Histórico EA-001](https://github.com/eduardoTrigo/eduardo-trigo/blob/ab94c409a4126b6f4839892026f50baef096c701/docs/ACLARACIONES_ACADEMICAS.md).


### Consumo de materiales en cierre propio documentado (G2)

El saldo de apertura conserva su cantidad y procedencia originales. Al cerrar una orden propia con declaración conciliada, se liquidan las reservas de la revisión aprobada en la misma transacción del cierre. La fecha de liberación coincide con la revisión terminal Cerrada y distingue ese consumo de otras liberaciones. La existencia operativa es apertura menos consumo confirmado; la disponibilidad resta también las reservas activas. Un cierre histórico sin declaración no permite inferir consumo y conserva las reservas. No se modifica el tratamiento de contratistas, ni se cambia el esquema o los permisos de PostgreSQL. La recuperación de un cierre histórico exige la misma conciliación, bloqueo de orden y autorización explícita; no repite la transición.

## Evaluación y producción de E4

La evaluación reducida conserva la regresión de CI y publica JUnit saneado. La integral delega la puntuación al corrector de la revisión oficial fijada, exige repositorios limpios y valida el ID de la imagen y su etiqueta OCI. El resultado distingue errores de ejecución, nota insuficiente y eliminatorias. Las capturas oficiales se conservan como evidencia privada. Los hashes de los módulos con prompts se calculan desde el código instalado, con saltos de línea normalizados. Se conserva FTS como recuperación operativa, BGE-M3 como ensayo y visión deshabilitada.

La suma de cuotas Compose pasa de 4,10 a 4,00 CPU al asignar 0,30 CPU al worker de órdenes. El motor Ollama y el agente que procesa alertas conservan sus cuotas. El perfil completo fija 7.680 MiB en total y funciona sin GPU. El rendimiento con el simulador queda pendiente de medición. [Evaluación, SLO y operación](EVALUACION.md#e4-r03--evaluación-y-producción)
