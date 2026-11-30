
"""Pruebas del detector local de seguridad."""

import pytest

from sistema.security_detector import (
    detectar_condiciones_inseguras,
)


@pytest.mark.parametrize(
    "frase,codigo",
    [
        ("Hay un chorro de agua a presión", "S1"),
        ("Hay un chorro de agua presión", "S1"),
        ("Sale agua presión en la bomba", "S1"),
        ("Se siente olor a gas", "S2"),
        ("Sale humo de la bomba", "S3"),
        ("Está saliendo humo de la bomba", "S3"),
        ("Hay un operador herido", "S4"),
        ("Hay una persona herida", "S4"),
        ("La persona está lesionada", "S4"),
    ],
)
def test_detectar_condicion_insegura(frase, codigo):
    condiciones = detectar_condiciones_inseguras(frase)

    assert any(
        condicion.codigo == codigo
        for condicion in condiciones
    )


def test_sin_condicion_insegura():
    texto = "La bomba está en reserva, sin novedades"

    condiciones = detectar_condiciones_inseguras(texto)

    assert condiciones == []


def test_detectar_multiples_condiciones():
    texto = "Hay humo en la sala y un operador herido"

    condiciones = detectar_condiciones_inseguras(texto)

    codigos = {condicion.codigo for condicion in condiciones}

    assert codigos == {"S3", "S4"}


@pytest.mark.parametrize(
    "frase",
    [
        "No hay humo en la bomba",
        "No se siente olor a gas",
        "No hay fuego en la sala",
        "No hay un operador herido",
        "No hay una persona herida",
        "La persona no está lesionada",
        "No hay humo ni una persona herida",
        "Hay una persona cansada",
        "No hay un chorro de agua a presión",
        "No hay un chorro de agua presión",
        "No sale agua presión en la bomba",
        "No sale un chorro de agua presión",
        "No sale un chorro de agua a presión",
        "No se observa un chorro de agua presión",
        "No se observa agua presión saliendo por la válvula",
        "No está saliendo humo de la bomba",
        "No sigue saliendo humo",
        "No parece que esté saliendo humo",
        "No veo que esté saliendo humo",
        "No hay fuego ni está saliendo humo de la bomba",
        "Está saliendo agua por el muro y se habla de presión normal",
    ],
)
def test_no_alertar_condiciones_negadas(frase):
    """Una condición negada no debe generar alerta."""

    condiciones = detectar_condiciones_inseguras(frase)

    assert condiciones == []


def test_alertar_solo_condicion_afirmativa():
    texto = "Hay humo en la bomba, pero no hay un operador herido"

    condiciones = detectar_condiciones_inseguras(texto)

    codigos = {condicion.codigo for condicion in condiciones}

    assert codigos == {"S3"}


@pytest.mark.parametrize(
    "frase,esperados",
    [
        ("No hay humo en la entrada y hay humo en la sala", {"S3"}),
        ("No hay humo ni olor a gas", set()),
        ("No hay humo ni hay olor a gas", set()),
        ("No se siente olor a gas", set()),
        ("No hay humo en la entrada, pero hay humo en la sala", {"S3"}),
        ("No hay humo ni olor a gas, pero hay fuego en la sala", {"S3"}),
        ("No sigue saliendo humo, pero hay fuego", {"S3"}),
        ("No hay un chorro de agua presión, pero sale agua presión", {"S1"}),
        ("Hay humo en la sala y no hay humo en la entrada", {"S3"}),
        ("Sale agua a presión para todos lados", {"S1"}),
        ("No hay humo ni olor a gas, pero sale agua a presión", {"S1"}),
    ],
)
def test_negaciones_coordinadas_y_coincidencias_posteriores(frase, esperados):
    condiciones = detectar_condiciones_inseguras(frase)

    assert {condicion.codigo for condicion in condiciones} == esperados
