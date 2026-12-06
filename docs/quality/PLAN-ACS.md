# Plan de ACS · ReservaSalud · citas-api · v0.1

<!--
Estructura de las diapositivas 3.8.3 (contenido mínimo de cada sección) y 3.8.4
(extracto del plan v3.2 de ReservaSalud) del Tema 3.
Este documento explica el QUÉ y el PORQUÉ. El CÓMO ejecutable vive en el repositorio:
.github/workflows/, .pre-commit-config.yaml, pyproject.toml, sonar-project.properties...
Cada cambio de este plan se hace por Pull Request, como el código.
-->

| Versión | Fecha | Autor | Cambios |
|---|---|---|---|
| 0.0 | — | — | Plantilla vacía |
| 0.1 | 2026-12-06 | E041 | Primera versión: alcance, línea base de la Parte C, requisitos RC-1 a RC-6, normativa, roles, DoD, inicio de la estrategia de pruebas, gates G0 a G6, plazos de seguridad, métricas, riesgos y revisión |

## 1. Propósito, alcance y contexto  ·  Lab 2

**Producto.** citas-api es la API de ReservaSalud para reservar, cancelar y consultar citas médicas (cardiología, dermatología y medicina general). Guarda las citas en PostgreSQL y avisa al paciente por SMS a través de una pasarela de correo. Versión de partida: 0.9, escrita por tres personas en un fin de semana.

**Usuarios.** Pacientes (reservan y cancelan por la web o la app), personal de recepción y, en el futuro, la IA de sugerencia de huecos.

**Línea base (Parte C, 02/12/2026, rama `main`).**

| Medida | Valor | Fuente |
|---|---|---|
| Líneas de código | 431 | SonarQube Cloud (E4) |
| Calificación de mantenibilidad | A, ratio de deuda 0,7 % (89 min) | SonarQube Cloud (E4) |
| Vulnerabilidades | 7 (3 bloqueantes: inyección SQL en `historial()` y contraseña de PostgreSQL en el código) | SonarQube Cloud (E4) |
| V(G) máxima | 13 (`reservar`) | Ruff C901 (E5) |
| Hotspot | `servicio_citas.py`: 10 cambios × V(G) 24 = 240, frente a 15 de `main.py` | Git y Ruff (E5) |
| Bus factor de `servicio_citas.py` | 80 % de los cambios de una sola persona | `git shortlog` (E5) |
| Pruebas | Ninguna que se ejecute sin Docker; `ServicioCitas` depende de PostgreSQL, SMTP y el reloj | Mapa de componentes (B.4) |
| Commits con Conventional Commits | 4 de 15 | `git log` |

**Características críticas (ISO/IEC 25010:2023).** Seguridad, fiabilidad e interacción, como en el plan de ReservaSalud, y además mantenibilidad, porque es lo que el diagnóstico muestra que falla: el código es pequeño pero nadie se atreve a tocarlo.

**Requisitos de calidad medibles (GQM).**

| ID | Característica · subcaracterística | Requisito medible | Cómo se mide (evidencia) |
|---|---|---|---|
| RC-1 | Seguridad · Confidencialidad | 0 vulnerabilidades altas o críticas abiertas más allá del plazo de §8 | Semgrep y Trivy en G1, SonarQube Cloud en G2 |
| RC-2 | Mantenibilidad · Modularidad | 0 contratos de arquitectura rotos en `main` | import-linter en G0 y G1 |
| RC-3 | Mantenibilidad · Capacidad para ser probado | Las reglas de negocio de `reservar` y `cancelar` se prueban sin Docker: la suite de pruebas unitarias del dominio pasa sin PostgreSQL ni SMTP y en menos de 10 s | pytest en G1 (job sin servicios); tiempo en el registro del job |
| RC-4 | Mantenibilidad · Analizabilidad | Ninguna función nueva o modificada con V(G) mayor que 10 | Ruff C901 con `max-complexity = 10` en G0 y G1 |
| RC-5 | Mantenibilidad · Capacidad para ser modificado | Código nuevo con ratio de deuda ≤ 5 % y cobertura ≥ 80 % | Quality gate «Sonar way» en G2 |
| RC-6 | Fiabilidad · Disponibilidad (no medible todavía: Lab 5) | Borrador de SLO de «Reservar cita»: 99,5 % de las peticiones correctas y p95 de latencia < 500 ms en una ventana de 28 días | Se medirá en el Lab 5 con métricas de producción; hoy no hay entorno ni observabilidad |

