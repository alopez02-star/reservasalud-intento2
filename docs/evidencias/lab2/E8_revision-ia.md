Herramienta: Claude Code (modelo Claude Opus 5.5, subagente sin contexto previo) · Fecha: 03/12/2026 · En un chat (no en el PR), con la instrucción del Paso F.2 sobre `servicio_citas.py` ya con el fix de la Parte E (commit `562d5d4` del primer intento de este laboratorio; el archivo es idéntico al de `8e4bf62` en este repositorio).

# Revisión de código: `servicio_citas.py`

**Veredicto: cambios solicitados (no aprobar).** El módulo funciona en el caso normal, pero tiene cuatro fallos de gravedad alta:

1. Permite reservas solapadas.
2. Permite dobles reservas cuando llegan dos peticiones a la vez.
3. Si falla el SMS, el cliente recibe un error aunque la cita ya está guardada.
4. Expone datos de salud sin comprobar quién los pide.

Además, el diseño impide hacer pruebas sin una base de datos y un SMTP reales, y eso explica el "nadie se atreve a tocarlo" del docstring.

**Lo que está bien:** todas las consultas SQL usan parámetros enlazados (`:p`, `:id`…), así que no veo inyección SQL. La escritura de cada operación va dentro de una sola transacción (`engine.begin()`).

---

## 1. Corrección y concurrencia

### 1.1 Líneas 99-106: solo detecta coincidencia exacta de hora, no solapamiento
- **Regla:** corrección funcional (invariante de negocio: un profesional no puede tener dos citas a la vez).
- **Gravedad:** alta.
- **Problema:** `AND inicio = :i` solo rechaza una cita que empiece a la misma hora exacta. Si una cita de cardiología va de 10:00 a 10:45 y llega otra para las 10:15, la consulta no ve conflicto y asigna el mismo profesional. Lo mismo pasa en dermatología (10:00-10:30 frente a 10:15).
- **Propuesta:** comprobar que los intervalos se cruzan:
  ```sql
  SELECT 1 FROM citas
  WHERE profesional_id = :p AND estado = 'activa'
    AND inicio < :fin AND fin > :inicio
  ```

### 1.2 Líneas 93-119: dos peticiones simultáneas pueden reservar el mismo hueco
- **Regla:** atomicidad e integridad de datos (primero se comprueba y después se escribe, sin bloqueo).
- **Gravedad:** alta.
- **Problema:** con el aislamiento por defecto (READ COMMITTED), dos peticiones simultáneas ven al mismo profesional libre y las dos hacen el INSERT, así que queda reservado dos veces. Ninguna restricción de la base de datos lo impide.
- **Propuesta:** hacer cumplir la regla en la base de datos, por ejemplo:
  ```sql
  CREATE EXTENSION IF NOT EXISTS btree_gist;
  ALTER TABLE citas ADD CONSTRAINT citas_sin_solape
    EXCLUDE USING gist (profesional_id WITH =, tsrange(inicio, fin) WITH &&)
    WHERE (estado = 'activa');
  ```
  Si el INSERT falla por esa restricción (`IntegrityError`), probar con el siguiente profesional o responder 409. Otras opciones: `SELECT ... FOR UPDATE` sobre la fila del profesional, o aislamiento SERIALIZABLE con reintento.

### 1.3 Línea 84: no se validan los microsegundos
- **Regla:** validación incompleta de la entrada.
- **Gravedad:** media.
- **Problema:** se acepta `"2026-12-04T10:00:00.5"`. Esa cita queda guardada a las 10:00:00.500000 y no coincide con la de las 10:00:00, así que hoy permite una doble reserva aunque se cumpla la regla de los 15 minutos.
- **Propuesta:** `if inicio != inicio.replace(minute=inicio.minute, second=0, microsecond=0) or inicio.minute % 15:`. Con 1.1 corregido, el solape lo detectará igualmente, pero la validación debe ser correcta por sí misma.

### 1.4 Línea 77 y líneas 80 y 153: zonas horarias
- **Regla:** robustez y manejo correcto del tiempo.
- **Gravedad:** media.
- **Problema 1:** `fromisoformat` acepta fechas con zona horaria (`"...T10:00:00+01:00"`). La comparación de la línea 80 con `datetime.now()`, que no tiene zona, lanza `TypeError`, que no se captura, y el cliente recibe un 500.
- **Problema 2:** todo se calcula con la hora local del servidor y se guarda en `TIMESTAMP` sin zona. Si el contenedor corre en UTC y la clínica está en Europe/Madrid, las comprobaciones de "pasado", "24 h" y "horario" fallan por 1 o 2 horas.
- **Propuesta:** definir `ZONA = ZoneInfo("Europe/Madrid")`. Las fechas sin zona se interpretan en `ZONA` y las que traen zona se convierten a `ZONA`. Guardar en `TIMESTAMPTZ` y tomar la hora actual de un reloj inyectado (ver 3.3).

