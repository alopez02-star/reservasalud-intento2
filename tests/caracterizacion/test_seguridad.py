from tests.caracterizacion.conftest import solicitud


def test_historial_no_es_vulnerable_a_inyeccion_sql(cliente):
    cliente.post("/citas", json=solicitud(telefono="+34600111222"))
    r = cliente.get("/pacientes/x' OR '1'='1/citas")
    assert r.status_code == 200
    assert r.json() == []
