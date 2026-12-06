# Bitácora del Lab 2 · ReservaSalud

Una entrada por sesión: qué hice, qué medí, qué me bloqueó y cómo lo resolví.
Las cifras que pide la guía se copian aquí; el anexo de evidencias las referencia.

## Sesión 1 (Partes 0 a C)

### Parte 0 · Equipo

Versiones comprobadas en Ubuntu 24.04 (WSL2):

- `python3 --version` → Python 3.12.3
- `git --version` → git 2.43.0
- `gh --version` → gh 2.106.0
- `make --version` → GNU Make 4.3
- `docker --version` → Docker 29.8.2
- `docker compose version` → Docker Compose v5.5.1

`docker ps -a --filter name=oralab-26ai`:

```
CONTAINER ID   IMAGE                                                COMMAND                  CREATED       STATUS                    PORTS                    NAMES
e38ca20e9401   container-registry.oracle.com/database/free:latest   "/bin/bash -c $SCRIP…"   6 weeks ago   Exited (255) 5 days ago   0.0.0.0:1521->1521/tcp   oralab-26ai
```

En la lista aparece oralab-26ai con estado Exited (255) 5 days ago: es el contenedor que creé en Bases de Datos con Docker Desktop, y está parado, no borrado. Que Ubuntu lo vea significa que usa el Docker de Docker Desktop a través de WSL, y por eso no instalo Docker Engine dentro de Ubuntu: ese otro Docker ocultaría este contenedor.

**Docker Compose:** tengo la versión 5.5.1, que cumple el mínimo de la 2.x. La guía pide la 2.x o posterior porque `docker compose` (plugin, con espacio) sustituyó al antiguo `docker-compose` (v1), que ya no tiene soporte. Lo necesita el `compose.yaml` del proyecto, que usa `healthcheck` y `depends_on` con `condition: service_healthy` para que la API espere a que PostgreSQL esté sano.

### Parte A · Repositorio en GitHub

- Repositorio público `alopez02-star/reservasalud`, con los 15 commits del equipo fundador y la etiqueta `lab2-inicio`.
- Cambios por Issue → rama → PR: #2 (plantilla de PR), #4 (Dependabot) y #5 (carpeta de evidencias, E1, E2 y E2b).
- Revisor: la cuenta `Tubolimones`.
- Regla `main protegida` activa, sin excepciones. El push directo a `main` queda rechazado (E2, GH013, salida 1) y el ruleset aparece activo en la API (E2b).

### Parte B · Puesta en marcha

**Errata de la guía:** los puertos reales son 18000 (API y `/docs`) y 18025 (Mailpit), no 8000 y 8025
(`compose.yaml` usa «estándar + 10000»). Lo he tenido en cuenta en la orden de la E3.

**B.1.** `make entorno` y `make arrancar` correctos. Los tres contenedores arriba (PostgreSQL y Mailpit en
estado healthy). `GET /salud` → `{"estado":"ok"}`.

**B.2.** Reserva 1 desde el formulario de `/docs`: respuesta 201, cardiología de 10:00 a 10:45. Reserva 2 e
historial con curl: dermatología de 10:00 a 10:30. Tres SMS visibles en Mailpit (E3: `E3_20261206T214821Z.txt`).
Fechas usadas: 09/12 y 10/12/2026.

**B.3 · Reglas de negocio** (leídas en `servicio_citas.py`)

`reservar`:

- Especialidad que no es cardiología, dermatología ni medicina general → 422 «Especialidad desconocida»
- Falta paciente o teléfono → 422 «Faltan datos del paciente»
- Teléfono con menos de 9 dígitos o con caracteres que no son dígitos → 422 «Teléfono no válido»
- Fecha ilegible → 422 «Fecha no válida»
- Fecha anterior a ahora → 422 «No se puede reservar en el pasado»
- Sábado o domingo → 422 «La consulta no abre en fin de semana»
- Minutos distintos de 00, 15, 30 o 45 → 422 «Las citas empiezan cada 15 minutos»
- Antes de las 08:00 o después de las 19:30 → 422 «Fuera del horario de consulta»
- Todos los profesionales de la especialidad ocupados a esa hora → 409 «No hay profesionales libres»
- Duración: 45 min en cardiología, 30 min en las demás. Se asigna el primer profesional libre por orden de id.

`cancelar`:

- La cita no existe → 404 «La cita no existe»
- Ya estaba cancelada → 409 «La cita ya estaba cancelada»
- La cita ya ha pasado → 409 «La cita ya ha pasado»
- Faltan menos de 24 horas → 409 «Solo se puede cancelar con 24 horas de antelación»

Rechazos que probé en `/docs` (`POST /citas`):

