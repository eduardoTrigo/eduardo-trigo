# DevSecOps y release

Fuente ejecutable: [workflow](../.github/workflows/devsecops.yml), [constraints runtime](../requirements/runtime-constraints.txt), [constraints CI](../requirements/ci-constraints.txt), [Dockerfile](../Dockerfile). CI actual cubre Gitleaks, configuración Compose, instalación, pip check, Ruff, Bandit, pip-audit, corpus, Pytest y artifacts saneados. No confundir CI exitosa con integración real.

## Trabajo local
Con `.venv` activa y dependencias preparadas. Para reinstalación consultar workflow/constraints vigentes; no alterar pins ni descargar sin necesidad. Python 3.12 en CI. Comandos focalizados:

```powershell
python -m pip check
python -m ruff check src scripts tests
python -m pytest -o pythonpath=tests tests/test_ordenes -q -rs
git diff --check
docker compose --env-file .env.example config --quiet
docker compose --env-file .env.example -f docker-compose.yml -f docker-compose.contingencia.yml config --quiet
docker compose --env-file .env.example -f docker-compose.yml -f docker-compose.modelos-volumen.yml config --quiet
```
Para regresión con corpus preparar paquete oficial mediante `python scripts/preparar_corpus_rag.py --help` (ruta nueva; revisar opciones de versión). Definir `PIA3_RAG_CORPUS` con ruta absoluta. `python -m pytest tests/ -q -rs --junitxml=tmp/pytest-local.xml`. Integraciones aisladas: flags `PIA3_POSTGRES_INTEGRATION`, `PIA3_RAG_INTEGRATION`, `PIA3_RETRIEVAL_INTEGRATION`, `PIA3_MCP_DOCKER_IMAGE`, `PIA3_TOOLS_INTEGRATION` según tests y servicios reales. Usar credenciales efímeras, redes/volúmenes dedicados y puertos no conflictivos. Ver [procedimiento histórico completo](https://github.com/eduardoTrigo/eduardo-trigo/blob/ab94c409a4126b6f4839892026f50baef096c701/docs/DEVSECOPS.md).

## Controles por riesgo
Tests focalizados y revisión de diff durante trabajo; Codex solo cuando un parche manual no resulte seguro. Regresión completa, controles CI e integraciones pertinentes antes de merge funcional y cierre de entrega. No repetir una regresión local ya ejecutada sobre el mismo código únicamente por cambios documentales. En sustituciones por componente verificar equivalencia, fallos, recuperación y rollback; no confundir una prueba con dobles con una prueba funcional. Revisar contratos, seguridad, persistencia, concurrencia y autorización especialmente. Nunca hacer públicos logs con secretos o datos privados. No omitir un fallo sin motivo, ni falsear métricas o usar verdades de evaluación en runtime.

## Release y rollback
Main protegido por PR y CI; revisar evidencias y requisitos antes de tag anotado y Release. Preservar `v1.0.0-entrega1`. E2/E3/E4 tags propuestos en PLAN. Identificar commit, configuración, versiones, datos/migraciones, resultados, limitaciones; rollback mediante checkout/imagen conocida en entorno aislado y restauración compatible de backup probado; no revertir esquema o volumen en producción sin plan. SLO propuesto E4: alerta <30 s reales (ya requisito E1), latido cada 30 s; otros objetivos definir con mediciones. Suite de evaluación reducida en CI, métricas y rollback reproducible aún pendientes E4.

## Limpieza
Inventariar consumidores/montajes y conservar evidencias, imágenes base, modelos, corpus, redes y volúmenes operativos. Contenedores/redes experimentales detenidos son candidatos, no autorizados automáticamente. No usar prune global ni borrar volúmenes. No modificar proyectos ajenos. Limpieza selectiva posterior con alcance aprobado.