Justificación de los umbrales con la línea base: V(G) ≤ 10 es el límite clásico de McCabe y deja fuera hoy solo a `reservar` (13), que se va a refactorizar; el 5 % de deuda es el límite de la nota A y el proyecto parte de 0,7 %, así que el umbral protege lo que ya hay sin pedir lo imposible; el 80 % de cobertura se aplica solo al código nuevo («Clean as You Code»), porque hoy la cobertura es 0. El SLO de RC-6 es un borrador: se ajustará con datos reales.

## 2. Marco normativo  ·  Lab 2

- **RGPD.** citas-api trata datos de salud (especialidad, fechas de cita), que son categoría especial (art. 9). Consecuencias para el equipo: las pruebas y las evidencias usan solo datos ficticios; los registros no guardan nombre ni teléfono completos; no se pegan datos reales en prompts a herramientas de IA; una fuga como la inyección SQL de la Parte C obliga a notificar a la autoridad de control en 72 h.
- **CRA o NIS2.** citas-api se ofrece como servicio (SaaS), no como producto con elementos digitales que se distribuye, así que el marco que aplica es NIS2 si ReservaSalud entra en su ámbito como proveedor del sector sanitario, más que el CRA. Lo que sí tomamos del CRA, como en la Práctica 2, son las buenas prácticas de gestión de vulnerabilidades: avisos de seguridad privados, plazos de corrección y SBOM en cada release (Lab 4).
- **AI Act.** La IA de sugerencia de huecos se clasifica en el plan como de riesgo mínimo (sugiere, no decide). Se comprobará en el Lab 3 si esa clasificación es correcta.
- **ENS.** Solo aplicaría si ReservaSalud prestara el servicio a una administración pública; hoy no es el caso.

## 3. Organización y roles  ·  Lab 2

| Actividad | Autor (E041) | Revisor asignado (`Tubolimones`) | Responsable de calidad / Tech Lead (E041) |
|---|---|---|---|
| Escribir código y pruebas | R | C | A |
| Revisar y aprobar un PR | I | R | A |
| Mantener este plan | R | C | A |
| Decidir una excepción de gate (break-glass) | C | C | R/A |
| Gestionar una vulnerabilidad | R | I | A |

R: realiza; A: rinde cuentas; C: consultado; I: informado. El revisor quedará fijado en CODEOWNERS en la Parte I (G3).

## 4. Objetivos de calidad (SLI, SLO y presupuesto de error)  ·  Lab 5
<!-- Se completa en el Lab 5. -->

## 5. Estándares y Definition of Done  ·  Lab 2

Un PR está terminado cuando:

1. El título y los commits siguen Conventional Commits.
2. Enlaza su Issue (`Closes #N`), o explica por qué no lo tiene.
3. La plantilla de PR está rellena (resumen en inglés, tipo de cambio, impacto en seguridad y arquitectura, cómo revisar).
4. Los gates G0 a G2 están en verde y tiene la aprobación de G3.
5. Las pruebas de caracterización siguen en verde, o el cambio de comportamiento está explicado y es intencionado.
6. No mezcla refactorización y corrección de errores en el mismo cambio.
7. Si cambia la arquitectura, enlaza su ADR.

## 6. Estrategia de pruebas  ·  Lab 2 (inicio) y Lab 3

Pirámide objetivo: muchas pruebas unitarias rápidas del dominio (reglas de `reservar` y `cancelar`, con el reloj controlado), menos pruebas de integración de los adaptadores (PostgreSQL y SMTP con contenedores) y muy pocas de extremo a extremo por la API.

Punto de partida: antes de refactorizar, una red de pruebas de caracterización que fija el comportamiento actual, incluido lo que parece un error (Parte E). Cobertura, mutación, datos y entornos se completan en el Lab 3.

## 7. Quality Gates  ·  Lab 2 (G0–G3), Lab 3 (G5), Lab 4 (G4), Lab 5 (G6)