### 1.5 Línea 77: entrada `null` o de otro tipo da un 500
- **Regla:** validación de la entrada (fallar con un error controlado).
- **Gravedad:** media.
- **Problema:** si `inicio` llega como `null`, `datos.get("inicio", "")` devuelve `None`, `fromisoformat(None)` lanza `TypeError` (que no se captura) y el cliente recibe un 500. Pasa lo mismo en la línea 73 si `telefono` es un número (`int.replace` → `AttributeError`).
- **Propuesta:** validar la entrada con un modelo Pydantic (`ReservaIn` con `paciente: constr(strip_whitespace=True, min_length=1, max_length=200)`, `telefono: str` y `inicio: datetime`) en la capa HTTP, y que el servicio reciba tipos ya validados.

### 1.6 Líneas 86-91: el horario solo comprueba la hora de inicio
- **Regla:** regla de negocio incompleta y números mágicos.
- **Gravedad:** media.
- **Problema:** se puede reservar cardiología a las 19:30, que termina a las 20:15. Si la consulta cierra a las 20:00, la cita acaba fuera de horario. Tampoco se tienen en cuenta los festivos.
- **Propuesta:** definir las constantes `APERTURA = time(8, 0)` y `CIERRE = time(20, 0)` y validar `inicio.time() >= APERTURA and fin.time() <= CIERRE`. Hay que confirmar con negocio cuál es la hora de cierre real.

### 1.7 Líneas 121-133 y 163-174: el SMS se envía de forma síncrona después del commit
- **Regla:** consistencia y tolerancia a fallos (un efecto externo que ocurre fuera de la transacción).
- **Gravedad:** alta.
- **Problema 1:** la cita ya está guardada cuando se envía el SMS. Si el SMTP falla o tarda más de 10 s, el cliente recibe un 500, cree que la reserva no se hizo y vuelve a intentarlo, con lo que se crea una cita duplicada (no hay clave de idempotencia).
- **Problema 2:** si `send_message` lanza una excepción, `s.quit()` no llega a ejecutarse y la conexión queda abierta.
- **Propuesta:** como mínimo, usar `with smtplib.SMTP(...) as s:` y capturar y registrar (log) el error sin propagarlo. Lo correcto: patrón *outbox* (insertar el aviso en una tabla `notificaciones` dentro de la misma transacción y enviarlo con un worker) o `BackgroundTasks` de FastAPI con reintentos. Añadir además una clave de idempotencia a `reservar`.

### 1.8 Líneas 145-161: cancelación concurrente
- **Regla:** atomicidad (primero se lee y después se actualiza).
- **Gravedad:** baja/media.
- **Problema:** dos cancelaciones simultáneas leen `'activa'`, actualizan las dos y se envían dos SMS.
- **Propuesta:** `UPDATE citas SET estado='cancelada' WHERE id=:id AND estado='activa' AND inicio > :limite RETURNING telefono, especialidad, inicio`. Si no devuelve ninguna fila, consultar el motivo para dar el error adecuado (404 o 409). Otra opción: `SELECT ... FOR UPDATE`.

---

## 2. Seguridad y privacidad

### 2.1 Líneas 143 y 176: no hay autorización (IDOR y exposición de datos de salud)
- **Regla:** OWASP A01 (control de acceso roto); RGPD art. 9 y art. 32 (datos de salud).
- **Gravedad:** alta.
- **Problema:** `cancelar(cita_id)` recibe un id secuencial (`SERIAL`), que además se envía al paciente en el SMS ("Ref. N"). Cualquiera puede probar ids y cancelar citas ajenas. `historial(telefono)` devuelve las especialidades, fechas y profesionales de cualquier teléfono que se pase, y la especialidad es un dato de salud. El servicio no recibe quién hace la petición, así que no puede comprobar nada. Solo he revisado este archivo, no el router: si allí tampoco hay autenticación, la exposición es total.
- **Propuesta:** pasar al servicio la identidad verificada (por ejemplo, un paciente autenticado por OTP enviado por SMS) y filtrar por ella (`WHERE id=:id AND telefono=:tel_verificado`). Usar referencias públicas no adivinables (`UUID`/`secrets.token_urlsafe`) en lugar del id interno. Limitar la frecuencia de peticiones en `historial`.