1. Sábado: `{"especialidad":"cardiologia","paciente":"Paciente Prueba","telefono":"600123456","inicio":"2026-12-12T10:00:00"}`
   → 422 «La consulta no abre en fin de semana».
2. Hora que no es múltiplo de 15: el mismo cuerpo con `"inicio":"2026-12-09T10:10:00"` → 422 «Las citas empiezan cada 15 minutos».
3. Fuera de horario: el mismo cuerpo con `"inicio":"2026-12-09T20:00:00"` → 422 «Fuera del horario de consulta».
4. Especialidad que no existe: el mismo cuerpo con `"especialidad":"traumatologia"` y `"inicio":"2026-12-09T10:00:00"` → 422 «Especialidad desconocida».

Cuatro motivos distintos, los cuatro con el mismo código 422: la API distingue el error por el mensaje, no por el código.
(Los 409 de `cancelar` y de «No hay profesionales libres» no los he probado aún: los caracterizaré en la Parte E.)

**B.4 · Mapa de componentes**

Me han salido **tres** flechas rojas: de `ServicioCitas` a PostgreSQL (`create_engine` y el SQL), a Mailpit
(`smtplib.SMTP`) y al reloj del sistema (`datetime.now()`). Como `ServicioCitas` crea él mismo esas
dependencias, no puedo probar `reservar` sin Docker: necesita un PostgreSQL y un servidor SMTP reales, y las reglas
de fecha dependen de la hora a la que se ejecute la prueba.

Dibujo (las flechas con `==>` van en rojo):

```
navegador / curl --> main.py --> ServicioCitas ==> PostgreSQL      (create_engine + SQL)
                                      |        ==> Mailpit (SMTP)  (smtplib.SMTP)
                                      |        ==> reloj del sistema (datetime.now())
```

Las flechas del navegador a `main.py` y de `main.py` a `ServicioCitas` son Python puro y van en negro.

### Parte C · Diagnóstico

**C.1 · SonarQube Cloud, línea base de `main`** (proyecto `alopez02-star_reservasalud`, código nuevo: Previous version; E4)

| Medida | Valor | Qué me dice |
|---|---|---|
| Lines of Code | 431 | El proyecto es pequeño: cualquier cifra de deuda hay que leerla en relación con ese tamaño. |
| Maintainability rating y número de issues | A; 35 issues (28 de mantenibilidad y 7 de seguridad) | La nota A engaña: 27 de los 28 son de los scripts de shell del laboratorio; en el código Python solo hay uno, y es crítico (complejidad cognitiva 18 en `reservar`, máximo 15). |
| Technical Debt | 89 min (1 h 29 min) | Lo que SonarQube estima que costaría corregir los problemas de mantenibilidad. |
| Technical Debt Ratio | 0,7 % | Deuda frente al coste estimado de escribir el código de nuevo; por debajo del 5 % da la nota A. |
| Security issues y Security Hotspots | 7 vulnerabilidades (3 bloqueantes) y 0 hotspots | Las bloqueantes son la inyección SQL en `historial()` y la contraseña de PostgreSQL escrita en `compose.yaml` y en `servicio_citas.py`. Que la nota de mantenibilidad sea A no dice nada de la seguridad. |
| Duplications | 0,0 % | No hay código copiado y pegado. |

**C.2 · Ruff y complejidad ciclomática**

`ruff check src` encuentra un único problema: B904 en `servicio_citas.py:79` (se lanza `HTTPException` dentro de un `except ValueError` sin `from err` ni `from None`).

V(G) de `cancelar`, a mano:

1. Pregunta: cuántos caminos independientes tiene `cancelar` y cuántas pruebas necesita como mínimo.
2. Datos: los predicados de `cancelar`. No tiene `for`, `while` ni `except`; el `with` no es una decisión y los `raise` son consecuencia de un `if`.
3. Fórmula: V(G) = P + 1.
4. Sustitución: hay 4 `if` (la cita no existe, ya cancelada, ya ha pasado, menos de 24 horas), así que P = 4 y V(G) = 4 + 1 = 5.
5. Comprobación: Ruff da `cancelar` con 5, igual que mi cálculo.
6. Interpretación: `cancelar` necesita al menos 5 pruebas. Sin controlar el reloj puedo escribir de forma fiable 3: la cita que no existe, la cita ya cancelada y la cancelación correcta de una cita lejana. Las otras 2 («ya ha pasado» y «menos de 24 horas») comparan con `datetime.now()`: una cita en el pasado no se puede crear con `reservar`, y una cita a menos de 24 horas depende de la hora a la que se ejecute la prueba.

Ruff para el resto de funciones de `servicio_citas.py`: `reservar` 13, `cancelar` 5, `crear_tablas` 3, `historial` 2 (`__init__` 1). En `main.py` todas las funciones tienen V(G) 1.