| Gate | Criterio | Umbral | Acción | Responsable | Evidencia | Estado |
|---|---|---|---|---|---|---|
| G0 · Antes de cada commit | Estilo, secretos y arquitectura | 0 errores de Ruff, 0 secretos de Gitleaks, 0 contratos rotos de import-linter | Hard: el commit no se crea | Autor | Salida de pre-commit (E12) | En implantación (Lab 2) |
| G1 · En cada PR | Build, pruebas, SAST y SCA | Pruebas en verde; 0 hallazgos de Semgrep; 0 CVE altas o críticas en Trivy | Hard: check obligatorio en el ruleset | Autor | Checks del PR en GitHub Actions (E13) | En implantación (Lab 2) |
| G2 · Calidad del código nuevo | «Clean as You Code» | Quality gate «Sonar way»: deuda ≤ 5 %, cobertura ≥ 80 %, 0 vulnerabilidades y hotspots revisados en el código nuevo | Hard: check obligatorio | Autor | Quality gate del PR en SonarQube Cloud (E13) | En implantación (Lab 2) |
| G3 · Revisión | Aprobación de un propietario del código | 1 aprobación de CODEOWNERS | Hard: ruleset de `main` | Revisor asignado | Revisión aprobada en el PR (E14) | En implantación (Lab 2) |
| G4 · Cadena de suministro y release | Artefacto verificable | SBOM generado, artefacto firmado y con procedencia | Hard | Responsable de calidad | Release con SBOM y atestación | Planificado (Lab 4) |
| G5 · Pruebas avanzadas | Calidad de la suite de pruebas | Umbral de mutación por definir con la línea base del Lab 3 | Soft al principio | Autor | Informe de mutación | Planificado (Lab 3) |
| G6 · Producción | Salud del despliegue | Presupuesto de error del SLO de RC-6 no agotado | Hard: se detiene el despliegue (canary) | Responsable de calidad | Panel de SLO | Planificado (Lab 5) |

Saltarse un gate solo se permite con el procedimiento de excepción (break-glass): Issue con el motivo, aprobación del responsable de calidad y corrección en el siguiente PR.

## 8. Seguridad y cadena de suministro  ·  Lab 2 y Lab 4

Plazos de corrección desde que se detecta una vulnerabilidad (plan de ReservaSalud): crítica, 48 h; alta, 7 días. Las medias y bajas se planifican en el siguiente sprint.

Controles al terminar el Lab 2: Gitleaks en G0; Semgrep (con una regla propia para la inyección SQL) y Trivy en G1; SonarQube Cloud en G2; Dependabot (alertas y actualizaciones de seguridad); avisos de seguridad privados de GitHub para gestionar vulnerabilidades sin publicarlas.

Estado actual: la inyección SQL de `historial()` se corrigió en el PR #15 con una consulta parametrizada y una prueba de regresión (E7a en rojo antes de corregir, E7b en verde después). El aviso de seguridad privado se cerró el 2026-12-06, dentro del plazo de 48 h.

## 9. Despliegue y gestión de cambios  ·  Lab 4

## 10. Observabilidad e incidentes  ·  Lab 5

## 11. Fiabilidad y resiliencia  ·  Lab 5

## 12. Métricas e informes  ·  Lab 2 (línea base) y Lab 5

| Métrica | Línea base (0.9, 02/12/2026) | v1.0.0 |
|---|---|---|
| Líneas de código | 431 | |
| Ratio de deuda técnica | 0,7 % (A) | |
| Vulnerabilidades (bloqueantes) | 7 (3) | |
| Security hotspots | 0 | |
| Duplicaciones | 0,0 % | |
| V(G) máxima | 13 (`reservar`) | |
| Puntuación del hotspot `servicio_citas.py` | 240 | |
| Bus factor de `servicio_citas.py` | 80 % una persona | |
| Cobertura de pruebas | 0 % | |
| Contratos de arquitectura | No hay | |

## 13. Riesgos  ·  Lab 2

| Riesgo | Probabilidad | Impacto | Mitigación |
|---|---|---|---|
| Bus factor: el 80 % de los cambios de `servicio_citas.py` son de una persona; si no está, nadie conoce las reglas de negocio | Alta | Alto | Pruebas de caracterización que documentan las reglas, revisión obligatoria (G3) y ADR para las decisiones |
| Fuga de datos de salud por la inyección SQL de `historial()` | Alta mientras no se corrija | Muy alto (RGPD) | Aviso privado, corrección en 48 h con prueba de regresión y regla de Semgrep en G1 para que no vuelva |
| Romper reglas de negocio al refactorizar, porque hoy no hay pruebas | Media | Alto | Caracterización antes de refactorizar y no mezclar refactorización con correcciones |
| Dependencias con vulnerabilidades conocidas (Dependabot avisa de 8) | Alta | Medio | Trivy en G1 y Dependabot; plazos de §8 |

## 14. Mejora continua y revisión  ·  Lab 2

El plan se revisa al final de cada laboratorio y siempre que cambie un gate o un requisito. Lo aprueba el responsable de calidad, con la revisión del revisor asignado, por PR. El historial queda en la tabla de versiones y en el historial de Git de `docs/quality/PLAN-ACS.md`.
