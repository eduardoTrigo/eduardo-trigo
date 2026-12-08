# Evidencia visual E2-07 · adaptador histórico y transición local

El [Issue #57](https://github.com/eduardoTrigo/eduardo-trigo/issues/57) cubre M-01, M-02, C-01, D-06, D-07, DUR-03, E-01 y E-02. El Anexo de Entrega 2 pide analizar empaquetaduras, correas, acoples, manómetros y filtros con un modelo de visión NVIDIA de la lista cerrada. El daño estructural grave exige revisión humana. Las alertas de seguridad se completan localmente durante el corte de enlace. [Plan](PLAN_ENTREGA2.md) · [Trazabilidad](TRAZABILIDAD_ENTREGA2.md) · [Rúbrica oficial](https://github.com/NovitSoftware/academia2026-tp/blob/d361e2d13c64fb1c76e83a1bad54b6003af4f58e/correccion/rubrica.yaml)

**Política vigente** · [EA-001](ACLARACIONES_ACADEMICAS.md#ea-001--modelos-exclusivamente-locales) exige inferencia local. El [Issue #69](https://github.com/eduardoTrigo/eduardo-trigo/issues/69) define E2-07A. El adaptador NVIDIA y sus pruebas conservan la evidencia histórica del contrato, la validación y el veto.

## Modelo y permiso en el diseño histórico

El candidato histórico fue `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning` con imágenes inline mediante Chat Completions. E2-07 pidió JSON en el prompt y lo validó en el cliente. Se ejercitó con dobles. La versión efectiva, los límites del servicio hospedado y su costo quedaron sin medición. [Script de clase 7](https://github.com/NovitSoftware/academia2026-ejemplos/blob/main/Clase%207/probar-modelos-nvidia.sh) · [API hospedada](https://build.nvidia.com/nvidia/nemotron-3-nano-omni-30b-a3b-reasoning/apireference) · [Salida estructurada NIM](https://docs.nvidia.com/nim/vision-language-models/1.4.0/structured-generation.html)

## Contrato y arquitectura

```mermaid
flowchart LR
    B1[Evento y foto B1] --> P[Asociación confirmada del parte]
    P --> J[Trabajo visual con huella]
    J --> V[Proveedor local Ollama autorizado]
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

El Context Builder acepta resultados que coinciden con la revisión y foto del incidente, los incluye en su presupuesto y preserva la procedencia en el checkpoint. El evento debe estar comprendido entre la fecha de la nota y el corte del trabajo. Cuando dos fotos del mismo equipo discrepan sobre la gravedad del mismo hallazgo localizado se registra una contradicción. Una observación de ausencia de daño grave visible, un fallo o una imagen ajena carecen de autoridad de descarte. El workflow conserva el caso abierto si F10 coexiste con daño visual grave vinculado, incluidos los antecedentes visuales históricos recuperados del checkpoint. La proyección del riesgo para aprobar tiene su propia ventana de vigencia.

### Precedencia temporal del riesgo

`aplicar_riesgo_visual` considera todos los hallazgos graves de los eventos de la orden que correspondan al equipo observado o intervenido. Usa la ventana `[captura, captura + 3 h)` en UTC y exige que el corte del trabajo ya haya ocurrido. Una foto vencida o futura deja intacto el hecho existente. El vencimiento termina su uso como observación vigente. Los antecedentes graves registrados siguen en el historial de la orden.

Solo una inspección vigente y estrictamente posterior del mismo equipo descarta un hallazgo visual para la evaluación actual. El dominio aplica ese mismo criterio al resolver un antecedente. Los empates conservan el hallazgo grave. Ante varios hallazgos, la evaluación proyecta un veto pendiente y el contexto conserva el conjunto. Si ya hay un grave vigente, conserva su equipo y actualiza su fecha solo con un hallazgo grave posterior del mismo equipo. `ServicioOrdenes` y el despacho verifican todos los antecedentes graves registrados y preservan la decisión humana requerida. Si el hecho único disponible no cubre todos los equipos afectados, la liberación permanece bloqueada. [Dominio](SPEC_APROBACION_ORDENES.md) · [Persistencia](SPEC_PERSISTENCIA_ORDENES.md)

La proyección cuenta con pruebas focalizadas y recuperación desde el checkpoint existente. Su integración operativa depende de la acreditación de hechos y de la cola prevista en E2-08.

## Frontera E2-08 y aceptación

E2-08A aporta inbox, checkpoint, outbox y control de revisiones. E2-07A devuelve un resultado correlacionado o fallo tipado y verifica el snapshot y la revisión del parte durante el intento. E2-08B cableará un proveedor promovido al consumidor durable, acreditará fuentes y efectos con el dominio y comprobará reinicio, reintentos y sincronización. El adaptador histórico termina cada intento por separado, incluso si recibe HTTP 202 sin observación.

El conjunto reproducible de desarrollo usa imágenes sintéticas y respuestas de protocolo para empaquetadura, correas, acople, manómetro, filtro, estructura, fotos ambiguas y ajenas. El arnés ejecuta el adaptador y verifica el mismo `ResultadoVision` que consume el contexto. SQLite temporal y la serialización del checkpoint cubren la integración local. [Casos de desarrollo](../tests/test_vision.py) · [Integración](../tests/test_vision_evidencia.py)

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_vision.py tests/test_vision_evidencia.py tests/test_ordenes/test_aprobacion.py -q
```

<a name="frontera-propuesta-para-visión-local"></a>

## Proveedor local E2-07A

`ConfiguracionVision` conserva los campos y valores del perfil NVIDIA `e2-07.v1`. `ConfiguracionVisionLocal` usa `vision-local.v1`, incrusta `modelo-local.v1` y fija el digest del manifiesto, los pesos y el proyector, el runtime y runner, revisión de prompt, cupo de CPU, residencia y endpoint HTTP en loopback literal. Los perfiles históricos mantienen su serialización y sus IDs UTC. Un cambio en la configuración efectiva local genera otro ID. El consumidor se construye explícitamente con el perfil y el almacén cotejado por SHA-256. El operador monta ese mismo almacén como solo lectura, da acceso al motor aislado mediante un endpoint local autorizado y limita todos los servicios activos a 4 CPU y 8 GB sin GPU. El proveedor inicia desactivado en el runtime estándar. Su ruta no selecciona el adaptador hospedado. [Contratos](../src/sistema/vision_modelos.py)

El proveedor usa el cliente local de Ollama, deshabilita proxies de entorno y redirecciones y coteja versión, etiqueta, digest, GGUF, runner y capacidades antes de enviar la foto recodificada a `/api/chat`. Exige `vision` y `completion`, entrega el esquema estricto en `format` y verifica el modelo cargado y la residencia en CPU. La capacidad anunciada y el archivo de proyección requieren además un ensayo efectivo de imagen y JSON. El plazo de pared incluye preparación, comprobaciones HTTP, inferencia y aceptación. Se registra consumo acotado, fases informadas por el motor y bytes residentes disponibles. Los fallos tipados distinguen configuración, identidad, modalidad, carga o ejecución, transporte, plazo, presupuesto y respuesta inválida. El cupo se libera al cancelar la espera y el laboratorio limita a una ejecución paralela en el motor. [API de visión de Ollama](https://docs.ollama.com/capabilities/vision) · [Salida estructurada](https://docs.ollama.com/capabilities/structured-outputs)

El resultado local exige una evaluación estructural explícita. `sin_grave_visible` exige foto pertinente y suficiente, componente y zona visibles fundamentados, y ausencia de abstención, contradicción, indicio grave o incertidumbre. Una lista vacía por sí sola conserva incertidumbre. Una lectura de manómetro sigue siendo provisional. El texto impreso se trata como dato no confiable. El validador local exige localización para los hallazgos y conserva la abstención cuando falta respaldo. El resultado expresa evidencia de una vista y carece de autoridad para resolver antecedentes. Solo la inspección pertinente, vigente y estrictamente posterior puede resolver el riesgo. El Context Builder y el dominio conservan el veto por graves e incertidumbre estructural relevante. La vigencia local se limita a tres horas desde la captura acreditada.

`vision-local.v1` sigue siendo el prompt predeterminado. El perfil optativo `vision-local.breve.v1` selecciona un prompt de sistema condensado. La ficha del arnés fija el texto que selecciona el proveedor. La petición incluye el ID y el equipo de trabajo y la imagen saneada. Las etiquetas de evaluación se usan después de la inferencia. La variante conserva el esquema `vision-local.v1`, los validadores, los presupuestos, la preparación de la imagen y la autoridad del dominio. El piloto exige una observación válida y oportuna de la primera imagen antes de ensayar la segunda. El contraste acredita influencia visual solo si las observaciones concuerdan con los rasgos contrastantes de ambas fotos.

La elegibilidad depende de foto, motor local, plazo y capacidad. Durante un corte de Internet se aplica el mismo recorrido con esos insumos. El circuito S1–S4 se ejecuta de forma independiente y conserva el plazo de alerta y aviso dentro de 30 segundos reales. [Seguridad y aceptación](SPEC_WORKFLOW_ORDENES.md#seguridad-pruebas-y-aceptación)

La aceptación técnica exige procedencia, integridad, plazos, negativos adversariales y veto. La aceptación semántica requiere fotografías representativas autorizadas **para uso local**, separadas por incidente entre desarrollo y reserva. Medir falsos positivos y descartes, abstenciones, recursos y costo local. Quedan pendientes la ejecución de `fuga-sin-enlace`, la Central y la medición D2. [Protocolo](PROTOCOLO_MODELOS_LOCALES.md) · [Escenario oficial](https://github.com/NovitSoftware/academia2026-tp/blob/d361e2d13c64fb1c76e83a1bad54b6003af4f58e/escenarios/fuga-sin-enlace.yaml)

E2-07A conserva el proveedor para uso experimental, deshabilitado en el runtime estándar. Los ensayos cerrados de Qwen3.5 2B Q4_K_M y Q8_0 no produjeron observaciones válidas. El plazo de uso operativo sigue en 15 s. Los 60 s diagnósticos solo permitieron caracterizar el truncamiento del Q4_K_M y la cancelación del Q8_0. La aptitud del diff para commit se comprueba por revisión y CI. La aceptación funcional y la promoción requieren evidencia propia de reconocimiento visual y convivencia, y siguen abiertas y deshabilitadas, respectivamente. [Resultado de los ensayos](VALIDACION_VISION_LOCAL.md#cierre-de-los-ensayos-y-alcance-de-publicación)

Antes de activar el proveedor, verificar la proyección a antecedente duradero cuando una observación pertinente declara `indicios_graves` solo en la evaluación estructural, sin un hallazgo de severidad grave. El resultado actual requiere revisión humana y conserva el veto por incertidumbre en ese caso. El antecedente grave se registra cuando el hallazgo pertinente tiene severidad `grave`.
