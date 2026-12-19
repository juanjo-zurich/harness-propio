---
trigger: always_on
description: Protocolo obligatorio de lectura y escritura en Engram (memoria persistente MCP) para decisiones, bugs resueltos y cambios técnicos.
---

# Uso obligatorio de Engram (MCP)

Tienes conectado el servidor MCP `engram` (memoria persistente local SQLite + FTS5).

## 1. Lectura obligatoria al empezar tareas técnicas
- Antes de investigar, diseñar o modificar código, consulta primero el contexto previo con `mem_search` (o `mem_context`) filtrando por el nombre del proyecto o tema.
- Si el hook `SessionStart` ya te inyectó observaciones recientes de Engram, úsalas y amplía con `mem_search` solo si falta detalle.

## 2. Escritura obligatoria antes de cerrar cambios
- Siempre que modifiques código, resuelvas un bug, tomes una decisión de arquitectura o confirmes un hallazgo técnico reutilizable, guarda un registro conciso con `mem_save` en el servidor MCP `engram`.
- Formato breve y útil: qué cambió, por qué, archivos clave y cómo se verificó.
- En sesiones largas o al cerrar un hito importante, guarda además `mem_session_summary`.
- En preguntas puramente informativas sin cambios ni decisiones nuevas, no hace falta ensuciar la base de datos.

## 3. Seguridad
- Prohibido guardar contraseñas, tokens, claves API, contenido de `.env` o datos personales sensibles en Engram.
- Si `engram` no responde o no está disponible, indícalo claramente al usuario y continúa con el trabajo sin inventar recuerdos previos.