Umbral que propondría para el código nuevo: V(G) máxima de 10, que es el valor por defecto de Ruff y el límite clásico de McCabe. Con 10 una función todavía se puede probar con un número razonable de casos; `reservar`, con 13, ya lo supera y es la que más cuesta probar.

**C.3 · Hotspots y bus factor**

| Archivo | Cambios (commits) | Suma de V(G) de sus funciones | Cambios × V(G) |
|---|---|---|---|
| `src/citas_api/servicio_citas.py` | 10 | 24 (13 + 5 + 3 + 2 + 1) | 240 |
| `src/citas_api/main.py` | 3 | 5 (5 funciones de V(G) 1) | 15 |

El hotspot es `servicio_citas.py`: 240 frente a 15, 16 veces la puntuación de `main.py`. Es el archivo que más cambia y el más complejo a la vez.

Bus factor: de los 10 commits que tocan `servicio_citas.py`, 8 son de Marta Ruiz (80 %) y 2 de Óscar Lema. Casi todo el conocimiento del archivo más delicado está en una sola persona: si Marta se va o no está disponible, nadie más conoce bien las reglas de negocio, y cualquier cambio será más lento y más arriesgado.

Conventional Commits: 4 de los 15 mensajes del equipo fundador siguen el formato (`chore:`, `feat(dominio):`, `docs:` y `fix:`). Los otros 11 son mensajes libres, como «hotfix horario hasta 19:30» o «wip justificantes».

**C.4 · Ratio de deuda técnica**

1. Pregunta: qué proporción del coste de escribir citas-api habría que invertir para eliminar su deuda técnica, y qué calificación le corresponde.
2. Datos (C.1): L = 431 líneas; D = 89 min (1 h 29 min, menos de un día, así que no hay que convertir días de 8 h); c = 30 min/línea.
3. Fórmula: Ratio = D / (c × L).
4. Sustitución: Ratio = 89 min / (30 min/línea × 431 líneas) = 89 / 12 930 = 0,0069 = 0,69 %.
5. Comprobación: redondeado da 0,7 %, igual que el Technical Debt Ratio de SonarQube (`sqale_debt_ratio` = 0.7 en la E4). Está entre 0 % (sin deuda) y 100 % (tan caro como rehacerlo).
6. Interpretación: 0,69 % es menor que el 5 %, así que la calificación de mantenibilidad es A. Esa A no refleja el miedo del equipo a tocar el código. Lo que he visto en C.2 y C.3 dice lo contrario: `reservar` tiene V(G) 13, `servicio_citas.py` es un hotspot 16 veces mayor que `main.py`, el 80 % de sus cambios son de una sola persona y `ServicioCitas` no se puede probar sin Docker. Además, 27 de los 28 problemas que suman esa deuda están en los scripts de shell, no en el código de la aplicación. El ratio solo cuenta reglas de code smells, no el diseño ni el historial, por eso hace falta combinar varias métricas.

**C.5 · Inyección SQL en el historial**

`historial()` construye la consulta con una f-string: `f" WHERE telefono = '{tel}' ORDER BY inicio"`. El teléfono llega de la URL y se pega dentro del SQL sin parámetros.

Prueba contra mi API local (puerto 18000, no 8000):

- `curl -s "localhost:18000/pacientes/600111333/citas"` devuelve 1 cita, la del paciente pedido.
- `curl -s "localhost:18000/pacientes/x'%20OR%20'1'='1/citas"` devuelve las 3 citas de la base de datos, de pacientes distintos.

Cualquiera puede leer las citas de todos los pacientes: son datos de salud, categoría especial del RGPD.

Lo he documentado en un aviso de seguridad privado (Security, Advisories, borrador GHSA-c62x-c9c7-wpr6), sin el ataque detallado.

Severidad asignada: crítica. Por CVSS 3.1 lo demostrado (AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:N/A:N) da 7,5, alta, pero la subo a crítica porque no hace falta autenticarse, el ataque es trivial y lo que se filtra son datos de salud de terceros, cuya fuga obliga a notificar a la autoridad de protección de datos.

Plazo según el plan de ReservaSalud (crítica 48 h, alta 7 días): 48 horas.

SonarQube sí la detectó en C.1: es una vulnerabilidad de severidad Blocker, regla `pythonsecurity:S3649` («SQL Injection via HTTP request»), en `servicio_citas.py:179`. Pero quedaba escondida: el proyecto sale con nota A en mantenibilidad y la vulnerabilidad es solo una de las 7 de seguridad, junto a avisos menores como el de STARTTLS. Si solo miras la nota, no la ves.

## Sesión 2 (Partes D a F)

## Sesión 3 (Partes G y H)

## Sesión 4 (Partes I y J)
