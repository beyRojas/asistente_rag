# Lex — Agente RAG de normativa colombiana de tránsito y movilidad

**Lex** es un asistente legal especializado en normativa colombiana de tránsito y movilidad. Responde en lenguaje natural a partir de tres leyes en PDF, decide por sí mismo qué *tool* usar y solo busca en internet (Tavily) cuando la respuesta no está en los documentos. Cada respuesta cita sus fuentes.

> Taller final — Aprendizaje Automático I, Especialización en Programación para Ciencia de Datos, UPTC.

## Integrantes
- Norbey Esteban Rojas Becerra
- Sebastian Ramos Vargas
- Santiago Rivera

## Documentos usados (`docs/`)
| # | Documento | Páginas | Fuente |
|---|-----------|---------|--------|
| 1 | `Ley-769-de-2002.pdf` — Código Nacional de Tránsito Terrestre | _(completar)_ | _(URL oficial, p. ej. Secretaría del Senado / Función Pública)_ |
| 2 | `Ley_1383_de_2010.pdf` — Reforma al Código Nacional de Tránsito | _(completar)_ | _(URL)_ |
| 3 | `Ley_2251_de_2022.pdf` — Velocidad segura en las vías | _(completar)_ | _(URL)_ |

Son complementarias: la Ley 769 es el Código base, la Ley 1383 modifica varios de sus artículos (multas, licencias, sanciones) y la Ley 2251 regula los límites de velocidad y su control. Por eso hay preguntas que exigen cruzar leyes (p. ej. una norma y su reforma).

## Arquitectura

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

## Tools
| Tool | Qué hace |
|------|----------|
| `buscar_en_documentos` | Búsqueda semántica en toda la colección (top-6) con documento y página. |
| `buscar_en_web` | Tavily (`langchain-tavily`, `TavilySearch`). Devuelve título, URL y contenido. |
| `listar_documentos` *(propia)* | Inventario de leyes y páginas. |
| `buscar_en_un_documento` *(propia)* | Búsqueda filtrada por metadato a una sola ley (acepta nombre parcial: `769`, `ley 2251`). | |
| `leer_pagina` *(propia)* | Texto íntegro de una página para verificar un artículo exacto. |
| `calcular_multa` *(propia)* | Convierte una multa en SMDLV a pesos colombianos (SMDLV = SMMLV/30) con descuento opcional. El LLM busca primero los SMDLV en la ley y luego llama al cálculo. |

## Decisiones de diseño
- **chunk_size = 1500, overlap = 150**: un artículo con literales y parágrafos suele medir 800–1400 caracteres, así que queda completo en un fragmento; el 10 % de solape evita perder frases en los cortes. Se prioriza el separador `ARTÍCULO` para cortar en límites naturales.
- **Embeddings Qwen3-Embedding-0.6B** locales; las consultas usan el prompt `query` del modelo para mejorar la recuperación.
- **ChromaDB persistente** (`chroma_transito/`): los PDFs no se reprocesan en cada ejecución (usar `--reindex` si cambian).
- **Bucle de tool-calling propio** (`responder`) en vez de un agente “caja negra”: permite imprimir cada tool, sus argumentos y sus fuentes (trazabilidad) y es fácil de explicar.
- **Memoria compacta**: solo se recuerdan pregunta y respuesta final de los últimos 6 turnos, para no gastar tokens con resultados de tools.

## Instalación y ejecución
```bash
git clone <URL_DEL_REPO>
cd <repo>
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                   # y completar GROQ_API_KEY y TAVILY_API_KEY
python agente_rag.py                                # primera vez: indexa los PDFs (tarda en CPU)
```
Claves gratuitas: Groq en <https://console.groq.com>, Tavily en <https://app.tavily.com> (1.000 créditos/mes).
Opcional: `SMMLV_COP` en `.env` (salario mínimo vigente, usado por `calcular_multa`; verifica el valor).
Opciones: `--reindex` (reconstruir base) y `--verbose` (extractos de resultados). Para salir: `salir`.

## Ejemplo de uso
```
Pregunta> ¿Cuánto es la multa por no portar la licencia de conducción y de qué valor es en pesos?

🔧 Tool: buscar_en_documentos
   Argumentos: {'consulta': 'multa no portar licencia de conducción SMDLV'}
   Fuentes devueltas: ['Ley-769-de-2002.pdf, pág. 52', 'Ley_1383_de_2010.pdf, pág. 9']
...
Lex: <respuesta>   Fuentes: Ley_1383_de_2010.pdf, págs. 9 y 10 ...
```
_(reemplazar por una salida real)_

## Informe y pruebas
Ver [`informe/informe.md`](informe/informe.md) y [`informe/bateria_pruebas.md`](informe/bateria_pruebas.md).

## Uso de IA generativa
Se usó Claude para generar el borrador del código y de la documentación. El grupo revisó, probó y puede explicar cada parte (ingesta, tools, bucle de tool-calling, prompt).

## Seguridad
Las claves van solo en `.env` (ignorado por git). Nunca subir `.env` ni la base `chroma_transito/`.
