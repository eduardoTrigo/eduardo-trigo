# Evidencia visual E2-07 · adaptador histórico y transición local

El [Issue #57](https://github.com/eduardoTrigo/eduardo-trigo/issues/57) cubre M-01, M-02, C-01, D-06, D-07, DUR-03, E-01 y E-02. El Anexo de Entrega 2 pide analizar empaquetaduras, correas, acoples, manómetros y filtros con un modelo de visión NVIDIA de la lista cerrada. El daño estructural grave exige revisión humana. Las alertas de seguridad se completan localmente durante el corte de enlace. [Plan](PLAN_ENTREGA2.md) · [Trazabilidad](TRAZABILIDAD_ENTREGA2.md) · [Rúbrica oficial](https://github.com/NovitSoftware/academia2026-tp/blob/d361e2d13c64fb1c76e83a1bad54b6003af4f58e/correccion/rubrica.yaml)

**Política vigente** · [EA-001](ACLARACIONES_ACADEMICAS.md#ea-001--modelos-exclusivamente-locales) orienta el despliegue a inferencia exclusivamente local. El adaptador NVIDIA y sus pruebas son evidencia histórica del contrato, la validación y el veto. La opción local se especifica al final de este documento. Su calidad visual todavía requiere ensayos con datos autorizados.

## Modelo y permiso en el diseño histórico

El candidato histórico fue `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning` con imágenes inline mediante Chat Completions. E2-07 pidió JSON en el prompt y lo validó en el cliente. Se ejercitó con dobles. La versión efectiva, los límites del servicio hospedado y su costo quedaron sin medición. [Script de clase 7](https://github.com/NovitSoftware/academia2026-ejemplos/blob/main/Clase%207/probar-modelos-nvidia.sh) · [API hospedada](https://build.nvidia.com/nvidia/nemotron-3-nano-omni-30b-a3b-reasoning/apireference) · [Salida estructurada NIM](https://docs.nvidia.com/nim/vision-language-models/1.4.0/structured-generation.html)

## Contrato y arquitectura

```mermaid
flowchart LR
    B1[Evento y foto B1] --> P[Asociación confirmada del parte]
    P --> J[Trabajo visual con huella]
    J --> V[Adaptador aislado NVIDIA]
    V --> R[Resultado o fallo tipado]
    R --> C[Contexto y riesgo conservador]
    C --> S[Reglas y ServicioOrdenes]
    B1 --> E[Seguridad local S1–S4]
```

El trabajo liga correlación, evento, revisión y huella B1, nota y versión del parte, identidad, ruta local, hash, fecha de la nota, equipo, asociación, perfil y presupuesto. La identidad estable se deriva de esos datos y normaliza los instantes a UTC. La preparación contrasta el B1 seleccionado con el parte confirmado y su asociación explícita a una fila del equipo. Lee los bytes de la foto B1 o del almacenamiento de partes cuando coincide el SHA-256. La fecha disponible proviene del parte. Las fotos antiguas sin versión de parte o sin asociación inequívoca quedan fuera del envío.

El adaptador recibe una fotografía JPEG o PNG, valida hash, formato real, estructura, decodificación y dimensiones acotadas. Recodifica la imagen a PNG RGB para excluir EXIF y otros metadatos. Conserva el SHA-256 del original como procedencia. El resultado registra identidad, calidad, hallazgos visibles, localización, severidad, incertidumbres, contradicciones, abstención, revisión humana y telemetría disponible. El esquema del modelo contiene observaciones. Una lectura visible de manómetro exige corroboración de planta antes de usarla como medición.

## Controles y acreditación

El techo local es 512 KiB por foto, tanto para el original como para el PNG enviado, 2.048 píxeles por lado y cuatro millones de píxeles. Hay un intento por llamada y una solicitud en vuelo por adaptador. El presupuesto máximo es 15 s, 384 tokens de salida y 8.192 tokens de entrada informados. Antes del envío se acotan los bytes y píxeles y después se comprueba el uso informado. La respuesta se lee hasta 64 KiB. Un timeout, resultado tardío, formato inválido o identidad incompatible deja un fallo tipado. La cancelación se propaga y libera el cupo. Los fallos distinguen recuperabilidad. La omisión de consumo o costo se conserva como dato desconocido.

El código histórico conserva la URL fijada, la guarda de permiso y credencial, y el transporte por `enlace:3128` sin redirecciones. La integración operativa propuesta mantiene las fotos en planta y deja este adaptador fuera de las rutas de ejecución y fallback.

El Context Builder acepta resultados que coinciden con la revisión y foto del incidente, los incluye en su presupuesto y preserva la procedencia en el checkpoint. El evento debe estar comprendido entre la fecha de la nota y el corte del trabajo. Cuando dos fotos del mismo equipo discrepan sobre la gravedad del mismo hallazgo localizado se registra una contradicción. Una observación de ausencia de daño grave visible, un fallo o una imagen ajena carecen de autoridad de descarte. El workflow conserva el caso abierto si F10 coexiste con daño visual grave.

### Precedencia temporal del riesgo

`aplicar_riesgo_visual` considera todos los hallazgos graves de los eventos de la orden que correspondan al equipo observado o intervenido. Usa la ventana `[captura, captura + 3 h)` en UTC y exige que el corte del trabajo ya haya ocurrido. Una foto vencida o futura deja intacto el hecho existente. El vencimiento termina su uso como observación vigente. Los antecedentes graves registrados siguen en el historial de la orden.

Solo una inspección vigente y estrictamente posterior del mismo equipo descarta un hallazgo visual para la evaluación actual. El dominio aplica ese mismo criterio al resolver un antecedente. Los empates conservan el hallazgo grave. Ante varios hallazgos, la evaluación proyecta un veto pendiente y el contexto conserva el conjunto. Si ya hay un grave vigente, conserva su equipo y actualiza su fecha solo con un hallazgo grave posterior del mismo equipo. `ServicioOrdenes` y el despacho verifican todos los antecedentes graves registrados y preservan la decisión humana requerida. Si el hecho único disponible no cubre todos los equipos afectados, la liberación permanece bloqueada. [Dominio](SPEC_APROBACION_ORDENES.md) · [Persistencia](SPEC_PERSISTENCIA_ORDENES.md)

La proyección cuenta con pruebas focalizadas y recuperación desde el checkpoint existente. Su integración operativa depende de la acreditación de hechos y de la cola prevista en E2-08.

## Frontera E2-08 y aceptación

E2-08 recibirá un trabajo estable, validará huella y presupuesto y aceptará un resultado correlacionado o un fallo clasificado. Antes de aceptar la respuesta, cotejar `coincide_vision` con el snapshot vigente, volver a acreditar cambios de parte, deduplicar y gestionar reintentos. El adaptador histórico termina cada intento por separado, incluso si recibe HTTP 202 sin observación. La ruta local y sus estados se definen en la siguiente sección.

El conjunto reproducible de desarrollo usa imágenes sintéticas y respuestas de protocolo para empaquetadura, correas, acople, manómetro, filtro, estructura, fotos ambiguas y ajenas. El arnés ejecuta el adaptador y verifica el mismo `ResultadoVision` que consume el contexto. SQLite temporal y la serialización del checkpoint cubren la integración local. [Casos de desarrollo](../tests/test_vision.py) · [Integración](../tests/test_vision_evidencia.py)

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_vision.py tests/test_vision_evidencia.py tests/test_ordenes/test_aprobacion.py -q
```

## Frontera propuesta para visión local

El worker entregará bytes de una foto ya validada y un trabajo ligado a evento, revisión, hash, artefacto y plazo. Un proveedor local devolverá observaciones estructuradas o un fallo tipado compatibles con la semántica de `ResultadoVision`. El límite de autoridad queda en el Context Builder y el dominio. `ConfiguracionVision` fija hoy proveedor y modelo NVIDIA mediante literales. La implementación futura deberá versionar o discriminar esa configuración para aceptar identidad del motor, digest de pesos y proyector local, preservando la lectura de los resultados históricos. Los IDs de trabajo seguirán incluyendo la configuración para que una variante distinta obtenga identidad propia. [Contratos actuales](../src/sistema/vision_modelos.py)

Reutilizar JPEG/PNG, SHA-256, verificación del parte, precedencia, clasificación de fallos y checkpoint. Motor ocupado, reinicio o cuota insuficiente dejan trabajo recuperable mientras quede presupuesto. Un cambio de revisión invalida respuestas previas. Con foto, motor local, presupuesto y capacidad disponibles, ejecutar también durante un corte de Internet. Si persiste incertidumbre sobre daño estructural relevante, impedir la aprobación automática. Una salida vacía conserva esa incertidumbre salvo que exista evidencia suficiente y vigente según el dominio. El circuito S1–S4 mantiene el plazo de alerta y aviso de menos de 30 segundos reales. [Casos de aceptación](SPEC_WORKFLOW_ORDENES.md#seguridad-pruebas-y-aceptación)

La aceptación técnica exige procedencia, integridad, plazos, negativos adversariales y veto. La aceptación semántica requiere fotografías representativas autorizadas **para uso local**, separadas por incidente entre desarrollo y reserva. Medir falsos positivos y descartes, abstenciones, recursos y costo local. Quedan pendientes la ejecución de `fuga-sin-enlace`, la Central y la medición D2. [Protocolo](PROTOCOLO_MODELOS_LOCALES.md) · [Escenario oficial](https://github.com/NovitSoftware/academia2026-tp/blob/d361e2d13c64fb1c76e83a1bad54b6003af4f58e/escenarios/fuga-sin-enlace.yaml)
