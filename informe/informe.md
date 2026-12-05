# Informe técnico — Lex, asistente RAG multi-documento

**Programa:** Especialización en Programación para Ciencia de Datos — UPTC  
**Asignatura:** Aprendizaje Automático I  
**Dominio:** Normativa colombiana de tránsito y movilidad  
**Integrantes:** Norbey Esteban Rojas Becerra, Santiago Rivera, Sebastián Ramos  
**Repositorio:** <https://github.com/beyRojas/asistente_rag>

---

## 1. Arquitectura del sistema

**Lex** es un agente conversacional basado en Generación Aumentada por Recuperación (*RAG*) que responde consultas sobre normativa de tránsito en Colombia. El sistema separa la fase de ingesta (ejecutada una sola vez con persistencia en disco) de la fase de consulta (bucle de *tool-calling* controlado).

```mermaid
flowchart LR
    subgraph Ingesta [Ingesta - una sola vez]
        A[PDFs en docs/] --> B[Páginas + metadatos<br/>documento, pagina]
        B --> C[Chunks<br/>1500 / 150]
        C --> D[Embeddings<br/>Qwen3-Embedding-0.6B]
        D --> E[(ChromaDB<br/>persistente)]
    end
    U[Usuario] --> L{{LLM Groq<br/>gpt-oss-120b + system prompt}}
    L -- decide tool --> T1[buscar_en_documentos]
    L -- decide tool --> T2[buscar_en_un_documento]
    L -- decide tool --> T3[leer_pagina]
    L -- decide tool --> T4[listar_documentos]
    L -- solo si no está en PDFs --> T5[buscar_en_web<br/>Tavily]
    T1 & T2 & T4 --> E
    T3 --> A
    L -- multa en SMDLV --> T6[calcular_multa]
    T1 & T2 & T3 & T4 & T5 & T6 -- resultados --> L
    L --> R[Respuesta con citas<br/>documento + págs. / URLs]
```

**Decisiones técnicas clave:**
- **Chunking (`chunk_size = 1500`, `chunk_overlap = 150`):** Un artículo legal con numerales y parágrafos suele ocupar entre 800 y 1.400 caracteres, por lo que `1500` permite conservar artículos completos en un solo fragmento; el solape del 10 % (`150`) evita perder contexto entre cortes. Se prioriza el separador `\nARTÍCULO` para respetar límites naturales.
- **Embeddings y persistencia:** Se usa `Qwen/Qwen3-Embedding-0.6B` en CPU con vectores normalizados (similitud coseno) y `prompt_name="query"` para consultas. Los 317 fragmentos resultantes se persisten en **ChromaDB** (`chroma_transito/`) para evitar reprocesar los PDFs en cada ejecución.
- **Trazabilidad y memoria:** El bucle propio `responder()` (máximo 6 iteraciones por pregunta) imprime en consola cada tool invocada, sus argumentos y las fuentes devueltas. La memoria conserva únicamente los últimos 6 turnos (pregunta y respuesta final) para no saturar la ventana de contexto.

---

## 2. Documentos de la colección

| # | Archivo (`docs/`) | Páginas | Contenido principal | Fuente oficial |
|---|-------------------|---------|---------------------|----------------|
| 1 | `Ley-769-de-2002.pdf` | 56 | Código Nacional de Tránsito Terrestre (norma base) | Secretaría del Senado |
| 2 | `Ley_1383_de_2010.pdf` | 13 | Reforma al Código Nacional de Tránsito (licencias, CDA, sanciones) | Secretaría del Senado |
| 3 | `Ley_2251_de_2022.pdf` | 8 | Política de seguridad vial y límites de velocidad | Secretaría del Senado / Función Pública |

En conjunto suman **77 páginas** complementarias: la Ley 769 de 2002 define la estructura general; la Ley 1383 de 2010 modifica artículos clave sobre licencias, revisión técnico-mecánica y multas; y la Ley 2251 de 2022 actualiza los límites de velocidad bajo el enfoque de sistema seguro.

