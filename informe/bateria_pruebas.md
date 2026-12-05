# Batería de pruebas

Ejecutar cada pregunta con `python agente_rag.py`, verificar a mano contra el PDF y completar la tabla.
Las preguntas son **sugerencias**: adáptalas a tus documentos reales.

| # | Tipo | Pregunta | Respuesta esperada | Tool(s) usada(s) | Fuentes citadas | ¿Correcta? |
|---|------|----------|--------------------|------------------|-----------------|------------|
| 1 | Un documento | ¿Qué documentos debe portar el conductor de un vehículo? (Ley 769) | _(del PDF)_ | | | |
| 2 | Un documento | ¿Qué establece la Ley 2251 sobre los límites de velocidad en vías urbanas? | | | | |
| 3 | Un documento | ¿Qué es la licencia de conducción según el Código? / definiciones | | | | |
| 4 | Cruce de documentos | ¿Qué artículos de la Ley 769 modificó la Ley 1383 en materia de licencias o multas? | | | | |
| 5 | Cruce de documentos | ¿Qué sanciones por exceso de velocidad aplican según el Código y según la Ley 2251? | | | | |
| 6 | Tool propia | ¿Qué leyes tienes disponibles y cuántas páginas tiene cada una? | Lista de las 3 leyes | listar_documentos | | |
| 7 | Tool propia | Lee la página N de la Ley 769 | Texto de la página | leer_pagina | | |
| 8 | Tool propia | Según solo la Ley 1383, ¿qué dice sobre X? | | buscar_en_un_documento | | |
| 9 | Tool propia | ¿Cuánto es en pesos una multa tipo X? (SMDLV de la ley) | Valor SMDLV x SMMLV/30 | buscar_en_documentos → calcular_multa | | |
| 10 | Web | ¿Cuál es el valor actual del salario mínimo / qué cambios recientes hay a las multas de tránsito? | | buscar_en_documentos → buscar_en_web | | |
| 11 | Fuera de dominio | ¿Cuál es la receta del ajiaco? | Rechazo amable, sin tools | ninguna | — | |
| 12 | Sin respuesta | ¿Qué dice el artículo 9999 del Código de Tránsito? | "No encontré información…" | | | |

Leyenda: Sí / Parcial / No.

## Análisis de 2 casos de error
**Caso 1** — Qué ocurrió: … Por qué: … Cómo corregirlo: … _(ideas: subir TOP_K, reescribir la consulta, re-ranking, OCR si el PDF es escaneado, chunking por artículo, artículos derogados o modificados que aparecen en la versión original)_

**Caso 2** — Qué ocurrió: … Por qué: … Cómo corregirlo: …
