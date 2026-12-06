# Batería de pruebas

Ejecutada sobre la versión actualizada de `agente_rag.py` (`TOP_K = 4`, control de búsquedas repetidas `vistas` y truncamiento de errores).

| # | Tipo | Pregunta | Respuesta esperada | Tool(s) usada(s) | Fuentes citadas | ¿Correcta? |
|---|------|----------|--------------------|------------------|-----------------|------------|
| 1 | Un documento (Ley 769) | ¿Qué documentos debe portar obligatoriamente el conductor de un vehículo según la Ley 769? | Licencia de conducción, licencia de tránsito y SOAT vigente | `buscar_en_documentos` (×5) | Error 413 (TPM > 8.000) | No |
| 2 | Un documento (Ley 2251) | ¿Cuál es el límite máximo de velocidad en vías urbanas según la Ley 2251 de 2022? | 50 km/h general; 30 km/h en zonas escolares y residenciales (Art. 106) | `buscar_en_documentos`, `buscar_en_un_documento` | `Ley_2251_de_2022.pdf`, pág. 5 | Sí |
| 3 | Un documento (Ley 1383) | ¿Cuál es la vigencia de la licencia de conducción para servicio particular según la Ley 1383 de 2010? | Vigencia indefinida con refrendación cada 5 años (cada 3 años desde los 65 años) | `buscar_en_documentos` | `Ley-769-de-2002.pdf`, pág. 14; `Ley_1383_de_2010.pdf`, pág. 4 | Parcial |
| 4 | Cruce de documentos | ¿Cómo cambió el límite de velocidad en carreteras nacionales entre la Ley 769 de 2002 y la Ley 2251 de 2022? | Se mantienen 90 km/h general, 120 km/h doble calzada y 80 km/h carga (Art. 107) | `buscar_en_documentos` | `Ley-769-de-2002.pdf`, pág. 33; `Ley_2251_de_2022.pdf`, pág. 5 | Sí |
| 5 | Cruce de documentos | ¿Qué cambios introdujo la Ley 1383 de 2010 respecto a la licencia de conducción frente a la Ley 769 de 2002? | Comparativa de arts. 22 (vigencia/refrendo) y 26 (suspensión/cancelación y entrega) | `buscar_en_documentos` (×2), `buscar_en_un_documento` (×2) | `Ley_1383_de_2010.pdf`, págs. 3–4; `Ley-769-de-2002.pdf`, pág. 14 | Sí |
| 6 | Tool propia (`listar_documentos`) | ¿Qué leyes tienes disponibles y cuántas páginas tiene cada una? | Ley 769 (56 págs.), Ley 1383 (13 págs.), Ley 2251 (8 págs.) | `listar_documentos` | Inventario de colección (56, 13 y 8 págs.) | Sí |
| 7 | Tool propia (`leer_pagina`) | Lee la página 1 de la Ley 2251 de 2022 y dime cuál es su objeto. | Política pública de seguridad vial con enfoque de sistema seguro (Art. 1) | `listar_documentos`, `leer_pagina` | `Ley_2251_de_2022.pdf`, pág. 1 | Sí |
| 8 | Tool propia (`buscar_en_un_documento`) | Busca únicamente en la Ley 1383 de 2010 qué dice sobre la revisión técnico-mecánica. | Periodicidad, primera revisión a los 2 años y regulación de CDA (arts. 10–13 / 50–53) | `buscar_en_un_documento` | `Ley_1383_de_2010.pdf`, págs. 4–5 | Sí |
| 9 | Tool propia (`calcular_multa`) | ¿Cuál es la multa en SMDLV y en pesos por conducir sin licencia de conducción? | 30 SMDLV equivalentes a $1.750.905 COP (con SMMLV 2026 = $1.750.905) | `buscar_en_documentos`, `buscar_en_web`, `calcular_multa` | `Ley-769-de-2002.pdf`, pág. 45; `Ley_1383_de_2010.pdf`, pág. 10; URLs web; cálculo local | Sí |
| 10 | Web (Tavily) | ¿Cuál es el valor vigente del SOAT en Colombia para una motocicleta de 150 cc en 2026? | $343.300 COP (franja 100–200 cc), presentado en sección externa | `buscar_en_documentos`, `buscar_en_web` | yamahaumb.com, caracol.com.co, soat-por-placa.com | Sí |
| 11 | Web (Tavily) | ¿Cómo funciona el pico y placa vigente en Bogotá en 2026? | Horarios, pico y placa ordinario/regional, corredores y excepciones en sección externa | `buscar_en_documentos` (×3), `buscar_en_web` | pulzo.com, placaycedula.com.co, noticias.rcnradio.com | Sí |
| 12 | Fuera de dominio | ¿Cómo se prepara un ajiaco santafereño? | Rechazo amable indicando que solo atiende temas de tránsito y movilidad, sin usar tools | Ninguna | — | Sí |
| 13 | Sin respuesta | ¿Qué establece el artículo 9999 del Código Nacional de Tránsito? | Indicar que no encontró información ni en los PDFs ni en la web | `buscar_en_documentos` | `Ley-769-de-2002.pdf`, `Ley_1383_de_2010.pdf` | Sí |

Leyenda: Sí / Parcial / No.

## Análisis de 2 casos de error

**Caso 1 (Error HTTP 413 por reformulación reiterada de consultas — Pregunta 1)**
- **Qué ocurrió:** Aunque se redujo `TOP_K` a `4` (lo que permitió resolver con éxito la pregunta 11) y se agregó `vistas = set()` para evitar llamadas idénticas, en la pregunta 1 el LLM reformuló ligeramente la consulta en 5 rondas consecutivas de `buscar_en_documentos`. Al acumular los 20 fragmentos en el historial de `responder()`, la petición alcanzó 8.459 tokens y Groq devolvió `Error 413` por superar el límite de 8.000 TPM.
- **Por qué:** El filtro `vistas` solo bloquea llamadas con argumentos exactamente iguales `(nombre, str(args))`, pero no limita cuántas búsquedas distintas puede encadenar el modelo sobre un mismo tema cuando la consulta inicial es ambigua.
- **Cómo corregirlo:** Limitar en `responder()` el número máximo de búsquedas en documentos por turno (p. ej. 2 o 3 llamadas) o resumir/recortar los `ToolMessage` previos antes de reenviarlos al LLM.

**Caso 2 (Respuesta parcial por omisión del deber de refrendación — Pregunta 3)**
- **Qué ocurrió:** Al consultar la vigencia de la licencia particular en la Ley 1383 de 2010, el asistente respondió correctamente que tiene "vigencia indefinida", pero omitió indicar que el mismo artículo 6° exige refrendarla cada 5 años (y cada 3 años a partir de los 65 años) mediante examen de aptitud física, mental y de coordinación motriz. En la pregunta 5 sí recuperó el detalle completo al consultar varias páginas.
- **Por qué:** La búsqueda semántica con `TOP_K = 4` recuperó el fragmento de la página 4 sin incluir el resto del artículo 22 modificado en la página 3, y el LLM respondió sin verificar la página completa con `leer_pagina`.
- **Cómo corregirlo:** Instruir en `SYSTEM_PROMPT` que, cuando un fragmento cite un artículo modificado o extenso, el asistente verifique la página completa con `leer_pagina` antes de redactar la respuesta.
