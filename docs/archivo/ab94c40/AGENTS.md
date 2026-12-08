# Instrucciones para trabajar en PIA-3

## Antes de editar

1. Mantener un solo Issue activo y trabajar en su rama. Verificar `git status`, base y archivos afectados. Si hay una discrepancia o cambios locales relacionados, informar antes de editar y preservar lo existente.
2. Leer el [plan vigente](docs/PLAN_ENTREGA2.md), el Issue, las especificaciones y los consumidores reales. Reconstruir el recorrido desde el entrypoint hasta la persistencia y los efectos antes de alterar un contrato.
3. Usar el Enunciado, el Anexo y las [aclaraciones docentes](docs/ACLARACIONES_ACADEMICAS.md) para el alcance. El contrato oficial fija mensajes y tópicos. La rúbrica define medición y eliminatorias. Las demos ilustran alternativas. Registrar ambigüedades, evidencia y decisiones propias.

## Al implementar

- Aplicar Spec-Driven Development. Acordar los contratos, autoridad, invariantes y aceptación verificable y reflejarlos en la especificación vigente. Reutilizar los módulos y mantener el cambio acotado.
- Toda inferencia se ejecuta localmente dentro de 4 CPU y 8 GB, sin GPU. Identificar artefacto, revisión y cuantización y medir por tarea con el [protocolo](docs/PROTOCOLO_MODELOS_LOCALES.md). Dimensionar los presupuestos internos según los plazos del consumidor y los resultados observados. Solicitar autorización humana para instalar dependencias, descargar pesos o activar laboratorios y proveedores experimentales.
- Mantener `/api/verdad` y `/api/correccion` fuera del runtime. Distinguir revisión técnica, decisión y liberación. Conservar hechos faltantes como incertidumbres y usar las fuentes autorizadas existentes. Separar seguridad local, inferencia y autoridad de dominio. Preservar la compatibilidad con `planta_contrato`.
- Aplicar TDD a comportamientos y regresiones reproducibles. Probar casos negativos, vigencia, revisiones, concurrencia, idempotencia y recuperación cuando apliquen. Usar pruebas focalizadas y habilitar integraciones explícitamente en laboratorios aislados.
- Cotejar evaluadores con el runtime en entradas, contratos, validadores, rutas, presupuestos y efectos. Registrar las salidas del modelo y las contingencias por separado.

## Antes de entregar

- Revisar el diff, las referencias, la coherencia y el alcance. Ejecutar `git diff --check` y los [controles DevSecOps](docs/DEVSECOPS.md) pertinentes. Con código Python, ejecutar las pruebas focalizadas y Ruff. Para documentación, validar sus fuentes y referencias.
- Antes del commit de un Issue funcional, ejecutar sobre el diff final la regresión completa con el corpus oficial, las integraciones pertinentes y `pip-audit` con las condiciones de CI. Registrar los resultados, las omisiones y las diferencias del entorno.
- Someter el diff a revisión independiente antes del commit. Informar archivos, resultados, omisiones y riesgos. Distinguir inspección, dobles, laboratorio y simulador. Preservar artefactos históricos y evidencia privada. Está prohibido falsear resultados o declarar cumplimiento sin evidencia.
- Obtener autorización humana antes de stage, commit, push, merge, cambios en GitHub, eliminación de datos o uso del corrector. Verificar aislamiento, rutas y volúmenes antes de cualquier operación que pueda afectar datos de planta.