### 2.2 Líneas 31-34: credenciales escritas en el código
- **Regla:** CWE-798 (credenciales en el código fuente); 12-factor (configuración en el entorno).
- **Gravedad:** alta.
- **Problema:** la URL por defecto lleva usuario y contraseña. Además, si en producción falta `DATABASE_URL`, el servicio se conecta en silencio a `localhost` en lugar de fallar.
- **Propuesta:** `url = os.environ["DATABASE_URL"]` (que falle al arrancar), o una clase `Settings` de `pydantic-settings` sin valor por defecto en producción. Quitar la contraseña del repositorio y cambiarla si ya se ha usado fuera de desarrollo.

### 2.3 Líneas 36-37 y 131: SMTP sin TLS ni autenticación
- **Regla:** confidencialidad en tránsito (RGPD art. 32).
- **Gravedad:** media.
- **Problema:** el mensaje lleva especialidad, fecha y profesional (datos de salud) y se envía en claro a la pasarela.
- **Propuesta:** `starttls()` y `login()` con credenciales sacadas de la configuración. Reducir el contenido del SMS al mínimo ("Tiene una cita el 04/12 a las 10:00. Ref. X") y no incluir la especialidad.

### 2.4 Línea 74: validación de teléfono débil
- **Regla:** validación de la entrada (OWASP ASVS V5).
- **Gravedad:** media.
- **Problema 1:** `lstrip("+")` acepta `"+++600111222"`.
- **Problema 2:** `str.isdigit()` acepta dígitos Unicode (`"²"`, `"٣"`).
- **Problema 3:** no hay longitud máxima, y ese valor se usa como parte local de una dirección de correo (línea 124), que admite como máximo 64 caracteres. El SMTP falla después del commit (ver 1.7).
- **Problema 4:** no se normaliza el formato, así que `"+34600111222"` y `"600111222"` cuentan como pacientes distintos en `historial`.
- **Propuesta:** `re.fullmatch(r"\+?\d{9,15}", tel, flags=re.ASCII)` y normalizar a E.164 (por ejemplo, con `phonenumbers`), en `reservar` y también en `historial`.

### 2.5 Líneas 52-56: datos personales y de salud sin protección
- **Regla:** RGPD (minimización y seguridad del tratamiento).
- **Gravedad:** media.
- **Problema:** `paciente` y `telefono` se guardan en claro, sin límite de longitud y sin ninguna política de retención.
- **Propuesta:** limitar la longitud (`VARCHAR(200)`, `VARCHAR(16)`), cifrar en reposo o a nivel de columna si la normativa lo exige y definir una política de retención.

---

## 3. Diseño (SOLID y arquitectura)

### 3.1 Clase `ServicioCitas` completa (líneas 29-202): responsabilidad única (SRP)
- **Gravedad:** alta.
- **Problema:** una sola clase se ocupa de la configuración, el DDL, la carga inicial de datos, la validación de entrada, las reglas de negocio, la asignación de profesional, la persistencia, la composición del mensaje y el envío SMTP.
- **Propuesta:** separarla en estas piezas:
  - `ReglasAgenda` o `ValidadorReserva`: funciones puras que reciben `inicio`, `especialidad` y `ahora`.
  - `RepositorioCitas`: el SQL.
  - `Notificador` (protocolo) con una implementación `NotificadorSmsPorEmail`.
  - `ServicioCitas`: solo orquesta las anteriores.

### 3.2 Línea 12 (y todos los `raise HTTPException`): inversión de dependencias (DIP) y separación por capas
- **Gravedad:** media.
- **Problema:** la lógica de dominio depende de FastAPI y de los códigos HTTP, así que no se puede reutilizar desde un CLI, un worker o las pruebas sin arrastrar el framework.
- **Propuesta:** crear excepciones de dominio (`ReservaInvalida`, `SinDisponibilidad`, `CitaNoEncontrada`, `CancelacionNoPermitida`) y traducirlas a 422/409/404 con `app.exception_handler` en la capa API.