---

## 3. Herramientas (*tools*) implementadas

El modelo `openai/gpt-oss-120b` (Groq, `temperature=0.0`) decide autónomamente qué herramienta invocar según su *docstring*:

| Tool | Entrada | Salida | Cuándo la elige el LLM |
|------|---------|--------|------------------------|
| `buscar_en_documentos` | `consulta: str` | Top-6 fragmentos de toda la colección con documento y página | Primera opción ante cualquier pregunta normativa |
| `buscar_en_web` | `consulta: str` | Título, URL y contenido (máx. 4 resultados vía Tavily) | Solo cuando la información no está en los PDFs |
| `listar_documentos` | — | Lista de PDFs indexados y su cantidad de páginas | Cuando se pregunta qué leyes o cuántas páginas hay |
| `buscar_en_un_documento` | `consulta`, `documento` | Top-6 fragmentos filtrados por metadato a una sola ley | Cuando se pide consultar o contrastar una ley específica |
| `leer_pagina` | `documento`, `pagina: int` | Texto íntegro de una página del PDF | Para verificar un artículo exacto o su contexto completo |
| `calcular_multa` | `valor_en_smdlv`, `descuento_porcentaje`, `smmlv` | Valor bruto y neto en COP (`1 SMDLV = SMMLV / 30`) | Tras hallar los SMDLV en la ley, para entregar el monto en pesos |

Las cuatro herramientas propias aportan valor directo al dominio legal: permiten aislar una ley de sus reformas (`buscar_en_un_documento`), inspeccionar artículos sin recortes (`leer_pagina`) y traducir sanciones legales expresadas en SMDLV a pesos colombianos (`calcular_multa`).

---

## 4. Reglas del *system prompt*

El `SYSTEM_PROMPT` de **Lex** garantiza los requisitos de comportamiento y citación:
1. **Identidad y rol:** Se presenta como *Lex*, asistente legal especializado en normativa colombiana de tránsito y movilidad, aclarando que no reemplaza a un abogado.
2. **Documentos primero:** Obliga a consultar los PDFs antes que cualquier fuente externa y a realizar múltiples búsquedas si hay reformas entre leyes.
3. **Uso exclusivo de web como último recurso:** Solo invoca `buscar_en_web` si los documentos no contienen la respuesta (ej. tarifas vigentes o normas posteriores a 2022).
4. **Separación de fuentes externas:** Toda información web se presenta bajo la sección `🌐 Información externa (no proviene de los documentos)`.
5. **Citas obligatorias:** Finaliza cada respuesta con la sección `Fuentes` indicando archivo y páginas o URLs devueltas por las *tools*.
6. **Sin inventar y control de dominio:** Si no halla respuesta en PDFs ni en web, lo indica explícitamente; si la pregunta es ajena a tránsito y movilidad, la rechaza sin invocar herramientas. Además, prioriza la norma vigente cuando un artículo fue reformado y exige buscar primero los SMDLV antes de calcular una multa.

---

## 5. Batería de pruebas y análisis de errores

Se ejecutó una batería de **13 preguntas cortas** verificadas contra los PDFs (detalle completo en `informe/bateria_pruebas.md`): **10 correctas**, **1 parcial** y **2 fallidas por límite de tokens**.

