# Visión NVIDIA y evidencia visual · E2-07

El [Issue #57](https://github.com/eduardoTrigo/eduardo-trigo/issues/57) cubre M-01, M-02, C-01, D-06, D-07, DUR-03, E-01 y E-02. El Anexo de Entrega 2 pide analizar empaquetaduras, correas, acoples, manómetros y filtros con un modelo de visión NVIDIA de la lista cerrada. El daño estructural grave exige revisión humana. Las alertas de seguridad se completan localmente durante el corte de enlace. [Plan](PLAN_ENTREGA2.md) · [Trazabilidad](TRAZABILIDAD_ENTREGA2.md) · [Rúbrica oficial](https://github.com/NovitSoftware/academia2026-tp/blob/d361e2d13c64fb1c76e83a1bad54b6003af4f58e/correccion/rubrica.yaml)

## Modelo y permiso

El candidato es `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning`. NVIDIA documenta entrada de imagen, salida de texto y Chat Completions en `https://integrate.api.nvidia.com/v1/chat/completions`, con mensajes `image_url` y base64 inline. El catálogo identifica una familia y un alias. La versión efectiva del despliegue, los límites de payload del servicio hospedado y el costo de esta integración quedan pendientes de comprobación. La generación con JSON Schema está documentada para NIM. Su disponibilidad para este endpoint hospedado queda pendiente, así que E2-07 pide JSON en el prompt y valida estrictamente en el cliente. El script docente aporta un candidato. La autorización académica y el permiso de enviar fotos siguen pendientes. [Script de clase 7](https://github.com/NovitSoftware/academia2026-ejemplos/blob/main/Clase%207/probar-modelos-nvidia.sh) · [Ficha](https://build.nvidia.com/nvidia/nemotron-3-nano-omni-30b-a3b-reasoning/modelcard) · [API hospedada](https://build.nvidia.com/nvidia/nemotron-3-nano-omni-30b-a3b-reasoning/apireference) · [Entrada multimodal](https://docs.nvidia.com/nim/large-language-models/advanced-use-cases/multimodal-input) · [Salida estructurada NIM](https://docs.nvidia.com/nim/vision-language-models/1.4.0/structured-generation.html)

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

La URL está fijada. El envío real requiere un permiso explícito configurado por la aplicación y la credencial `NVIDIA_API_KEY` inyectada desde el entorno autorizado. El transporte real usa exclusivamente `http://enlace:3128`, con la configuración HTTP del entorno deshabilitada, redirecciones deshabilitadas y sin fallback directo. Solo se transmite la fotografía validada, el equipo pertinente y una identidad opaca del trabajo. Credenciales, fotos completas, notas y payloads sensibles quedan fuera de las trazas. E2-07 deja el envío fuera del runtime operativo.

El Context Builder acepta resultados que coinciden con la revisión y foto del incidente, los incluye en su presupuesto y preserva la procedencia en el checkpoint. El evento debe estar comprendido entre la fecha de la nota y el corte del trabajo. Cuando dos fotos del mismo equipo discrepan sobre la gravedad del mismo hallazgo localizado se registra una contradicción. Una observación de ausencia de daño grave visible, un fallo o una imagen ajena carecen de autoridad de descarte. El workflow conserva el caso abierto si F10 coexiste con daño visual grave.

### Precedencia temporal del riesgo

`aplicar_riesgo_visual` considera todos los hallazgos graves de los eventos de la orden que correspondan al equipo observado o intervenido. Usa la ventana `[captura, captura + 3 h)` en UTC y exige que el corte del trabajo ya haya ocurrido. Una foto vencida o futura deja intacto el hecho existente. El vencimiento termina su uso como observación vigente. Los antecedentes graves registrados siguen en el historial de la orden.

Solo una inspección vigente y estrictamente posterior del mismo equipo descarta un hallazgo visual para la evaluación actual. El dominio aplica ese mismo criterio al resolver un antecedente. Los empates conservan el hallazgo grave. Ante varios hallazgos, la evaluación proyecta un veto pendiente y el contexto conserva el conjunto. Si ya hay un grave vigente, conserva su equipo y actualiza su fecha solo con un hallazgo grave posterior del mismo equipo. `ServicioOrdenes` y el despacho verifican todos los antecedentes graves registrados y preservan la decisión humana requerida. Si el hecho único disponible no cubre todos los equipos afectados, la liberación permanece bloqueada. [Dominio](SPEC_APROBACION_ORDENES.md) · [Persistencia](SPEC_PERSISTENCIA_ORDENES.md)

La proyección cuenta con pruebas focalizadas y recuperación desde el checkpoint existente. Su integración operativa depende de la acreditación de hechos y de la cola prevista en E2-08.

## Frontera E2-08 y aceptación

E2-08 recibirá el trabajo estable, su huella y presupuesto, y devolverá un resultado correlacionado o un fallo recuperable o definitivo. La cola futura deberá aplicar `coincide_vision` sobre el snapshot vigente antes de aceptar la respuesta, volver a acreditar cambios de parte, deduplicar por identidad del trabajo y gestionar reintentos. El adaptador E2-07 termina cada intento y la seguridad local es independiente de su ejecución. Si el servicio hospedado devuelve HTTP 202, el intento termina sin observación. La consulta de estado y la conciliación del trabajo remoto quedan para la integración durable si el servicio requiere ese flujo. [API hospedada](https://build.nvidia.com/nvidia/nemotron-3-nano-omni-30b-a3b-reasoning/apireference)

El conjunto reproducible de desarrollo usa imágenes sintéticas y respuestas de protocolo para empaquetadura, correas, acople, manómetro, filtro, estructura, fotos ambiguas y ajenas. El arnés ejecuta el adaptador y verifica el mismo `ResultadoVision` que consume el contexto. SQLite temporal y la serialización del checkpoint cubren la integración local. [Casos de desarrollo](../tests/test_vision.py) · [Integración](../tests/test_vision_evidencia.py)

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_vision.py tests/test_vision_evidencia.py tests/test_ordenes/test_aprobacion.py -q
```

La aceptación técnica exige probar procedencia, integridad, plazos, respuestas adversariales y veto de riesgo. La evaluación semántica requiere permiso académico y de envío, credencial y fotografías representativas permitidas. Se prevén conjuntos de fotos de desarrollo y reserva separados por incidente, con anotaciones humanas de daño visible, pertinencia y ambigüedad. La evaluación medirá falsos positivos, falsos descartes, abstenciones, latencia, tokens informados y costo cuando se pueda verificar. La ejecución de `fuga-sin-enlace`, la Central y la medición D2 conservan su validación pendiente. [Escenario oficial](https://github.com/NovitSoftware/academia2026-tp/blob/d361e2d13c64fb1c76e83a1bad54b6003af4f58e/escenarios/fuga-sin-enlace.yaml)
