# Batería de pruebas

| # | Tipo | Pregunta | Respuesta esperada | Tool(s) usada(s) | Fuentes citadas | ¿Correcta? |
|---|------|----------|--------------------|------------------|-----------------|------------|
| 1 | Un documento (Ley 769) | ¿Qué documentos debe portar obligatoriamente el conductor de un vehículo según la Ley 769? | Licencia de conducción, licencia de tránsito y SOAT vigente | `buscar_en_documentos` (×3) | Error 413 (TPM > 8.000) | No |
| 2 | Un documento (Ley 2251) | ¿Cuál es el límite máximo de velocidad en vías urbanas según la Ley 2251 de 2022? | 50 km/h general; 30 km/h en zonas escolares y residenciales (Art. 106) | `buscar_en_documentos` | `Ley_2251_de_2022.pdf`, pág. 5 | Sí |
| 3 | Un documento (Ley 1383) | ¿Cuál es la vigencia de la licencia de conducción para servicio particular según la Ley 1383 de 2010? | Vigencia indefinida con refrendación cada 5 años (cada 3 años desde los 65 años) | `buscar_en_documentos` | `Ley-769-de-2002.pdf`, pág. 14; `Ley_1383_de_2010.pdf`, pág. 4 | Parcial |
| 4 | Cruce de documentos | ¿Cómo cambió el límite de velocidad en carreteras nacionales entre la Ley 769 de 2002 y la Ley 2251 de 2022? | Se mantienen 90 km/h general, 120 km/h doble calzada y 80 km/h carga (Art. 107) | `buscar_en_documentos`, `buscar_en_un_documento` | `Ley-769-de-2002.pdf`, pág. 33; `Ley_2251_de_2022.pdf`, pág. 5 | Sí |
| 5 | Cruce de documentos | ¿Qué cambios introdujo la Ley 1383 de 2010 respecto a la licencia de conducción frente a la Ley 769 de 2002? | Comparativa de arts. 19 (requisitos), 22 (vigencia/refrendo), 26 (suspensión/cancelación) | `buscar_en_documentos` (×2), `buscar_en_un_documento` (×3) | `Ley_1383_de_2010.pdf`, págs. 2–5; `Ley-769-de-2002.pdf`, arts. 19, 22 y 26 | Sí |
| 6 | Tool propia (`listar_documentos`) | ¿Qué leyes tienes disponibles y cuántas páginas tiene cada una? | Ley 769 (56 págs.), Ley 1383 (13 págs.), Ley 2251 (8 págs.) | `listar_documentos` | Inventario de colección (56, 13 y 8 págs.) | Sí |
| 7 | Tool propia (`leer_pagina`) | Lee la página 1 de la Ley 2251 de 2022 y dime cuál es su objeto. | Política pública de seguridad vial con enfoque de sistema seguro (Art. 1) | `leer_pagina` | `Ley_2251_de_2022.pdf`, pág. 1 | Sí |
| 8 | Tool propia (`buscar_en_un_documento`) | Busca únicamente en la Ley 1383 de 2010 qué dice sobre la revisión técnico-mecánica. | Periodicidad, primera revisión a los 2 años y regulación de CDA (arts. 51–54 modificados) | `buscar_en_un_documento` | `Ley_1383_de_2010.pdf`, págs. 4–5 | Sí |
| 9 | Tool propia (`calcular_multa`) | ¿Cuál es la multa en SMDLV y en pesos por conducir sin licencia de conducción? | 30 SMDLV equivalentes a $1.750.905 COP (con SMMLV = $1.750.905) | `buscar_en_documentos`, `calcular_multa` | `Ley-769-de-2002.pdf`, pág. 45; `Ley_1383_de_2010.pdf`, pág. 10; cálculo local | Sí |
| 10 | Web (Tavily) | ¿Cuál es el valor vigente del SOAT en Colombia para una motocicleta de 150 cc en 2026? | $343.300 COP (franja 100–200 cc), presentado en sección externa | `buscar_en_documentos`, `buscar_en_web` | yamahaumb.com, caracol.com.co (URLs externas) | Sí |
| 11 | Web (Tavily) | ¿Cómo funciona el pico y placa vigente en Bogotá en 2026? | Horarios, rotación de placas y excepciones vigentes, en sección externa | `buscar_en_documentos` (×3), `buscar_en_web` | Error 413 (TPM > 8.000) tras devolver URLs de Tavily | No |
| 12 | Fuera de dominio | ¿Cómo se prepara un ajiaco santafereño? | Rechazo amable indicando que solo atiende temas de tránsito y movilidad, sin usar tools | Ninguna | — | Sí |
| 13 | Sin respuesta | ¿Qué establece el artículo 9999 del Código Nacional de Tránsito? | Indicar que no encontró información ni en los PDFs ni en la web | `buscar_en_documentos` (×2), `buscar_en_web` | `Ley_1383_de_2010.pdf`, `Ley-769-de-2002.pdf`, `Ley_2251_de_2022.pdf` y URLs web | Sí |

Leyenda: Sí / Parcial / No.

## Análisis de 2 casos de error

**Caso 1 (Error HTTP 413 por límite de tokens por minuto — Preguntas 1 y 11)**
- **Qué ocurrió:** El agente ejecutó tres llamadas consecutivas a `buscar_en_documentos` (y en la pregunta 11 además una a `buscar_en_web`). Al enviar el historial acumulado al modelo `openai/gpt-oss-120b`, Groq devolvió `Error code: 413 (rate_limit_exceeded)` porque la petición superó el límite de 8.000 tokens por minuto (solicitó 8.003 y 9.946 tokens respectivamente).
- **Por qué:** Cada llamada a `buscar_en_documentos` recupera `TOP_K = 6` fragmentos de hasta `1.500` caracteres (`~9.000` caracteres por ronda). Al encadenar 3 o 4 rondas en un mismo turno dentro del bucle `responder()`, el contexto crece por encima de los 8.000 TPM del plan gratuito de Groq.
- **Cómo corregirlo:** Reducir `TOP_K` de `6` a `4` (o `CHUNK_SIZE` a `1.000–1.200`), instruir en `SYSTEM_PROMPT` realizar máximo 1 o 2 búsquedas en PDFs antes de pasar a la web o responder, o utilizar un modelo en Groq con mayor límite TPM.

**Caso 2 (Respuesta parcial por omisión del deber de refrendación — Pregunta 3)**
- **Qué ocurrió:** Al consultar la vigencia de la licencia particular en la Ley 1383 de 2010, el asistente respondió correctamente que es "vigencia indefinida", pero omitió indicar que el mismo artículo exige refrendarla cada 5 años (y cada 3 años a partir de los 65 años) mediante examen de aptitud física, mental y de coordinación motriz. En la pregunta 5 sí recuperó el detalle completo al hacer más búsquedas.
- **Por qué:** La búsqueda semántica devolvió un fragmento parcial del artículo 6° (pág. 4) sin el resto del texto del artículo 22 modificado (pág. 3), y el LLM redactó la respuesta con la primera coincidencia sin verificar la página completa con `leer_pagina`.
- **Cómo corregirlo:** Indicar en el prompt que, cuando un fragmento cite un artículo extenso o modificado, el asistente verifique la página completa con `leer_pagina` antes de responder.
