# Persistencia de órdenes · E2-03

El Issue #49 incorpora almacenamiento y servicios que se invocan explícitamente. SQLite conserva la autoridad de Entrega 1 y su circuito de seguridad. PostgreSQL conserva el dominio de órdenes y el estado de ejecución. E2-04 conectará el escalado al flujo con dobles. [Issue #49](https://github.com/eduardoTrigo/eduardo-trigo/issues/49) · [Workflow](SPEC_WORKFLOW_ORDENES.md)

```mermaid
flowchart LR
    B1[SQLite B1] --> Relay[Traspaso por evento y revisión]
    Relay --> Inbox[Inbox e incidente]
    Inbox --> Orden[Orden y revisiones]
    subgraph PG[PostgreSQL 16]
        Inbox
        Checkpoint[Checkpoint de ejecución]
        subgraph TX[Transacción del servicio]
            Orden --> Comando[Resultado del comando]
            Orden --> Reservas[Reservas]
            Orden --> Outbox[Outbox ordenado]
        end
        Comando --> Checkpoint
    end
    Relay -. Acuse tras commit .-> B1
    Outbox --> Transporte[Transporte inyectado]
    Transporte -. Acuse o conciliación .-> Outbox
```

## Autoridad y datos

| Datos | Fuente y garantía |
| --- | --- |
| Escalado y contexto B1 | `TraspasoB1` lee `eventos_b1` y `outbox` de SQLite. La revisión 0 contiene el `EventoSistema`. Las posteriores contienen la última captura disponible de contexto, numerada a partir de `intentos_contexto`. Si el contexto cambia varias veces entre lecturas, SQLite puede conservar solo la última captura. El relay confirma por evento y revisión después del commit remoto. Si pierde la respuesta, reintenta. |
| Incidente y orden | El evento conserva su `correlation_id` en replay. El receptor puede asociar escalados a un mismo incidente acreditado. `orden`, `revision` y `comando` vinculan orden, incidente e historial por claves y revisión. La revisión contiene el dominio, snapshot, evaluación y costo exacto cuando se conoce. Un replay del borrador compara el snapshot antes de devolver el original. |
| Saldo operativo | `SaldoApertura` exige autorización y una fuente de inventario versionada y vigente. Se registra por código, almacén y unidad. El catálogo aporta referencia, requerimientos y precios. Una entrada de inventario suministrada a la evaluación no sustituye el saldo acreditado en la base. Automaticidad solo con saldo de yacimiento. La resolución humana con almacén central exige coordinación acreditada. |
| Bombas | `GET /api/estado` expone el reloj de planta y el estado observado de sus equipos. El adaptador debe acreditar por separado aptitud y disponibilidad para toda la intervención. El simulador no ofrece en esa lectura un saldo operativo ni un compromiso de disponibilidad futura. El servicio adquiere compromisos propios y aplica las reglas del PR #48, incluida la suma de horas oficiales. |
| Actores | `Autoridad` representa identidad, rol y acreditación construidos por un adaptador confiable. La autenticación y su frontera de acceso corresponden a E2-09. El servicio recibe `SolicitudComando` y construye `LiberacionEjecucion` tras verificar los recursos. Los datos de texto o del modelo carecen de ese acceso. |