### 3.3 Líneas 30-38: el constructor hace I/O y crea sus propias dependencias (DIP)
- **Gravedad:** alta (bloquea las pruebas).
- **Problema:** `__init__` crea el engine, lee el entorno y ejecuta DDL. No se le puede pasar un engine de pruebas, un SMTP simulado ni un reloj controlado. Si se instancia en cada petición, además se crea un pool de conexiones nuevo cada vez.
- **Propuesta:**
  ```python
  class ServicioCitas:
      def __init__(self, repo: RepositorioCitas, notificador: Notificador,
                   reloj: Callable[[], datetime] = lambda: datetime.now(ZONA)):
  ```
  Crear el engine una sola vez al arrancar la aplicación y sacar `crear_tablas` de la clase.

### 3.4 Líneas 15 y 88-91: duplicación de conocimiento (DRY) y principio abierto/cerrado (OCP)
- **Gravedad:** media.
- **Problema:** `DURACIONES` ya existe, pero las duraciones se vuelven a escribir en un `if` que da 30 por defecto. Si se añade "pediatría: 20" a `DURACIONES`, la cita durará 30 sin que nadie lo note.
- **Propuesta:** `fin = inicio + timedelta(minutes=DURACIONES[esp])`. A medio plazo, guardar la duración en una tabla `especialidades`.

### 3.5 Líneas 40-65 y 17-26: esquema y carga inicial dentro del código de la aplicación
- **Regla:** gestión del esquema mediante migraciones versionadas.
- **Gravedad:** media.
- **Problema:** `CREATE TABLE IF NOT EXISTS` no permite cambiar el esquema más adelante. Si arrancan dos workers a la vez, los dos ven `count(*) = 0` e insertan los profesionales dos veces, porque no hay `UNIQUE`. Faltan índices (`citas(telefono)`, `citas(profesional_id, inicio)`), un `CHECK (estado IN ('activa','cancelada'))` y un `CHECK (fin > inicio)`. Los nombres de profesionales escritos en el código son datos, no lógica.
- **Propuesta:** usar migraciones con Alembic, incluida la restricción de 1.2. Cargar los datos iniciales en una migración o script aparte con `INSERT ... ON CONFLICT DO NOTHING` sobre un `UNIQUE(nombre, especialidad)`.

### 3.6 Líneas 98-109: estrategia de asignación fija
- **Regla:** OCP y regla de negocio.
- **Gravedad:** baja.
- **Problema:** siempre se elige el profesional libre con el id más bajo, así que la Dra. Ferrer recibe todas las citas de cardiología mientras tenga hueco. El paciente tampoco puede elegir profesional.
- **Propuesta:** extraer una `EstrategiaAsignacion` (menor carga, rotación, preferencia del paciente) que se pueda inyectar.

### 3.7 Líneas 122-133 y 163-174: código duplicado (DRY)
- **Gravedad:** media.
- **Problema:** la construcción y el envío del SMS están copiados en dos sitios, igual que el remitente y el dominio `@sms.reservasalud.test`, que están escritos en el código.
- **Propuesta:** crear `Notificador.enviar(telefono, texto)`, con las plantillas en un único sitio y el remitente y el dominio sacados de la configuración.

### 3.8 Líneas 99-106 y 187-191: consultas N+1
- **Regla:** eficiencia.
- **Gravedad:** baja/media.
- **Problema:** se hace una consulta por profesional y otra por cada cita del historial.
- **Propuesta:** en la reserva, una sola consulta con `NOT EXISTS (... solape ...) ORDER BY ... LIMIT 1 FOR UPDATE SKIP LOCKED`. En el historial, un `JOIN profesionales p ON p.id = c.profesional_id`, con paginación (`LIMIT/OFFSET` o cursor).

### 3.9 Líneas 151-152: estados como texto libre
- **Gravedad:** baja.
- **Problema:** el mensaje "ya estaba cancelada" da por hecho que solo existen dos estados. Si se añade "completada" o "no_presentado", el mensaje será falso.
- **Propuesta:** `class EstadoCita(StrEnum)` y mensajes que dependan del estado real.

---

## 4. Pruebas

