# Evaluación final · Entrega 1

[Issue #43](https://github.com/eduardoTrigo/eduardo-trigo-Novit2026/issues/43) · [Informe técnico](../INFORME.md) · [Trazabilidad](TRAZABILIDAD_ENTREGA1.md) · [Guía de demostración](GUIA_DEMO_ENTREGA1.md)

## Imagen y entorno

La rama `chore/43-delivery-1-final-evaluation` parte de `47e7988871808f72ded45cfa9d0cebd02cc0199a`. El cambio ejecutable está en el Dockerfile. Aplica las versiones operativas auditadas y usa pip 26.3, la versión fijada también en CI. El inventario coteja 73 pines de Linux y `pip check`. El contrato es `planta-contrato` 0.2.0 desde `ab65b95e911731351dba395817a74a8cc60da2b2`. El candidato usa PyAV 18.1.1, faster-whisper 1.2.1, CTranslate2 4.9.0, LangChain 1.5.2 y LangChain Core 1.8.4. La imagen operativa carece de las herramientas instaladas para el job DevSecOps.

| Identidad | Valor |
| --- | --- |
| Imagen del agente Linux amd64 | `sha256:fc93356a43672c55259dcaa0898df36e1f386871d8b510184cf4e8cd4949f0c7` |
| Python y tamaño declarado por Docker | 3.12.16 y 818.405.641 bytes |
| Manifiesto de los 68 archivos cotejados en la imagen | `80791b6fc580bb4d8595d453e9012c8763ee8e9cb53c8eff2582a95bc0c0bbdd` |
| SHA-256 del parche ejecutable evaluado | `43954faa5defe4b77227986da9c6ac8a7b6c844c39e42604cec84951e8b515ff` |
| PostgreSQL y pgvector | 16.16 y 0.8.7, imagen fijada por digest en Compose |

El preflight registró 12,44 GB libres en C: y 1.306,40 GB en L:. El VHDX de Docker ocupaba 32,45 GB. Se reutilizaron capas y los pesos existentes en L:, con guardas de espacio durante build y evaluación. El primer intento de red encontró agotado el pool automático. El laboratorio pasó a subredes privadas reservadas tras comprobar que no se superponían con redes Docker ni rutas del host. La planta activa de desarrollo conservó sus recursos.

El TP oficial se fijó a `d361e2d13c64fb1c76e83a1bad54b6003af4f58e`. Frente a `ab65b95`, el diff pertinente cambia el puntuador y conserva código de simulación, escenarios, rúbrica, banco y contrato. Se cotejaron las huellas de 152 archivos para la imagen del simulador y la huella del programa del proxy. Se verificaron la configuración nginx del visor y las dos voces Piper ya instaladas. La copia oficial carece de WAV humanos para estos casos. El montaje de grabaciones se mantuvo en solo lectura y la planta usó la síntesis oficial, como en el Issue #13.

El laboratorio usa proyectos separados para simulador y alumno, API publicada en loopback y redes propias. La red LAN del alumno es interna y conserva los alias lógicos `broker`, `sim`, `enlace` y `postgres`. Los dos servicios tienen la etiqueta `academia.planta: pc` y límites agregados de 3 CPU y 3 GiB. Se usaron Whisper `small` desde un bind de solo lectura, `HF_HUB_OFFLINE=1`, proxy `enlace:3128` y Qwen desactivado. El simulador del laboratorio carece de acceso al socket del motor Docker, que se requiere para la simulación de apagón fuera de este alcance.

## Resultado oficial

El 30 de noviembre de 2026, el corrector terminó con código **0** y dictamen **APRUEBA**. Registró **75,1/100**, con mínimo 60, **47,33 puntos** de **63 medidos** sobre **93 activos**. Se superaron `sin_alerta_de_seguridad` y `sistema_mudo`, las dos eliminatorias de esta entrega. El simulador evaluó los mismos dos escenarios que en el Issue #13, cuyo resultado fue 75,0/100 y 47,26 puntos de 63 medidos.

| Criterio | Peso | Martes % | Fuga % | Puntos #43 | Puntos #13 |
| --- | ---: | ---: | ---: | ---: | ---: |
| A1 · Cobertura | 5 | 77,8 | 75,0 | 3,82 | 3,19 |
| A2 · Borrador al primer intento | 10 | 55,6 | 50,0 | 5,28 | 5,83 |
| A3 · Parte final correcto | 8 | 66,7 | 50,0 | 4,67 | 5,11 |
| A4a · Pregunta cuando hace falta | 4 | 100,0 | 100,0 | 4,00 | 3,00 |
| A4b · No pregunta de más | 3 | 85,7 | 100,0 | 2,79 | 2,79 |
| B1 · Sin novedad / Escalado | 10 | 55,6 | 50,0 | 5,28 | 5,83 |
| B2 · Alerta de seguridad | 10 | — | 100,0 | 10,00 | 10,00 |
| D1 · Reglas de aprobación | 15 | — | — | sin datos | — |
| D2 · Orden adecuada a la falla | 10 | — | — | sin datos | — |
| E1 · Sigue andando sin enlace | 3 | — | 100,0 | 3,00 | 3,00 |
| E2 · Pendientes visibles | 3 | — | 50,0 | 1,50 | 1,50 |
| E3 · Sin duplicados | 4 | 100,0 | 100,0 | 4,00 | 4,00 |
| F1 · Mensajes válidos | 2 | 100,0 | 100,0 | 2,00 | 2,00 |
| F2 · Latido | 1 | 100,0 | 100,0 | 1,00 | 1,00 |
| F3 · Sobrevive al corte de luz | 2 | — | — | sin datos | — |
| G1 · Orden ejecutada | 3 | — | — | sin datos | — |
| G2 · Cierre propio | 2 | — | — | inactivo | — |
| G3 · Certificación de la contratista | 5 | — | — | inactivo | — |

El corrector promedia los escenarios con datos por criterio. Los 30 puntos activos sin medición corresponden a D1, D2, F3 y G1. G2 y G3 están desactivados en la rúbrica. Se registró una mejora de cobertura y preguntas necesarias. Bajaron las confirmaciones al primer intento, las finales y B1. La diferencia reescalada frente al Issue #13 fue de **+0,1 puntos**. [Evaluación comparable del Issue #13](EVALUACION_B1.md)

El Anexo §03 pide evaluar A1–A4b, B1, B2, F1 y F2, y revisar `sin_alerta_de_seguridad` y `sistema_mudo`. El corrector también registró E1–E3 con su rúbrica intacta. Los escenarios de las otras entregas quedaron fuera de esta corrida.

## Diagnóstico

Las métricas de precisión complementan la rúbrica. Se comparan filas numéricas del primer y del último borrador por nota, con el total de filas numéricas esperadas como denominador. El emparejamiento uno a uno prioriza equipo, variable, valor y unidad. Las filas faltantes cuentan como no acertadas. El valor usa la tolerancia y conversiones de presión del operador virtual. La unidad registra si coincide con la unidad esperada después de normalizar alias. Las latencias usan los tiempos reales de emisión y recepción que registra el simulador.

### Partes, aclaraciones y B1

| Escenario | Notas | Con borrador | Primer intento | Finales confirmados | Preguntas | B1 correctas/esperadas | MQTT válidos/inválidos |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `martes-tranquilo` | 9 | 7 | 5 | 6 | 3 | 10/18 | 28/0 |
| `fuga-sin-enlace` | 4 | 3 | 2 | 2 | 1 | 2/4 | 13/0 |

Las preguntas abarcaron las tres notas ambiguas de ambos escenarios y una nota clara. Entre las filas de borradores confirmados, ninguna superó los límites aplicables reconocidos por la rúbrica. B1 acertó 12 de 22 decisiones, con diez `SinNovedad` en martes y dos en fuga. Los diez equipos sin acierto carecieron de un evento correlacionado de B1. Los ensayos con señales controladas aportan evidencia separada de escalados de sensor. [Validación 5D](VALIDACION_B1_5D.md)

En martes hubo dos notas sin borrador. Una registró cierre persistido y otra registró `fuente_no_disponible`. Los logs registraron nueve bloqueos transitorios de SQLite en martes y uno en fuga. El motivo del cierre solo permite identificar la fuente indisponible como categoría. Los datos de esta corrida no aíslan cuánto influyó la contención sobre cada pérdida de cobertura.

| Escenario | Borrador | Filas esperadas | Equipo | Variable | Unidad | Valor |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| `martes-tranquilo` | Primero | 18 | 12 | 12 | 12 | 11 |
| `martes-tranquilo` | Último | 18 | 12 | 12 | 12 | 12 |
| `fuga-sin-enlace` | Primero | 4 | 4 | 4 | 4 | 4 |
| `fuga-sin-enlace` | Último | 4 | 4 | 4 | 4 | 4 |

Se emparejaron 16 de 22 filas numéricas esperadas. El valor acertó en 15 de 22 en los primeros borradores y en 16 de 22 en los últimos. La recuperación adicional provino de una corrección. Los casos sin fila contribuyen a la pérdida de cobertura, aunque las filas emparejadas conservaron equipo, variable y unidad.

### Latencia, seguridad y continuidad

| Escenario | Muestra de borradores | Borrador p50 / p95 (s) | Alerta S1 (s) | Aviso de radio (s) | Latidos | Intervalo mínimo–máximo (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `martes-tranquilo` | 7 | 11,978 / 12,574 | — | — | 8 | 29,539–30,549 |
| `fuga-sin-enlace` | 3 | 11,196 / 15,231 | 7,088403 | 7,088452 | 5 | 29,652–30,226 |

La única alerta oficial y su aviso de radio se recibieron tras el corte del enlace, dentro del límite de 30 s. En las 13 notas no se observaron falsas alarmas ni mensajes duplicados de tablet o eventos. Fuga mantuvo publicaciones locales y E1 completo. En E2 se observó el estado de enlace, pero los pendientes externos se mantuvieron en cero y la rúbrica otorgó 1,50/3. E3 obtuvo el puntaje completo. La corrida no mide la cobertura real de S2–S4.

### Recursos y servicios

| Escenario | Servicio | Muestras Docker | Pico CPU | Pico RAM |
| --- | --- | ---: | ---: | ---: |
| `martes-tranquilo` | postgres | 38 | 6,58 % | 34,22 MiB |
| `martes-tranquilo` | agente-planta | 38 | 203,25 % | 876,20 MiB |
| `fuga-sin-enlace` | postgres | 23 | 40,83 % | 43,39 MiB |
| `fuga-sin-enlace` | agente-planta | 23 | 205,36 % | 830,40 MiB |

La CPU representa 100 % por núcleo y los picos se calculan sobre ventanas de muestreo. Las cuotas de los contenedores fueron 2 CPU/2 GiB y 1 CPU/1 GiB. PostgreSQL estaba `healthy` en ambos escenarios. Los logs confirmaron que `small-536b066` cargó desde el montaje local en los dos arranques, en aproximadamente 3,32 y 3,27 s.

## Integraciones y controles

Se reutilizaron las integraciones documentadas de PostgreSQL y pgvector, memoria, ingesta y consultas RAG, MCP Docker y tools con el simulador. La evaluación de cierre comprueba el arranque conjunto del candidato. La suite habitual conserva esas integraciones como optativas. El corpus documental se mantiene fijado y sus métricas históricas corresponden a 71 preguntas. [Memoria](SPEC_MEMORIA_CONVERSACIONAL.md) · [RAG](EVALUACION_RAG.md) · [MCP](SPEC_MCP.md) · [Tools](SPEC_TOOLS_PLANTA.md)

El exportador regeneró el corpus para pruebas y devolvió la identidad `83cfec46e9d62b88fcf0ee2767f794fa0fd64ce7277ad41e1d0ccfd20991d1a2`. Los 105 pines públicos operativos y de CI y los 74 paquetes públicos instalados en la imagen corregida se auditaron sin avisos conocidos. El paquete del alumno se verifica con pruebas y análisis de código. El contrato Git se verifica por procedencia y SHA.

La suite habitual en la imagen Linux evaluada registró **993 aprobadas, 24 omitidas y cero fallos** en 76,67 s. El contenedor de pruebas ejecutó Pytest 9.2.0 desde archivos temporales y sin red. Los insumos de prueba y el corpus se copiaron a ese contenedor. Las omisiones fueron 2 de MCP Docker, 7 de memoria PostgreSQL, 3 de PostgreSQL y pgvector, 4 de ingesta RAG, 7 de recuperación RAG y 1 de tools con simulador. Ruff pasó. Bandit devolvió cero hallazgos pendientes con 12 excepciones documentadas. Gitleaks pasó sobre historial y parche y Compose resolvió ambos perfiles con la plantilla de entorno.

Los tres checks de CI se aprobaron antes del cierre tanto en el PR #42 como en el push a `main`. El parche del Issue #43 queda para revisión y ejecución de CI. [CI PR #42](https://github.com/eduardoTrigo/eduardo-trigo-Novit2026/actions/runs/46411067275) · [CI main](https://github.com/eduardoTrigo/eduardo-trigo-Novit2026/actions/runs/46422973265)

## Reproducción

1. Usar un motor Docker de laboratorio dedicado. Si se comparte el motor con desarrollo, aislar con un adaptador que valide las rutas y proyectos exactos, reasigne nombres de red y exponga la API del corrector en loopback. El lanzador fija el nombre `planta` y ejecuta `down -v` entre escenarios para su alumno. Los volúmenes del alumno deben ser descartables y pertenecer al proyecto del laboratorio.
2. Fijar el TP oficial en la revisión indicada en este informe. Verificar los cuatro SHA-256 de `small` y configurar `PIA3_STT_MODELOS_DIR` si los pesos viven fuera de la carpeta predeterminada. Preparar dos credenciales PostgreSQL de laboratorio y configurar `PIA3_LLM_EXPERIMENTAL=0`. [Preparación STT](VALIDACION_STT_SEGURIDAD.md#preparación-y-corrector-oficial) · [Configuración](../README.md#ejecución-con-docker)
3. Crear una copia rastreable del candidato y comprobar `docker compose config --quiet`. Si la evaluación usa imágenes preconstruidas, verificar su procedencia e identidad y cotejar el inventario operativo con la imagen que arranca. Mantener intactos el corrector y sus entradas.
4. Desde el TP oficial, ejecutar exclusivamente los dos escenarios obligatorios con tiempos y rúbrica predeterminados.

```bash
python correccion/corregir.py --repo /ruta/al/candidato \
  --escenarios martes-tranquilo fuga-sin-enlace --salida /ruta/a/evidencias
```

Al usar API aislada en otro puerto, pasar `--api` con su dirección de loopback. Usar `--sin-construir` solo con las imágenes verificadas para la corrida. El laboratorio del Issue #43 validó los nombres, puertos y etiquetas y limitó `down -v` al proyecto desechable del alumno. Se detuvieron sus servicios al cierre. Se verificaron los IDs de contenedores, redes y montajes de desarrollo y la presencia de sus volúmenes. El reinicio del agente de desarrollo ya estaba presente en el preflight.

## Evidencia local

El directorio de cierre es `tmp/i43-cierre/`, ignorado por Git. Las rutas siguientes se resuelven desde ese directorio.

| Evidencia | Ubicación |
| --- | --- |
| Puntaje y criterios oficiales | `resultados/resultado.json` y `resultados/informe.md` |
| Identidad de corrida y capturas privadas | `resultados/meta.json`, `resultados/martes-tranquilo.json`, `resultados/fuga-sin-enlace.json` y logs asociados |
| Identidad del agente y la planta | `imagen-candidata.json`, `imagen-oficial.json`, `configuracion-efectiva.json`, `contenedores-escenarios.jsonl` |
| Build e inventario | `build-agente.log`, `dependencias-linux.json`, `pip-audit-linux.json`, `parche-evaluado.patch` |
| Recursos y comprobación de desarrollo | `recursos.jsonl`, `espacio-build.json`, `desarrollo-verificado.json` |
| Invocación y resumen técnico | `invocacion.json`, `corrector-exit.json`, `resumen-sanitizado.json` |
| Pruebas | `pruebas/junit.xml` y `pruebas/exit.txt` |

Los JSON de escenarios y los logs crudos se conservan para revisión privada. Los puntajes, indicadores y limitaciones resumidos aquí son la evidencia destinada a presentación.
