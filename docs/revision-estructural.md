# Revisión estructural de `servicio_citas.py` y auditoría de la revisión con IA (Parte F)

## F.1 · Mi revisión estructural

Líneas de `main` en `8e4bf62` (después del fix de la Parte E).

| Smell o principio | Dónde (línea) | Severidad | Comentario con Conventional Comments |
|---|---|---|---|
| SRP | `ServicioCitas` (29–198) | Alta | `issue (blocking):` la clase valida, decide la asignación, persiste en PostgreSQL, envía SMS y devuelve errores HTTP. Son cinco motivos para cambiar en una sola clase. Propongo separar dominio, casos de uso y adaptadores (ADR-0001). |
| DIP | `__init__` (35), `reservar` (80, 131), `cancelar` (153, 155, 172) | Alta | `issue (blocking):` el servicio crea él mismo sus dependencias: `create_engine`, `smtplib.SMTP` y `datetime.now()`. No se pueden sustituir por dobles, así que no hay prueba posible sin Docker y la regla de las 24 h no se puede probar de forma determinista (Parte E.4). Propongo puertos para el repositorio, el notificador y el reloj, inyectados desde fuera. |
| OCP · dos fuentes de verdad | `DURACIONES` (15) frente a `reservar` (88–91) | Media | `issue (non-blocking):` la duración está en `DURACIONES` y además fija en un `if esp == "cardiologia"` con 45 y 30. Si mañana se añade una especialidad de 60 minutos, hay que tocar los dos sitios, y si solo se cambia el diccionario, `/especialidades` diría 60 y la cita duraría 30. Propongo calcular `fin` con `DURACIONES[esp]`. |
| DRY · código duplicado | `reservar` (122–134) y `cancelar` (163–175) | Media | `suggestion (non-blocking):` el envío del SMS (crear `EmailMessage`, poner remitente y destinatario, abrir `smtplib.SMTP`, enviar y cerrar) está copiado en los dos métodos. Propongo un único notificador (adaptador SMTP) con un método por tipo de aviso. |
| Capa que conoce HTTP | `reservar` (70–111), `cancelar` (150–156) | Media | `issue (non-blocking):` la lógica de negocio lanza `HTTPException` de FastAPI. El dominio queda atado al framework web y no se puede reutilizar desde otro canal (por ejemplo, un proceso por lotes). Propongo excepciones de dominio propias que la capa API traduzca a 404, 409 y 422. |
| Consultas N+1 | `historial` (186–191) | Baja | `nitpick (non-blocking):` por cada cita del historial se lanza otra consulta para el nombre del profesional. Con un JOIN bastaría una sola consulta. No es urgente con pocos datos. |

Las dos primeras filas bloquean: son las que impiden probar sin infraestructura (RC-3 del plan). La primera es el ejemplo que da la guía.

## F.3 · Auditoría de la revisión de la IA

La revisión completa de la IA, sin retocar, está en [`E8_revision-ia.md`](evidencias/lab2/E8_revision-ia.md).

Las comprobaciones se hicieron el 03/12/2026, en el primer intento de este laboratorio, contra la API local (`TestClient`, datos ficticios) y con las pruebas de caracterización de la Parte E. El guion de comprobación no va al repositorio.

