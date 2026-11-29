# Continuidad operativa · Issue #33

El apartado E del Enunciado exige parte por voz, detección y alerta durante un corte externo. Las transferencias que deban salir de planta se conservan en cola hasta la recuperación, en orden y sin duplicados. El Anexo requiere `EstadoSistema` del paquete oficial en `sistema/estado` cada 30 s reales. El latido conserva QoS 1, identidad configurada y timestamp UTC. [Issue #33](https://github.com/eduardoTrigo/eduardo-trigo-Novit2026/issues/33) · [Contrato oficial](https://github.com/NovitSoftware/academia2026-tp/blob/d361e2d/docs/contrato.md)

## Estado del enlace

El contrato documenta `enlace:3128` como vía de salida de `planta-lan`. El puerto `8081` pertenece al control del simulador y su lectura carece de autorización en el contrato. El monitor abre un túnel `CONNECT` a un destino de comprobación a través del proxy configurado en `HTTPS_PROXY`. Envía únicamente la autoridad del destino, sin datos de la planta, credenciales ni tráfico dentro del túnel. `PIA3_ENLACE_DESTINO` selecciona un nombre DNS o IPv4 y puerto. El valor inicial es `example.com:443`. [Código del enlace](https://github.com/NovitSoftware/academia2026-tp/blob/d361e2d/planta/enlace/enlace.py)

- `enlace_ok=True` exige confirmación HTTP `200` del túnel y una observación vigente. El proxy oficial confirma después de abrir la conexión TCP al destino.
- `enlace_ok=False` representa enlace caído o desconocido. Un cierre limpio del proxy sin respuesta después del `CONNECT` se registra como `caído`, según el comportamiento del simulador durante el corte. Timeout, respuesta incompleta o inválida, rechazo HTTP, fallo al conectar y falta de configuración se registran como `desconocido`. La primera observación exitosa tras cualquiera de estos estados habilita nuevamente `True`.
- El sondeo comienza al iniciar el monitor. Repite cada 5 s después de finalizar cada intento. El plazo total de red es de 2 s. El latido lee una captura en memoria y descarta una observación con 15 s o más según el reloj monotónico. Los cambios de observación se registran por separado del estado MQTT. Una observación disponible que vence también se registra como desconocida al leerla.
- La comprobación mide una ruta TCP específica. Un destino indisponible puede dar estado desconocido aun con salida a otros destinos. El primer latido puede preceder al primer sondeo y publicar `False`.

## Pendientes de transferencia

`pendientes_sincronizar` suma los trabajos durables aún sin confirmación, incluidos los envíos en curso, de las fuentes de transferencia externa conectadas al monitor. Las futuras fuentes deben representar destinos reales, contar cada trabajo una sola vez y recuperar envíos conservando su identidad. El despliegue actual registra cero fuentes externas y la suma del conjunto vacío es `0` incluso durante el corte. E2 queda pendiente de un ciclo real de acumulación y entrega. [Rúbrica](https://github.com/NovitSoftware/academia2026-tp/blob/d361e2d/correccion/rubrica.yaml)

Notas pendientes de STT, turnos de tablet, outboxes de seguridad, tablet y B1, y revisiones de memoria hacia PostgreSQL son trabajos locales. Se siguen consultando en sus almacenes y en los diagnósticos existentes. Una fuente externa futura se consulta fuera del latido y debe acotar su tiempo de lectura. Si un conteo configurado falla, vence o devuelve un valor inválido, el contrato carece de representación para un entero desconocido. Se registra el motivo y se omite ese latido hasta obtener otro conteo válido.

## Ejecución, recuperación y aceptación

El monitor y el latido usan hilos propios. El enlace externo nunca condiciona la recepción MQTT, las descargas desde `sim:8100`, STT con el modelo disponible, el diálogo, la clasificación B1, las alertas ni el acceso a SQLite y PostgreSQL. Las publicaciones locales conservan el reclamo y la recuperación de cada carril, QoS 1 e IDs estables. PostgreSQL conserva la proyección por revisión. Ante desconexión MQTT se espera la reconexión existente. La detención señaliza los dos hilos y los espera antes de desconectar MQTT. [Arquitectura](ARQUITECTURA.md) · [Memoria conversacional](SPEC_MEMORIA_CONVERSACIONAL.md)

Las pruebas focalizadas cubren disponibilidad, caída, recuperación, vencimiento y errores, conteo externo y omisión si falla, contrato y ciclo de vida en los puntos de entrada. La validación aislada comprueba latidos antes, durante y después de un corte controlado, parte ordinario, alerta y aviso, persistencia, memoria y recuperación. El arranque con caché de Whisper vacía, la autorización de modelos y la puntuación oficial requieren comprobaciones independientes.
