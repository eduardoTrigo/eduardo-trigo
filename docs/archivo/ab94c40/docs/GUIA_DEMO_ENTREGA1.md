# Guía de demostración · Entrega 1

Usar una planta de demostración con proyecto, redes y volúmenes propios. La presentación puede combinar una recorrida en vivo con la evidencia de los escenarios oficiales. Reservar las capturas crudas y las claves del corrector para el laboratorio.

## 1. Arranque y verificación

1. Preparar los cuatro archivos de `small` en el host, desde el repositorio del agente, antes de iniciar Docker Compose.

   - **Primera instalación.** Ejecutar `python scripts/preparar_modelos_stt.py --descargar` para preparar los archivos faltantes y verificar su SHA-256.
   - **Pesos ya preparados.** Ejecutar `python scripts/preparar_modelos_stt.py` sin `--descargar` para verificar su integridad.

   Si los pesos están fuera de `data_runtime/modelos_stt`, configurar `PIA3_STT_MODELOS_DIR` con el directorio padre. Si se usa `--destino` en el script, configurar la misma ruta en `PIA3_STT_MODELOS_DIR` para Compose. Docker Compose monta los pesos en solo lectura y el agente funciona offline.

2. Preparar `.env` a partir de `.env.example` y configurar contraseñas distintas para los roles PostgreSQL administrativo y de aplicación. En una base existente, aplicar las migraciones que falten. [Instalación y migraciones](../README.md#postgresql-16-con-pgvector)
3. Levantar la planta desde su directorio con `docker compose up -d`. Desde el repositorio del agente, ejecutar lo siguiente.

```bash
docker compose config --quiet
docker compose up -d --build
docker compose ps
docker compose logs --tail 60 agente-planta
```

El agente debe anunciar el modelo preparado `small`, MQTT y la suscripción a recorridas. PostgreSQL debe alcanzar `healthy`. Con los puertos predeterminados, abrir el visor en `http://localhost:8080`, el plano en `http://localhost:8081` y el Swagger en `http://localhost:8100/docs`. MQTT publica en el puerto `1883` del host y PostgreSQL escucha en `postgres:5432` dentro de la red. Los puertos publicados del laboratorio de evaluación fueron distintos para coexistir con desarrollo.

## 2. Recorrida, tablet y seguridad

1. Abrir el simulador en `martes-tranquilo` y observar la nota de recorrida emitida. En el visor, seguir el borrador de la tablet y sus filas. El operador virtual confirma cuando coinciden con su lectura. Para una recorrida manual, usar la página de operador del TP y un audio de prueba.
2. En una nota que usa un nombre ambiguo como «la bomba», observar la pregunta de identificación. Seguir la respuesta y la nueva versión del borrador hasta la confirmación. Una pregunta por rango también puede pedir corregir la lectura. Cuando hay foto, seguir la referencia del parte y la evidencia de persistencia. [Parte por voz y fotos](SPEC_PARTE_VOZ.md)
3. En el laboratorio, seleccionar `fuga-sin-enlace` para observar una condición S1. Abrir el registro de eventos y la tablet y correlacionar la alerta y el aviso de radio por la nota. Comprobar que el latido refleja el enlace caído y que siguen funcionando las rutas locales de recorrida, tablet y seguridad. La tabla de cierre aporta tiempos de recepción y el resultado de E1–E3. [Evaluación final](EVALUACION_FINAL_ENTREGA1.md#diagnóstico)

Para mostrar la salida MQTT en un entorno autorizado de laboratorio, ejecutar desde la planta:

```bash
docker compose exec -T broker mosquitto_sub -h localhost -t 'sistema/estado' -t 'sistema/eventos' -t 'sistema/tablet'
```

El heartbeat llega aproximadamente cada 30 s. El campo de pendientes se refiere a transferencias externas. El despliegue estándar no configura un destino externo para demostrar acumulación y vaciado. [Continuidad operativa](SPEC_CONTINUIDAD_OPERATIVA.md)

## 3. Persistencia, herramientas y recuperación

**PostgreSQL y memoria.** Confirmar el estado de la base y consultar la memoria por el ID de una nota procesada en el laboratorio. La lectura muestra la revisión y el estado de sincronización. Usar la consulta del README para el documento completo si esa nota puede mostrarse. [Consulta de memoria](../README.md#migración-y-consulta-de-memoria-conversacional)

```bash
docker compose exec -T postgres sh -ec \
  'psql -X -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT extname, extversion FROM pg_extension;"'
```

**Tools y MCP.** Mostrar un equipo mediante `CatalogoToolsPlanta` y consultar el stock de referencia. Iniciar `python -m sistema.mcp_server` desde un cliente MCP stdio, listar las dos herramientas y llamar `consultar_equipos` o `consultar_stock`. El cliente ejecuta el módulo como subproceso. [Consultas](../README.md#tools-de-consulta-de-planta) · [Ejemplo de cliente y configuración MCP](SPEC_MCP.md)

**Retrieval y contexto.** Preparar el corpus del commit oficial, ejecutar la ingesta FTS en PostgreSQL y establecer `PIA3_RAG_CORPUS_ID` con la identidad que devuelve. Consultar `buscar_manuales` y enseñar una cita, su revisión, vigencia y ámbito. Mostrar cómo el Context Builder conserva la nota actual, las fuentes y los límites sin copiar texto operativo al informe. La demo usa FTS. Los resultados de coseno y RRF están disponibles como evidencia de laboratorio. [Ingesta](SPEC_RAG_INDEXACION.md#operación) · [Consulta](SPEC_RAG_RETRIEVAL.md#operación-y-fallos) · [Context Builder](SPEC_CONTEXT_BUILDER.md)

## 4. Evidencia y cierre

En GitHub, abrir **Actions → PIA-3 CI**, elegir la ejecución del PR o de `main` y mostrar los tres checks. Abrir JUnit y los informes saneados del artifact mientras estén dentro de la retención. Para presentar la nota oficial y los límites de su alcance, usar el resumen de evaluación. [GitHub Actions](https://github.com/eduardoTrigo/eduardo-trigo-Novit2026/actions) · [Controles](DEVSECOPS.md) · [Evaluación final](EVALUACION_FINAL_ENTREGA1.md)

Detener solo los servicios del proyecto de demostración con `docker compose stop`. Mantener intactos los volúmenes de desarrollo. El corrector se reproduce en un laboratorio separado porque reinicia los volúmenes de su alumno entre escenarios.