| Comentario de la IA (resumido) | Clasificación | Prueba que lo demuestra |
|---|---|---|
| 1.1 Solo detecta la misma hora de inicio, no el solapamiento (cardiología 10:00 y 10:15 van a la misma profesional) | Correcto | `test_cardiologia_10_00_y_10_15_van_a_la_misma_profesional` (Parte E) e Issue #12 |
| 1.3 No se validan los microsegundos: `10:00:00.5` permite una doble reserva | Correcto | Con los dos dermatólogos ocupados a las 10:00, `POST /citas` con `...T10:00:00.5` → 201 y asigna otra vez al Dr. Pablo Santos. La línea 84 solo mira `minute` y `second` |
| 1.4 Una fecha con zona horaria hace que la comparación con `datetime.now()` lance `TypeError` y dé un 500 | Correcto | `POST /citas` con `...T10:00:00+01:00` → 500 |
| 1.5 `inicio = null` o `telefono` numérico dan un 500 | Alucinación | `POST /citas` con `inicio: null` → 422 y con `telefono: 600111222` → 422 (`string_type`). El modelo `SolicitudCita` de `main.py` declara los campos como `str` y Pydantic rechaza la petición antes de llegar al servicio. La IA solo vio un archivo y afirmó un 500 que no ocurre |
| 2.4 La validación del teléfono acepta `+++600111222` y dígitos Unicode, y no normaliza el formato | Correcto | `POST /citas` con `+++600111222` → 201; `"²".isdigit()` → `True`; una cita con `600111222` no aparece en el historial de `+34600111222` (0 frente a 1) |
| 2.2 Credenciales escritas en el código (líneas 31-34) | Correcto | Líneas 31-34 de `servicio_citas.py`; SonarQube Cloud también la marcó como bloqueante en la Parte C (E4) |
| 3.4 La duración está duplicada: `DURACIONES` y el `if` de las líneas 88-91 | Correcto | Líneas 15 y 88-91; `test_especialidades_con_su_duracion` fija 45/30/30 mientras `reservar` usa su propio 45/30 |
| 3.6 Siempre se elige al profesional con el id más bajo, así que la Dra. Ferrer recibe todas las citas de cardiología mientras tenga hueco | Correcto, pero la propuesta es discutible | `test_cardiologia_dura_45_minutos` y `test_hora_ocupada_asigna_el_siguiente_profesional`. Que eso sea un problema (y una `EstrategiaAsignacion` inyectable) depende del negocio; hoy es el comportamiento caracterizado |
| 1.2 Dos reservas simultáneas pueden reservar el mismo hueco | Discutible | Es cierto en teoría (lectura y escritura sin bloqueo, sin restricción en la tabla), pero no lo he reproducido; la restricción `EXCLUDE USING gist` que propone cambia el esquema y va más allá de este laboratorio |
| «No veo inyección SQL» | Correcto (para esta versión) | La IA revisó el código ya corregido (idéntico al de `8e4bf62`); E7b. Sobre la versión 0.9 habría tenido que verla: lo dejo anotado como limitación de cuándo se pidió la revisión |
| 5 · Validación débil de `paciente` (solo espacios) | Correcto | `POST /citas` con `paciente: "   "` → 201 |

## Comparación de las dos revisiones

- **Lo que encontré yo y la IA también:** SRP, DIP (dependencias creadas dentro del servicio), duración duplicada, envío de SMS duplicado, `HTTPException` en la lógica de negocio y consultas N+1. Todo lo de mi tabla aparece también en la suya.
- **Lo que vio la IA y yo no:** microsegundos, zonas horarias, teléfonos con `+++` o dígitos Unicode, concurrencia, SMS fuera de la transacción, autorización (IDOR) y migraciones. Va mucho más allá del diseño.
- **¿Detectó la inyección SQL?** No, porque la revisión se hizo sobre el código ya corregido. Para comprobarlo habría que repetirla sobre la versión 0.9.
- **Coste de comprobarlo:** sin las pruebas de caracterización, cada afirmación me habría obligado a levantar la API y probar a mano. Con ellas, varias se confirmaron solo con mirar qué prueba ya lo fija, y la alucinación (1.5) se desmontó con una sola petición.
- **Aviso de honestidad:** mi tabla de F.1 parte de un borrador preparado también con IA (Claude Code), y la revisión de F.2 es del mismo modelo, aunque en una sesión sin acceso a ese borrador. Por eso las dos coinciden tanto en diseño. La tabla, la revisión de la IA (E8) y esta auditoría son las del primer intento de este laboratorio: el código revisado es idéntico línea por línea, así que las líneas citadas y las pruebas siguen valiendo.