El formato de persistencia 1 revalida modelos estrictos con `model_validate_json` al leer JSONB. El codec conserva decimales, enums, tuplas y fechas con su zona. Las comparaciones temporales del dominio usan UTC. PostgreSQL almacena cantidades e importes en `NUMERIC`, y ventanas e instantes en `TIMESTAMPTZ` y `tstzrange`. [Estado oficial](https://github.com/NovitSoftware/academia2026-tp/blob/d361e2d/planta/sim/planta_sim/simulador.py#L719) · [Política del dominio](SPEC_APROBACION_ORDENES.md) · [Rangos de PostgreSQL 16](https://www.postgresql.org/docs/16/rangetypes.html)

## Transacciones y recuperación

El servicio serializa por comando y orden. Si el ID ya existe, compara el SHA-256 de la solicitud canónica, que incluye identidad, revisión, acción, actor y evidencia. Una coincidencia devuelve el resultado original incluso tras un avance posterior. Otro contenido con ese ID o una revisión vencida en un comando nuevo produce un conflicto. La transición reevalúa con los hechos y recursos confirmables y persiste snapshot, revisión, reservas, comando y outbox en la misma transacción. Si una aprobación queda bloqueada, el registro del comando conserva la decisión y el motivo. Un bloqueo de aprobación que deje la orden como borrador puede pasar a revisión con un comando nuevo si el plan permite proyectar un `OrdenSistema` válido. [Servicio](../src/sistema/ordenes/servicio.py)

`OrdenTrabajo.evaluacion` conserva la evaluación del borrador o la que produjo la primera transición. Una aprobación incorpora `evaluacion_aprobacion`, ligada a la revisión de entrada, al instante del comando y al plan de la liberación. En una aprobación automática ambas evaluaciones representan la misma decisión. En una aprobación humana pueden diferir. La autoridad y el motivo del planificador quedan en el historial. El snapshot de la revisión aprobada conserva las entradas exactas de la reevaluación transaccional y el resultado del comando conserva esa misma decisión para replay.

| Estado | Origen de `ordenes.revision.costo_usd` |
| --- | --- |
| Borrador | Su propia evaluación. |
| PendienteAprobacion y Rechazada | La evaluación que originó la revisión humana. |
| Aprobada, Ejecutada, Observada, Cerrada y Certificada | La evaluación utilizada para autorizar la ejecución. La habilita conserva su monto contractual por separado. |

La columna `NUMERIC` se deriva de la decisión de la revisión. El repositorio detecta divergencias frente al documento recuperado. Un precio desconocido se conserva como `NULL` y bloquea una aprobación nueva. Un cambio solo de precio puede usar una revisión nueva de catálogo. Reutilizar la misma revisión con otros datos o cambiar la lista de bombas de una orden en curso se considera incompatible. [Agregado](../src/sistema/ordenes/estados.py) · [Repositorio](../src/sistema/ordenes/persistencia.py)

Los bloqueos transaccionales ordenados por almacén y código protegen el cálculo de stock libre. La base exige cantidades positivas y vincula cada reserva al saldo y la revisión que la adquirió. Si el plan detiene una bomba, el servicio compromete siempre el equipo intervenido. Para mantener la inyección al detener una bomba en marcha, compromete también el reemplazo acreditado. Las aprobaciones automática y humana exigen evidencia vigente y una ventana en UTC que cubra la suma de las duraciones técnicas verificadas. El servicio bloquea por equipo en orden estable, consulta todos los solapamientos y registra si el conflicto afecta a la intervención o al reemplazo. PostgreSQL excluye ventanas solapadas por equipo con extremos `[desde, hasta)`. [Reservas](../src/sistema/ordenes/recursos.py) · [Bloqueos en PostgreSQL 16](https://www.postgresql.org/docs/16/explicit-locking.html)

El vencimiento de la ventana o un envío ambiguo conserva los compromisos. El cierre verificado libera bombas una vez confirmada la publicación de la aprobación. Los materiales siguen comprometidos hasta que exista una conciliación acreditada de su destino y consumo.

| Ventana de fallo | Recuperación |
| --- | --- |
| Commit PostgreSQL antes del acuse SQLite | Releer el escalado y deduplicar por evento y revisión. Las colisiones de contenido se hacen visibles. |
| Fallo dentro de la transición | Rollback de revisión, compromisos, comando y efecto de salida. |
| Commit de transición antes del checkpoint | Consultar por ID de comando y continuar desde su resultado persistido. |
| Lease vence antes de registrar inicio de envío | Reclamo elegible de nuevo. La identidad del reclamo anterior queda invalidada. |
| Lease vence tras registrar inicio de envío o el transporte pierde el resultado | Publicación `ambiguo`. La cola detiene las revisiones siguientes de la misma orden, conserva reservas y exige conciliación. |
| Autorización de aprobación vence o ya no cabe la duración técnica | El primer envío y sus reintentos verifican la vigencia y la ventana según la hora de planta. La aprobación queda `bloqueado` con motivo persistido y conserva sus compromisos. |
| Todavía no comenzó la ventana o hay una intervención anterior sin conciliar sobre un equipo comprometido | La aprobación vuelve a `pendiente` con motivo y sin consumir intento de transporte. Dos ventanas pueden ser consecutivas al planificar. Para despachar la segunda se exige que la primera haya liberado el equipo si pudo haberse emitido. |

El outbox conserva un `OrdenSistema` por revisión publicable de `sistema/ordenes`, su identidad interna, intentos y acuse. El reclamo usa `SKIP LOCKED`; un token vigente acota el inicio, confirmación o fallo. `enviando` se confirma en la base antes de entregar al transporte. El vencimiento tras ese punto no demuestra que el emisor haya dejado de operar. Solo una autoridad acreditada, con evidencia del resultado y de que el emisor anterior está inactivo, permite resolver `ambiguo`. Un fallo con certeza de que no se emitió permite reintentar el mismo payload con espera de 2 a 60 s y hasta 8 intentos automáticos. [Outbox](../src/sistema/ordenes/outbox.py) · [SELECT en PostgreSQL 16](https://www.postgresql.org/docs/16/sql-select.html)

Antes de despachar una aprobación, el relay coteja payload, autorización, costo, snapshot y reservas activas por código y cantidad. Las guardas de bombas usan las tareas verificadas de la decisión guardada. Si la aprobación proviene de una versión anterior con costo desconocido, topología incompatible o evidencia estructural insuficiente, permanece recuperable y queda bloqueada al intentar el despacho.

El servicio y el relay consultan los snapshots de todas las revisiones anteriores que registraron daño estructural grave, hasta la revisión de evaluación de la aprobación inclusive. La fecha de cada observación se recupera de su fuente original, aunque la revisión que la guardó sea posterior. Un antecedente registrado mantiene la revisión humana aun cuando venza su observación. La consulta usa el formato de persistencia existente. [Política de riesgo](SPEC_APROBACION_ORDENES.md)

QoS 1 admite duplicados. Un PUBACK acredita recepción del broker. El consumidor oficial registra el payload por ID de orden y, ante `Aprobada`, programa trabajo con demoras de cuadrilla y duración variable. El contrato público carece de ventana, número de revisión y ACK de ejecución. La guarda local de despacho comprueba que la duración técnica cabe desde la hora del envío. Queda por acreditar que el margen planificado cubre los tiempos reales de inicio y terminación del consumidor. Las pruebas de E2-03 usan un transporte de prueba. [Contrato oficial](https://github.com/NovitSoftware/academia2026-tp/blob/d361e2d/contrato/planta_contrato/__init__.py) · [Consumidor del simulador](https://github.com/NovitSoftware/academia2026-tp/blob/d361e2d/planta/sim/planta_sim/simulador.py#L632)

El checkpoint propio con Psycopg usa `thread_id = correlation_id`, versión de workflow y esquema, revisión de escritura, nodo, espera, deadline, intentos y referencias a evidencia y resultados confirmados. El repositorio valida que esos comandos pertenezcan al incidente. Limita el documento a 128 KiB. El orquestador debe preparar IDs estables para cada efecto antes de invocar el servicio y actualizar el cursor después. El ensayo con corte del proceso evalúa esta frontera. La decisión de usar Psycopg evita incorporar el adaptador oficial de LangGraph y `psycopg-pool` para la infraestructura inicial. [Checkpoint](../src/sistema/ordenes/checkpoint.py) · [Evaluación de LangGraph](PLAN_ENTREGA2.md#evaluación-preliminar-de-langgraph)

## Aplicación de la migración

E2-08A reutiliza el esquema `004`. Para el modo operativo de laboratorio, el ingreso de evidencia y los efectos del workflow comparten un bloqueo transaccional por incidente. El borrador y el comando verifican dentro de su transacción el recuento de revisiones del snapshot antes de escribir. Los comandos confirmados se recuperan por su huella original. Para una decisión nueva, la apertura de stock se coteja con el instante de vigencia del intento, además de verificar los compromisos en PostgreSQL. Antes del commit del comando, el servicio vuelve a comprobar el plazo, los hechos y la vigencia de la liberación con los bloqueos adquiridos. Si alguna fuente de la liberación venció, incluido el saldo reservado, la transacción revierte la decisión, las reservas, el comando y el outbox, y el workflow queda en espera de evidencia. Las aperturas de un guion se aplican en una sola transacción, ordenadas por almacén y código. [Workflow E2-08A](SPEC_WORKFLOW_ORDENES.md#base-durable-y-acreditación-e2-08a)

En un volumen nuevo Compose monta `004-ordenes.sql`. En una base existente, verificar primero la base, el respaldo y los roles de la instalación autorizada. Desde Bash, en la raíz del repositorio, el siguiente comando envía el archivo al servicio PostgreSQL que ya está en ejecución. Funciona aunque el contenedor se haya creado antes del montaje 004.

```bash
docker compose exec -T postgres sh -ec \
  'psql -X -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -f -' \
  < infra/postgres/004-ordenes.sql
docker compose exec -T postgres sh -ec \
  'psql -X -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "TABLE ordenes.esquema"'
```

La migración se aplica como administrador en una transacción. Comprueba la versión 1 y una huella de columnas, restricciones e índices en las repeticiones y aborta si el esquema difiere. Concede permisos delimitados al rol operativo y conserva memoria y RAG. La aplicación carece de permisos DDL en `ordenes` y de actualización o borrado de revisiones y comandos. [Migración 004](../infra/postgres/004-ordenes.sql)

Antes de iniciar el código que lee `evaluacion_aprobacion` sobre una instalación anterior, reaplicar `004` como administrador con los escritores del dominio detenidos. La actualización verifica el enlace entre comando, revisión, liberación y snapshot. Enriquece las revisiones y resultados de replay con la evaluación de autorización almacenada en el comando, y corrige la columna de costo de las revisiones aprobadas y posteriores. Conserva las evaluaciones históricas y las decisiones originales, incluso si el costo autorizado era desconocido. Si falta una fuente duradera concordante, la transacción aborta. La estructura de tablas y los privilegios del rol operativo conservan la versión 1.

El repositorio usa parámetros SQL y una conexión por transacción con plazo de conexión configurable y `statement_timeout` de 5 s. La traza de comando confirmado incluye `correlation_id` y excluye credenciales y payload. E2-04 debe acotar la concurrencia de sus invocaciones y evitar secretos o binarios en el estado del checkpoint. [Cliente PostgreSQL](../src/sistema/postgres.py) · [Controles DevSecOps](DEVSECOPS.md)

## Ensayos de laboratorio

Para E2-08A usar un contenedor PostgreSQL 16 exclusivo con etiqueta `pia3.issue=61`, red `none`, volumen nuevo y `001` a `004` aplicadas. Usar el puente existente con `python tests/test_ordenes/puente_laboratorio.py --issue 61 <contenedor> <archivo-puerto>`. Configurar loopback, el puerto obtenido, rol operativo `i61_app` y credenciales de ensayo. Con `POSTGRES_DB=pia3_i61_<corrida>`, preparar en ese motor bases frescas con sufijos `_replay`, `_seguridad`, `_vigencia`, `_concurrencia` y `_entrada`. Activar `PIA3_ISSUE61_INTEGRATION=1` y ejecutar `python -m pytest -o pythonpath=tests tests/test_ordenes/test_acreditacion.py tests/test_b1_publication.py -k "acreditacion or e208a"`. Las bases de regresión E2-03 y E2-04 conservan sus nombres y guardas de prueba dentro del contenedor del #61.

El preflight del #61 comprobó PostgreSQL 16.16, pgvector 0.8.7 y la coincidencia de versión y huella de `ordenes.esquema` con `ordenes.huella_esquema()` tras aplicar `004`. El laboratorio usó 1 CPU y 1 GiB. La imagen activa de planta `fc93356a4367` contiene código distinto al HEAD. La `.venv` de ensayo registra PyAV 18.1.0 frente al pin 18.1.1. Los montajes de PostgreSQL de planta siguen en `001`–`003` y queda pendiente verificar `004` en su volumen. El ensayo del #61 usó un volumen nuevo y dejó los recursos habituales de planta intactos.

Una vez autorizado el laboratorio, usar Bash desde el repositorio con `POSTGRES_PASSWORD` y `PIA3_POSTGRES_APP_PASSWORD` ya exportadas con credenciales de prueba diferentes. El ejemplo usa la imagen local fijada por Compose, un nombre exclusivo, red interna y volumen independiente. Si Docker agota sus subredes automáticas, revisar las subredes existentes y elegir una libre con `docker network create --subnet`.

```bash
lab="pia3-i49-$(python -c 'import uuid; print(uuid.uuid4().hex[:10])')"
pg_image='pgvector/pgvector:0.8.7-pg16-bookworm@sha256:484e838076e04939d27d3e176e91c86eea96236126023be8d3059761122e579f'
docker image inspect "$pg_image" --format '{{.Id}}'
docker network create --internal --label pia3.issue=49 "$lab-lan"
docker volume create --label pia3.issue=49 "$lab-datos"
docker create --pull never --name "$lab" --label pia3.issue=49 \
  --network "$lab-lan" --cpus 1 --memory 1g --volume "$lab-datos:/var/lib/postgresql/data" \
  -e POSTGRES_DB=pia3_i49 -e POSTGRES_USER=i49_admin -e POSTGRES_PASSWORD \
  -e POSTGRES_INITDB_ARGS=--auth-host=scram-sha-256 \
  -e PIA3_POSTGRES_APP_USER=i49_app -e PIA3_POSTGRES_APP_PASSWORD "$pg_image"
docker cp infra/postgres/. "$lab:/docker-entrypoint-initdb.d/"
docker start "$lab"
```

La prueba de actualización utiliza una base que recibió `001` a `003`, con una fila testigo de memoria y otra de corpus antes de aplicar `004`. Reaplicar `004` y verificar la versión y ambas filas. Para verificar rechazo, ejecutar dentro de una transacción un cambio incompatible de columna y la migración con `ON_ERROR_STOP=1`. El fallo revierte el cambio de prueba.

Además de la base principal, crear bases para el outbox, los conflictos de bombas, las ventanas de despacho y el costo autorizado. Si `POSTGRES_DB=pia3_i49` y `PIA3_ORDENES_OUTBOX_DB=pia3_i49_outbox`, usar `pia3_i49_outbox`, `pia3_i49_bombas`, `pia3_i49_outbox_ventana` y `pia3_i49_costos`. Aplicar `001` a `004` en cada base desde `/docker-entrypoint-initdb.d/` con `docker exec <contenedor> psql -X -v ON_ERROR_STOP=1 -U i49_admin -d <base> -f <archivo>`. Para llegar a la red interna de Docker Desktop, ejecutar en otra terminal `python tests/test_ordenes/puente_laboratorio.py <contenedor> tmp/issue49-port.txt`. El puente verifica la etiqueta, usa loopback y escribe el puerto. Configurar `POSTGRES_HOST=127.0.0.1`, `POSTGRES_PORT` con ese puerto, `POSTGRES_DB` con la base principal, `POSTGRES_USER=i49_app` y `POSTGRES_PASSWORD` con la clave de aplicación. En cada repetición usar bases nuevas para preservar la evidencia anterior.

```bash
PIA3_ORDENES_INTEGRATION=1 PIA3_ORDENES_OUTBOX_DB=pia3_i49_outbox \
  python -m pytest -q tests/test_ordenes
```

Detener únicamente el contenedor de prueba y conservar su volumen para auditar el resultado.

## Evidencia del Issue #49

- PostgreSQL 16.16 aplicó `004` desde un volumen nuevo y sobre una base con `001` a `003`. La reejecución conservó una fila testigo de memoria y otra de RAG. El cambio incompatible provocó rollback. El rol operativo recibió un error de permisos al intentar DDL.
- Las 189 pruebas focalizadas incluyeron seis de PostgreSQL real. Se disputaron el último saldo, dos ventanas de bomba y un reclamo de outbox con conexiones independientes. La inyección de fallos antes y después de las escrituras de transición, reservas, outbox y comando dejó la revisión inicial intacta.
- La interrupción de un proceso después del commit devolvió la misma orden pendiente y el mismo resultado al reanudar. Una orden pendiente independiente conservó identidad, revisión, dos publicaciones pendientes y checkpoint al reiniciar el contenedor de laboratorio. Su checkpoint avanzó después del replay.
- El transporte inyectado cubrió acuse, fallo antes de emitir e incertidumbre. Continúan pendientes las mediciones en planta de E3, D1 y F3 con el workflow y el consumidor real. [Pruebas PostgreSQL](../tests/test_ordenes/test_postgres_durable.py) · [Trazabilidad](TRAZABILIDAD_ENTREGA2.md)

La revisión del PR #50 reprodujo el doble compromiso en ambos sentidos y el despacho al vencimiento en PostgreSQL 16.16. La matriz corregida obtuvo 203 pruebas aprobadas, incluidas 20 integraciones. Cubrió conflictos entre intervención y reemplazo, ventanas consecutivas, aprobación manual con reducción, rollback tras reservar cada bomba y recuperación del despacho tras cierre acreditado. Una aprobación anterior sin el compromiso de la bomba intervenida quedó bloqueada al despachar. [Comentario P1](https://github.com/eduardoTrigo/eduardo-trigo/pull/50#discussion_r4752583824)