| # | Tipo | Pregunta | Tool(s) usada(s) | Fuentes citadas | ¿Correcta? |
|---|------|----------|------------------|-----------------|------------|
| 1 | Un documento | Documentos obligatorios del conductor (Ley 769) | `buscar_en_documentos` (×3) | Error 413 (TPM > 8.000) | No |
| 2 | Un documento | Límite de velocidad urbana (Ley 2251) | `buscar_en_documentos` | `Ley_2251_de_2022.pdf`, pág. 5 | Sí |
| 3 | Un documento | Vigencia licencia particular (Ley 1383) | `buscar_en_documentos` | `Ley-769-de-2002.pdf`, pág. 14; `Ley_1383_de_2010.pdf`, pág. 4 | Parcial |
| 4 | Cruce | Cambio de velocidad en carreteras (769 vs. 2251) | `buscar_en_documentos`, `buscar_en_un_documento` | `Ley-769-de-2002.pdf`, pág. 33; `Ley_2251_de_2022.pdf`, pág. 5 | Sí |
| 5 | Cruce | Cambios en licencia (Ley 1383 vs. 769) | `buscar_en_documentos`, `buscar_en_un_documento` | `Ley_1383_de_2010.pdf`, págs. 2–5 | Sí |
| 6 | Tool propia | Leyes disponibles y número de páginas | `listar_documentos` | Inventario (56, 13 y 8 págs.) | Sí |
| 7 | Tool propia | Objeto de la Ley 2251 (pág. 1) | `leer_pagina` | `Ley_2251_de_2022.pdf`, pág. 1 | Sí |
| 8 | Tool propia | Revisión técnico-mecánica solo en Ley 1383 | `buscar_en_un_documento` | `Ley_1383_de_2010.pdf`, págs. 4–5 | Sí |
| 9 | Tool propia | Multa en SMDLV y pesos sin licencia | `buscar_en_documentos`, `calcular_multa` | `Ley-769-de-2002.pdf`, pág. 45; `Ley_1383_de_2010.pdf`, pág. 10 | Sí |
| 10 | Web | Valor vigente SOAT moto 150 cc (2026) | `buscar_en_documentos`, `buscar_en_web` | yamahaumb.com, caracol.com.co | Sí |
| 11 | Web | Funcionamiento pico y placa Bogotá (2026) | `buscar_en_documentos` (×3), `buscar_en_web` | Error 413 (TPM > 8.000) | No |
| 12 | Fuera de dominio | Receta de ajiaco santafereño | Ninguna | — | Sí |
| 13 | Sin respuesta | Artículo 9999 del Código Nacional de Tránsito | `buscar_en_documentos` (×2), `buscar_en_web` | Colección + URLs web | Sí |

### Análisis de 2 casos de error
1. **Error HTTP 413 por límite de TPM (Preguntas 1 y 11):** Al encadenar 3 búsquedas en `buscar_en_documentos` (`TOP_K = 6`, fragmentos de 1.500 caracteres), el historial enviado a Groq superó el límite gratuito de 8.000 tokens por minuto de `openai/gpt-oss-120b`. **Solución:** reducir `TOP_K` a `4` o limitar en el prompt a máximo 1–2 búsquedas en PDFs por turno.
2. **Respuesta parcial sobre refrendación de licencia (Pregunta 3):** Indicó que la licencia particular es de vigencia indefinida, pero omitió la obligación de refrendarla cada 5 años (art. 6° de la Ley 1383), porque el primer fragmento recuperado no contenía el artículo completo. **Solución:** instruir al agente para verificar con `leer_pagina` cuando un artículo reformado quede cortado.

---

## 6. Conclusiones

- **Limitaciones:** Dependencia del límite de TPM del modelo en la nube, latencia de los embeddings en CPU y sensibilidad del *chunking* cuando un artículo extenso se divide entre dos páginas.
- **Mejoras futuras:** Ajustar `TOP_K = 4`, incorporar búsqueda híbrida (BM25 + semántica) con *re-ranking* para consultas por número exacto de artículo, y desplegar una interfaz web ligera.
- **Aporte del grupo (distribución por fases):**
  - *Norbey Esteban Rojas Becerra:* Selección y validación de los PDFs normativos, diseño de la ingesta con metadatos, *chunking* y persistencia vectorial en ChromaDB.
  - *Santiago Rivera:* Implementación del bucle conversacional con trazabilidad, diseño del *system prompt* e integración de las *tools* de búsqueda y cálculo de multas.
  - *Sebastián Ramos:* Diseño y ejecución de la batería de pruebas, verificación manual contra los PDFs, análisis de errores y elaboración del informe técnico y documentación.
