"""Caracterización de la reserva (Parte E.2): fija lo que POST /citas hace hoy."""

from datetime import datetime, timedelta

import pytest

from tests.caracterizacion.conftest import dia_laborable, solicitud


def test_cardiologia_dura_45_minutos(cliente):
    inicio = dia_laborable(hora=9)

    r = cliente.post(
        "/citas", json=solicitud(especialidad="cardiologia", inicio=inicio.isoformat())
    )

    assert r.status_code == 201
    assert r.json()["fin"] == inicio.replace(minute=45).isoformat()
    assert r.json()["profesional"] == "Dra. Lucía Ferrer"


def test_hora_ocupada_asigna_el_siguiente_profesional(cliente):
    inicio = dia_laborable(hora=11).isoformat()

    r1 = cliente.post("/citas", json=solicitud(inicio=inicio))
    r2 = cliente.post("/citas", json=solicitud(inicio=inicio, paciente="Paciente Prueba Dos"))

    assert r1.status_code == 201
    assert r2.status_code == 201
    assert [r1.json()["profesional"], r2.json()["profesional"]] == [
        "Dr. Pablo Santos",
        "Dra. Elena Vidal",
    ]


def test_todos_los_profesionales_ocupados_devuelve_409(cliente, buzon_sms):
    inicio = dia_laborable(hora=12).isoformat()
    cliente.post("/citas", json=solicitud(inicio=inicio))
    cliente.post("/citas", json=solicitud(inicio=inicio))

    r = cliente.post("/citas", json=solicitud(inicio=inicio))

    assert r.status_code == 409
    assert r.json() == {"detail": "No hay profesionales libres"}
    assert len(buzon_sms.mensajes()) == 2


def test_telefono_con_espacios_se_normaliza(cliente, buzon_sms):
    r = cliente.post("/citas", json=solicitud(telefono="+34 600 111 222"))

    assert r.status_code == 201
    assert buzon_sms.mensajes()[0]["para"] == "34600111222@sms.reservasalud.test"


def test_texto_exacto_del_sms_de_confirmacion(cliente, buzon_sms):
    inicio = dia_laborable(hora=10, minuto=30)

    r = cliente.post("/citas", json=solicitud(inicio=inicio.isoformat()))

    assert r.status_code == 201
    sms = buzon_sms.mensajes()
    assert len(sms) == 1
    assert sms[0]["asunto"] == "Cita confirmada"
    assert sms[0]["texto"] == (
        "ReservaSalud: cita de dermatologia el "
        + inicio.strftime("%d/%m/%Y")
        + " a las 10:30 con Dr. Pablo Santos. Ref. 1"
    )


@pytest.mark.parametrize(
    ("cambios", "detalle"),
    [
        ({"especialidad": "traumatologia"}, "Especialidad desconocida"),
        ({"paciente": ""}, "Faltan datos del paciente"),
        ({"telefono": "60011"}, "Teléfono no válido"),
        ({"telefono": "600-111-222"}, "Teléfono no válido"),
        ({"inicio": "mañana a las diez"}, "Fecha no válida"),
        (
            {"inicio": (datetime.now() - timedelta(days=1)).replace(microsecond=0).isoformat()},
            "No se puede reservar en el pasado",
        ),
    ],
    ids=[
        "especialidad-desconocida",
        "paciente-vacio",
        "telefono-corto",
        "telefono-con-guiones",
        "fecha-ilegible",
        "fecha-pasada",
    ],
)
def test_datos_no_validos_devuelven_422_sin_sms(cliente, buzon_sms, cambios, detalle):
    r = cliente.post("/citas", json=solicitud(**cambios))

    assert r.status_code == 422
    assert r.json() == {"detail": detalle}
    assert buzon_sms.mensajes() == []


def test_cardiologia_10_00_y_10_15_van_a_la_misma_profesional(cliente):
    # Comportamiento actual, que parece un error: la cita de las 10:00 dura 45 minutos
    # (hasta las 10:45), pero la de las 10:15 se asigna a la misma profesional porque
    # la comprobación de «ocupado» solo compara la hora de inicio, no el solapamiento.
    # Se fija tal cual; se describe en un Issue y no se corrige en este laboratorio.
    primera = dia_laborable(hora=10)
    segunda = dia_laborable(hora=10, minuto=15)

    r1 = cliente.post(
        "/citas", json=solicitud(especialidad="cardiologia", inicio=primera.isoformat())
    )
    r2 = cliente.post(
        "/citas", json=solicitud(especialidad="cardiologia", inicio=segunda.isoformat())
    )

    assert r1.status_code == 201
    assert r2.status_code == 201
    assert r1.json()["profesional"] == "Dra. Lucía Ferrer"
    assert r2.json()["profesional"] == "Dra. Lucía Ferrer"
