# Informe técnico — Lex, asistente RAG multi-documento
_Máximo 5 páginas. Exportar a PDF (p. ej. `pandoc informe.md -o informe.pdf`)._

**Integrantes:** … **Dominio:** normativa colombiana de tránsito y movilidad (Ley 769 de 2002, Ley 1383 de 2010, Ley 2251 de 2022)

## 1. Arquitectura
Resumen + diagrama (copiar el de `README.md`). Flujo: PDFs → páginas con metadatos → chunks (1500/150) → embeddings Qwen3-Embedding-0.6B → ChromaDB persistente; LLM Groq (gpt-oss-120b) ↔ 6 tools → respuesta con citas.

## 2. Documentos
Tabla: nombre, páginas, fuente, y cómo se complementan.

## 3. Tools implementadas
`buscar_en_documentos`, `buscar_en_web` (Tavily), `listar_documentos`, `buscar_en_un_documento`, `leer_pagina`, `calcular_multa`. Para cada una: entrada, salida y cuándo la elige el LLM. Explicar el valor de las tools propias para el dominio.

## 4. Reglas del prompt
Las 6 reglas del taller y cómo se redactaron en `SYSTEM_PROMPT` (documentos primero, web solo como último recurso, web marcada como externa, citas, no inventar, fuera de dominio) y reglas propias del dominio: multas con `calcular_multa` y vigencia de artículos modificados por otra ley.

## 5. Batería de pruebas
Pegar la tabla de `bateria_pruebas.md` y el análisis de 2 casos de error.

## 6. Conclusiones
Limitaciones (PDFs escaneados, consultas ambiguas, dependencia del LLM), mejoras (re-ranking, búsqueda híbrida BM25, interfaz web) y aporte de cada integrante.


--------------------
Tiempo de indexación: en CPU, la primera indexación con Qwen3-Embedding-0.6B tardó varios minutos y en algunos equipos mucho más. Por eso se compartió la base ya construida, y reutilizarla evita repetir el proceso.

Límite de tokens de Groq: el plan gratuito permite 8.000 tokens por minuto. Una pregunta que provocó cuatro búsquedas (dos idénticas) superó el límite y devolvió el error 413. Se mitigó reduciendo TOP_K, truncando los resultados y evitando búsquedas repetidas.