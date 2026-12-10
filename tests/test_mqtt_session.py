from sistema.mqtt_session import sesion_durable


def test_sesion_nueva_estable_y_separada(tmp_path):
    a = tmp_path / "a.sqlite3"
    b = tmp_path / "b.sqlite3"
    primera = sesion_durable(a)
    assert primera and sesion_durable(a) == primera
    assert sesion_durable(b) not in (None, primera)


def test_base_existente_conserva_sesion_anterior(tmp_path):
    ruta = tmp_path / "anterior.sqlite3"
    ruta.touch()
    assert sesion_durable(ruta) is None
    assert sesion_durable(ruta) is None