### 4.1 Todo el archivo: no hay pruebas y el diseño hace muy difícil escribirlas
- **Gravedad:** alta.
- **Problema:** hoy, para probar cualquier regla hace falta PostgreSQL y un SMTP reales. `datetime.now()` está escrito directamente en el código (líneas 80, 153 y 155), así que las pruebas dependen del día y la hora en que se ejecutan. Las reglas no se pueden probar aisladas.
- **Propuesta:** después de 3.1 y 3.3:
  - Pruebas unitarias con `pytest`, con el reloj inyectado (o `freezegun`) y un `Notificador` falso.
  - Pruebas de integración con `testcontainers[postgres]` para el SQL y la restricción de exclusión.
  - Casos mínimos:
    - **Fechas límite:**
      - Lunes 08:00 válido y 07:45 inválido.
      - 19:30 en cardiología y dermatología (según la regla de 1.6).
      - Sábado y domingo.
      - Minuto 10 (no múltiplo de 15).
      - Microsegundos distintos de cero.
      - Fecha en el pasado.
      - Fecha con zona horaria.
    - **Solapes:**
      - 10:00 frente a 10:15 en cardiología, con el mismo profesional.
      - Las tres cardiólogas ocupadas: 409.
    - **Concurrencia:** N reservas en paralelo para el mismo hueco, de las que solo se guardan tantas como profesionales haya.
    - **Cancelación:**
      - Exactamente 24 h, 23 h 59 min, cita pasada.
      - Cita ya cancelada, id inexistente.
      - Dos cancelaciones simultáneas.
    - **Teléfono:**
      - Con espacios, con `+`, con `+++`, con dígitos Unicode.
      - 8 y 16 dígitos.
    - **Fallo de SMTP:** la cita queda guardada y la respuesta no es un 500, o el aviso queda pendiente en el outbox.
    - **Historial:**
      - Normalización del teléfono.
      - No se devuelven citas de otro paciente (autorización).
    - **Entrada malformada:** `inicio=None`, `telefono=123` (número) dan 422, no 500.

---

## 5. Estilo y mantenibilidad

| Línea(s) | Regla | Gravedad | Propuesta |
|---|---|---|---|
| 67, 143, 176 y todo el archivo | PEP 484 (sin anotaciones de tipo) y PEP 257 (sin docstrings en los métodos) | media | Anotar `reservar(self, datos: ReservaIn) -> CitaOut`, `cancelar(self, cita_id: int) -> None`, `historial(self, telefono: str) -> list[CitaOut]`; usar dataclasses o modelos de salida en lugar de diccionarios; pasar `mypy --strict` en CI. |
| 59, 68, 73, 99, 131, 187 | Nombres poco claros (`n`, `esp`, `tel`, `p`, `s`, `f`) | baja | `num_profesionales`, `especialidad`, `telefono_normalizado`, `profesional`, `smtp`, `fila`. |
| 74, 82, 84, 86, 155 | Números mágicos (9, 5, 15, 8:00, 19:30, 24 h) | baja | Constantes con nombre (`MIN_DIGITOS_TEL`, `INTERVALO_MIN`, `APERTURA`, `CIERRE`, `ANTELACION_CANCELACION`) en un módulo de configuración de la agenda. |
| 127-129, 168-170 | Concatenación de cadenas | baja | f-strings o plantillas: `f"ReservaSalud: cita de {esp} el {inicio:%d/%m/%Y} a las {inicio:%H:%M}…"`. |
| 71 | Validación débil de `paciente` | baja | `paciente.strip()` no vacío y con longitud máxima (se cubre con el modelo Pydantic de 1.5). |
| 78-79 | Se pierde la excepción original | baja | `raise ReservaInvalida("Fecha no válida") from exc`. |
| 1-5 | El docstring habla del historial del código, no de lo que hace | baja | Describir qué hace el módulo y sus invariantes. El historial va en el control de versiones o en un ADR. |
| Todo el archivo | No hay ningún registro (logging) | media | Añadir `logging.getLogger(__name__)` y registrar reservas, cancelaciones y fallos de notificación, sin escribir el teléfono ni el nombre en claro. |
| Todo el archivo | No hay herramientas de calidad automáticas | baja | `ruff` (incluye las reglas de `flake8-bugbear`) y `black`/`ruff format` en pre-commit y en CI. |

---

## Orden recomendado de corrección

1. Restricción de exclusión y consulta de solape (1.1, 1.2, 1.3).
2. Autorización en `cancelar` e `historial` y referencias no adivinables (2.1).
3. Sacar el SMS del flujo síncrono y usar `with smtplib.SMTP` (1.7).
4. Quitar las credenciales del código (2.2).
5. Separar responsabilidades e inyectar dependencias (3.1-3.3), y con eso escribir la batería de pruebas de 4.1.
6. Pydantic, zonas horarias, migraciones con Alembic y limpieza de estilo (1.4-1.6, 3.4-3.9, sección 5).
