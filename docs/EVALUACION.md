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
