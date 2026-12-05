import json
from hashlib import sha256

import pytest
from pydantic import ValidationError

from sistema.ordenes.configuracion_modelo import CONTROL_HISTORICO, ConfiguracionModeloLocal, cargar_configuracion
from sistema.ordenes.diagnostico_ollama import verificar_almacen


def test_control_historico_y_alternativa_normalizados(tmp_path):
    historico = cargar_configuracion("historico")
    assert historico == CONTROL_HISTORICO
    assert historico.etiqueta == "qwen3.5:2b"
    assert historico.version_runtime == "0.40.19"
    assert historico.cuotas.cuota("correccion") == (45_000, 6800, 320)
    assert historico.cuotas.cuota("revisor", breve=True) == (35_000, 6800, 64)
    ruta = tmp_path / "modelo.json"
    datos = historico.model_dump(mode="json")
    datos.update(modelo="otro", etiqueta="otro:q4", cuantizacion="Q4_K_M", digest="a" * 64, revision="r2")
    ruta.write_text(json.dumps(datos), encoding="utf-8")
    alternativo = cargar_configuracion(str(ruta))
    assert alternativo.referencia_ollama == "sha256-" + "a" * 64
    assert alternativo.huella != historico.huella
    assert ConfiguracionModeloLocal.model_validate_json(alternativo.model_dump_json()).huella == alternativo.huella


@pytest.mark.parametrize("cambios", [
    {"hilos": "1"}, {"gpu": 1}, {"razonamiento": True}, {"hilos": 5}, {"truncate": True},
    {"digest": "g" * 64}, {"etiqueta": "qwen3.5:2b-cloud"}, {"ventana": 4096},
    {"cuotas": {"entrada_total": 1000}}, {"capacidades": ["thinking"]},
])
def test_rechaza_configuracion_insegura_o_incoherente(cambios):
    with pytest.raises(ValidationError):
        ConfiguracionModeloLocal.model_validate_json(json.dumps(CONTROL_HISTORICO.model_dump(mode="json") | cambios))


def test_preflight_local_rechaza_blob_con_mismo_tamano_y_distinto_contenido(tmp_path):
    blobs = tmp_path / "blobs"
    blobs.mkdir()

    def capa(contenido, tipo):
        digest = sha256(contenido).hexdigest()
        (blobs / f"sha256-{digest}").write_bytes(contenido)
        return {"mediaType": tipo, "digest": f"sha256:{digest}", "size": len(contenido)}

    config = capa(b"{}", "application/vnd.docker.container.image.v1+json")
    pesos = capa(b"GGUF", "application/vnd.ollama.image.model")
    manifiesto = capa(json.dumps({"schemaVersion": 2, "config": config, "layers": [pesos]}).encode(),
                      "application/vnd.docker.distribution.manifest.v2+json")
    perfil = ConfiguracionModeloLocal.model_validate(CONTROL_HISTORICO.model_dump() | {
        "digest": manifiesto["digest"].removeprefix("sha256:"), "proyector": None,
    })
    ruta_pesos = blobs / pesos["digest"].replace(":", "-")
    assert verificar_almacen(perfil, tmp_path).manifiesto_por_digest
    ruta_pesos.write_bytes(b"GGUX")
    with pytest.raises(ValueError, match="blob_inconsistente"):
        verificar_almacen(perfil, tmp_path)
