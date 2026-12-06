# ADR-0001: Refactorizar citas-api a arquitectura hexagonal (puertos y adaptadores)

- **Estado:** aceptada
- **Fecha:** 2026-12-06
- **Decisores:** Tech Lead / responsable de calidad, con el revisor asignado

## Contexto

`ServicioCitas` hace todo a la vez: valida, decide la asignación, guarda en PostgreSQL, envía SMS por SMTP, lee la hora del sistema y devuelve errores HTTP. Crea él mismo esas dependencias (`create_engine`, `smtplib.SMTP`, `datetime.now()`), así que no se puede probar sin Docker (mapa de componentes de la Parte B: tres flechas rojas).

Datos del diagnóstico (Parte C, evidencias E4 y E5):

- `servicio_citas.py` es el hotspot: 10 cambios × V(G) 24 = 240, frente a 15 de `main.py`.
- `reservar` tiene V(G) 13 (Ruff) y complejidad cognitiva 18 (SonarQube, máximo 15).
- El 80 % de los cambios de ese archivo son de una sola persona.
- SonarQube da una A (deuda 0,7 %), pero esa nota no recoge el problema de diseño.
- Hay una inyección SQL crítica en `historial()`, en el mismo archivo.

Necesitamos poder probar las reglas de negocio rápido y sin infraestructura, y cambiarlas sin miedo.

## Opciones consideradas

1. **Arquitectura hexagonal (puertos y adaptadores).** El dominio y los casos de uso no dependen de nada externo; la base de datos, el SMTP y el reloj son puertos con adaptadores. import-linter vigila que las dependencias apunten hacia dentro.
2. **Capas clásicas sin inversión de dependencias** (presentación, negocio, datos). Separa el código en archivos, pero la capa de negocio sigue llamando directamente a la de datos, al SMTP y al reloj, así que seguiría sin poder probarse sin Docker.
3. **No refactorizar y probar solo de extremo a extremo.** Pruebas por la API con todos los contenedores arrancados. Es lo más rápido de empezar, pero las pruebas son lentas y frágiles, y las reglas que dependen de la hora («ya ha pasado», «menos de 24 h») no se pueden fijar.
4. **Reescribir desde cero.** Se perderían reglas de negocio no documentadas (por ejemplo, el horario hasta las 19:30) y no hay pruebas que digan si la versión nueva se comporta igual.

## Decisión

Elegimos la opción 1, la arquitectura hexagonal, por pasos y detrás de una red de pruebas de caracterización: primero se fija el comportamiento actual (Parte E), después se extraen el dominio, los casos de uso y los adaptadores sin cambiar ese comportamiento (Parte G). Es la única opción que permite probar las reglas de negocio sin Docker y con el reloj controlado, que es lo que pide RC-3 del plan de ACS.

## Consecuencias

- **Positivas:** las reglas de `reservar` y `cancelar` se prueban en milisegundos; el reloj se puede fijar en las pruebas; cambiar PostgreSQL o la pasarela de SMS no toca el dominio; import-linter (G0 y G1) impide que la arquitectura se degrade; el conocimiento de las reglas deja de depender de una sola persona porque queda escrito en las pruebas.
- **Negativas (lo que aceptamos pagar):** más archivos e indirección para un servicio de 431 líneas; tiempo de refactorización en lugar de funcionalidades nuevas durante este laboratorio; el equipo tiene que aprender el patrón.
- **Cómo sabremos si nos equivocamos (indicador y umbral):** si al terminar la Parte G las pruebas del dominio no pasan sin Docker en menos de 10 s (RC-3), si alguna función sigue por encima de V(G) 10 (RC-4), o si un cambio de una regla de negocio obliga a tocar más de un adaptador, revisaremos esta decisión.
