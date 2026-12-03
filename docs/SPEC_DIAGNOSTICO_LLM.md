# Diagnóstico fundamentado y reviewer · E2-06

El cursor durable recibe escalados B1, fija la revisión de evidencia y ensambla el contexto E2-05. El analista propone un diagnóstico estructurado. El reviewer valida la procedencia por código y luego contrasta el significado en una llamada separada. El workflow decide la ruta y `ServicioOrdenes` conserva las transiciones, la acreditación y la autoridad de dominio. El modo experimental usa contexto real de laboratorio y queda bloqueado en acreditación, aun con un reviewer favorable. S1–S4 se resuelve por el circuito de seguridad de Entrega 1. [Workflow](SPEC_WORKFLOW_ORDENES.md) · [Arquitectura](ARQUITECTURA.md)

## Entrada y salida

Las instrucciones confiables viajan en el rol de sistema. El rol de usuario transporta la salida de `ResultadoContexto.serializar_contexto()`, corroboraciones tipadas y, cuando procede, el motivo de corrección o la propuesta que se revisa. El contexto conserva secciones separadas para el incidente, B1, historian, antecedentes, documentos, reglas y omisiones. Los textos de entrada se tratan como datos. La auditoría de retrieval queda en el checkpoint.

El contrato pide equipo observado, raíz candidata opcional, hasta tres causas ordenadas, seis referencias B1 y cuatro citas por causa, contradicciones, hasta cinco faltantes, respaldo cualitativo, ruta, plan opcional y motivo. Identidad de órdenes, liberación, reservas, disponibilidad, costos autorizados, daño visual y aprobación siguen en contratos ajenos al modelo. La traza contiene identidad de artefacto y versión, etapa, revisión de instrucciones, SHA-256 de las instrucciones y el esquema, duración y contadores disponibles. [Contratos](../src/sistema/ordenes/diagnostico_modelos.py) · [Composición](../src/sistema/ordenes/diagnostico.py)

## Review y routing

1. Identidad, corte temporal y alcance se comprueban contra el caso durable. Las referencias del diagnóstico deben corresponder a revisiones actuales seleccionadas. Una cita requiere extracto presente, corpus y sección correctos, revisión vigente, aplicabilidad confirmada para el equipo y huella de contenido coincidente. La reparación exige una causa principal respaldada y el mismo equipo, tareas, materiales, unidades y cantidades que el catálogo. Se verifican compatibilidad y cantidades técnicas con Decimal. La disponibilidad, las reservas y la autorización siguen en el dominio.
2. El reviewer semántico recibe el contexto y la propuesta válidos con instrucciones propias. Verifica que los extractos respalden el significado, considera contradicciones y faltantes y evalúa la relación entre la causa y el plan. Su respuesta es favorable, desfavorable o incierta. Compartir el artefacto permite errores correlacionados. La separación de llamadas y responsabilidades carece de independencia estadística.
3. F09 requiere raíz en el alcance y corroboración de ese equipo. F10 exige corroboración de las mediciones de sensor seleccionadas, cobertura de las referencias, ausencia de anomalías coexistentes y un reviewer favorable. La frontera de corroboración queda ligada al incidente, equipo, revisión y SHA-256 B1. En laboratorio se inyectan corroboraciones de F09/F10 mediante fixtures en pruebas. El contexto E2-05 conserva su guarda de hallazgos acreditados.
4. Una observación B1 de vibración, caudal o presión de descarga permite considerar I-VIB o I-VAL sobre una bomba compatible. Una inspección exige corroboración, catálogo y reviewer. Si faltan esos elementos, el caso espera evidencia. Una revisión desfavorable o incierta ofrece una única corrección por revisión de evidencia. El fingerprint ignora las variaciones de las trazas.

## Plazos y recuperación

| Recurso | Cuota del modo experimental |
| --- | ---: |
| Contexto y pasos de persistencia del workflow | 3 s por paso |
| Diagnóstico / corrección / reviewer | 60 / 45 / 35 s |
| Caso completo | 180 s activos, 32 pasos y hasta tres intentos por nodo |
| Entrada por llamada / acumulada | 6.800 / 27.200 tokens |
| Salida por diagnóstico o corrección / por reviewer / acumulada | 320 / 112 / 864 tokens |

El Context Builder conserva su tope aproximado de 4.200 tokens. El adaptador añade instrucciones y esquema a su estimación, reserva espacio de salida y verifica los recuentos disponibles dentro de la ventana 8.192. La reserva de tiempo y tokens precede a HTTP y se conserva ante caída o mediciones incompletas. Las respuestas tardías se descartan. La siguiente revisión de evidencia conserva el consumo y reanuda desde el inbox. Si el tamaño del checkpoint impide continuar, el incidente se bloquea y el inbox conserva todas sus revisiones. [Adaptador](../src/sistema/ordenes/diagnostico_ollama.py) · [Ensayo y reproducción](VALIDACION_LLM_LOCAL.md#evaluación-experimental-de-diagnóstico-e2-06)

El laboratorio exige SQLite de ensayo, PostgreSQL `pia3_i55_*` en loopback con rol operativo, un fixture HTTP y Ollama explícito por loopback. Se habilita con `python -m sistema.security_integrated --laboratorio-ordenes --sqlite <ruta> --planta-fixture scripts/datos/planta_contexto_diagnostico.json --ollama-experimental http://127.0.0.1:<puerto>`. Puede ejecutarse con ambos servicios solo si caben en las cuotas acumuladas. El evaluador por fases usa snapshots de ensayo para separar los servicios.

Los ejemplos de clase 5 aportan la separación entre routing, agente y reviewer. Los módulos 3.1 a 3.4 de durabilidad aportan estado de ejecución, correlation ID, checkpoints y plazos de reintento. El ejemplo de control de clase 6 sitúa la acreditación en código. [Clase 5](https://github.com/NovitSoftware/academia2026-ejemplos/tree/main/Clase%205) · [Clase 6](https://github.com/NovitSoftware/academia2026-ejemplos/tree/main/Clase%206) · [Entrega oficial fijada](https://github.com/NovitSoftware/academia2026-tp/tree/d361e2d13c64fb1c76e83a1bad54b6003af4f58e)
