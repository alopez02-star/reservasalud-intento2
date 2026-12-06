"""Caracterización del horario (Parte E.3): partición de equivalencia y valores límite."""

from datetime import timedelta

import pytest

from tests.caracterizacion.conftest import dia_laborable, solicitud

FUERA = "Fuera del horario de consulta"
CADA_15 = "Las citas empiezan cada 15 minutos"


@pytest.mark.parametrize(
    ("hora", "minuto", "detalle"),
    [
        # Clases de equivalencia (un representante de cada una)
        (6, 0, FUERA),  # antes de la apertura
        (12, 0, None),  # dentro del horario, múltiplo de 15
        (21, 0, FUERA),  # después del último inicio permitido
        (10, 10, CADA_15),  # minuto que no es múltiplo de 15
        # Valores límite de la apertura (08:00, paso de 15 min)
        (7, 45, FUERA),
        (8, 0, None),
        (8, 15, None),
        # Valores límite del último inicio (19:30, paso de 15 min)
        (19, 15, None),
        (19, 30, None),
        (19, 45, FUERA),
    ],
    ids=["06:00", "12:00", "21:00", "10:10", "07:45", "08:00", "08:15", "19:15", "19:30", "19:45"],
)
def test_hora_de_inicio(cliente, hora, minuto, detalle):
    inicio = dia_laborable(hora=hora, minuto=minuto)

    r = cliente.post("/citas", json=solicitud(inicio=inicio.isoformat()))

    if detalle is None:
        assert r.status_code == 201
    else:
        assert r.status_code == 422
        assert r.json() == {"detail": detalle}


def test_fin_de_semana_devuelve_422(cliente, buzon_sms):
    d = dia_laborable(dias_vista=14)
    sabado = d + timedelta(days=5 - d.weekday())

    r = cliente.post("/citas", json=solicitud(inicio=sabado.isoformat()))

    assert r.status_code == 422
    assert r.json() == {"detail": "La consulta no abre en fin de semana"}
    assert buzon_sms.mensajes() == []


def test_cardiologia_a_las_19_30_termina_a_las_20_15(cliente):
    # Pregunta incómoda: la API acepta la cita aunque termine después de la hora de
    # cierre (el horario solo comprueba la hora de inicio). Se fija tal cual.
    inicio = dia_laborable(hora=19, minuto=30)

    r = cliente.post(
        "/citas", json=solicitud(especialidad="cardiologia", inicio=inicio.isoformat())
    )

    assert r.status_code == 201
    assert r.json()["fin"] == inicio.replace(hour=20, minute=15).isoformat()
