# Informe técnico — Lex, asistente RAG multi-documento

**Integrantes:** Norbey Esteban Rojas Becerra, Sebastián Ramos Vargas, Santiago Rivera

**Dominio:** normativa colombiana de tránsito y movilidad (Ley 769 de 2002, Ley 1383 de 2010 y Ley 2251 de 2022).

## 1. Arquitectura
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
Lex es un asistente basado en la arquitectura RAG (Retrieval-Augmented Generation) orientado a la consulta de normativa colombiana de tránsito y movilidad. El objetivo principal es responder preguntas utilizando información recuperada desde documentos oficiales, reduciendo el riesgo de respuestas inventadas por parte del modelo de lenguaje.

El proceso inicia con la carga de los documentos PDF almacenados en la carpeta `docs/`. Cada documento se divide por páginas y posteriormente en fragmentos de texto utilizando una estrategia de chunking de 1500 caracteres con un solapamiento de 150 caracteres. Esta configuración busca conservar artículos completos dentro de un mismo fragmento y minimizar la pérdida de contexto.

Los fragmentos generados se convierten en vectores mediante el modelo de embeddings Qwen3-Embedding-0.6B. Posteriormente se almacenan en una base vectorial ChromaDB persistente, permitiendo reutilizar la indexación sin necesidad de reconstruirla en cada ejecución.

Cuando el usuario realiza una pregunta, el modelo gpt-oss-120b alojado en Groq analiza la consulta y determina qué herramienta utilizar. Dependiendo del caso, puede consultar todos los documentos, buscar únicamente dentro de una ley específica, leer una página concreta, calcular multas o recurrir a una búsqueda web cuando la información no está disponible en los documentos.

Finalmente, el asistente genera una respuesta en lenguaje natural incluyendo las fuentes utilizadas para garantizar trazabilidad y facilitar la verificación de la información.

### Flujo general

PDFs → Páginas → Chunks → Embeddings → ChromaDB → Recuperación de información → LLM → Respuesta con citas

## 2. Documentos

La colección documental está compuesta por tres normas que se complementan entre sí y permiten cubrir diferentes aspectos de la normativa de tránsito colombiana.

| Documento        | Descripción                                                 | Relación con la colección                                                                                |
| ---------------- | ----------------------------------------------------------- | -------------------------------------------------------------------------------------------------------- |
| Ley 769 de 2002  | Código Nacional de Tránsito Terrestre.                      | Constituye la fuente normativa principal del sistema.                                                    |
| Ley 1383 de 2010 | Reforma diversos artículos del Código Nacional de Tránsito. | Actualiza disposiciones relacionadas con infracciones, multas, procedimientos y licencias de conducción. |
| Ley 2251 de 2022 | Ley de velocidad segura.                                    | Introduce modificaciones relacionadas con seguridad vial y límites de velocidad.                         |

Estas normas fueron seleccionadas porque permiten responder consultas que requieren tanto la revisión de la norma original como el análisis de reformas posteriores.

## 3. Tools implementadas

El sistema incorpora seis herramientas que pueden ser utilizadas dinámicamente por el modelo de lenguaje según la necesidad de la consulta.

### buscar_en_documentos

Realiza una búsqueda semántica sobre toda la colección documental. Recibe una consulta en lenguaje natural y devuelve los fragmentos más relevantes junto con la referencia del documento y la página correspondiente.

Es la herramienta principal y la primera que debe utilizarse para responder consultas relacionadas con tránsito y movilidad.

### buscar_en_web

Permite realizar búsquedas externas utilizando Tavily Search. Esta herramienta únicamente debe utilizarse cuando la información no se encuentra en los documentos de la colección.

Se emplea principalmente para consultar información posterior a 2022 o datos actualizados, como valores vigentes del salario mínimo.

### listar_documentos

Herramienta desarrollada para el proyecto.

Permite conocer qué documentos existen en la colección y cuántas páginas contiene cada uno. Resulta útil para inspeccionar el contenido disponible antes de realizar consultas específicas.

### buscar_en_un_documento

Realiza búsquedas semánticas restringidas a una única ley.

Es especialmente útil cuando el usuario solicita información de una norma concreta o cuando se desea contrastar una ley con alguna de sus modificaciones posteriores.

### leer_pagina

Permite recuperar el contenido completo de una página específica dentro de un documento.

Esta funcionalidad facilita la revisión manual de artículos concretos y la validación de información recuperada mediante búsqueda semántica.

### calcular_multa

Herramienta especializada para el dominio de tránsito.

Convierte sanciones expresadas en SMDLV a pesos colombianos utilizando el salario mínimo configurado en el sistema. Esto mejora la precisión de los cálculos y evita operaciones manuales por parte del modelo.

### Valor de las herramientas propias

Las herramientas desarrolladas específicamente para el proyecto permiten resolver necesidades particulares del dominio jurídico. Funcionalidades como la lectura de páginas concretas, la búsqueda restringida por documento y el cálculo de multas aportan capacidades que no se obtienen únicamente mediante recuperación semántica tradicional.

## 4. Reglas del prompt

El comportamiento del asistente está controlado mediante un prompt de sistema diseñado para garantizar respuestas consistentes y verificables.

La primera regla obliga al sistema a consultar siempre los documentos antes de generar una respuesta. De esta manera se evita utilizar únicamente el conocimiento previo del modelo.

La segunda regla establece que la búsqueda web solo puede utilizarse cuando la información no está disponible dentro de la colección documental.

La tercera regla exige separar claramente la información proveniente de internet de aquella obtenida desde los documentos oficiales.

La cuarta regla obliga a citar las fuentes utilizadas en cada respuesta, indicando documento y número de página cuando corresponda.

La quinta regla impide inventar información. Si una respuesta no puede encontrarse ni en los documentos ni en fuentes externas, el sistema debe indicarlo explícitamente.

La sexta regla restringe el dominio temático del asistente a tránsito y movilidad. Las preguntas ajenas a este contexto son rechazadas de forma amable.

Adicionalmente, se incorporaron reglas específicas del dominio. Entre ellas se encuentra la utilización obligatoria de la herramienta de cálculo para estimar el valor de multas y la priorización de versiones actualizadas de artículos que hayan sido modificados por leyes posteriores.

## 5. Batería de pruebas

Se ejecutó una batería de trece pruebas para evaluar el comportamiento del asistente en escenarios representativos del dominio, incluyendo consultas sobre una única norma, cruces entre diferentes leyes, uso de herramientas especializadas, consultas que requieren información externa, preguntas fuera del dominio y situaciones en las que la información solicitada no existe.

Los resultados obtenidos se resumen a continuación:

| Resultado                   | Cantidad |
| --------------------------- | -------- |
| Correctas                   | 9        |
| Parciales                   | 1        |
| Incorrectas                 | 2        |
| Total de pruebas ejecutadas | 13       |

Las herramientas propias (`listar_documentos`, `leer_pagina`, `buscar_en_un_documento` y `calcular_multa`) presentaron un comportamiento satisfactorio en todas las pruebas realizadas. Asimismo, las consultas que requerían recuperación documental simple y comparación entre leyes obtuvieron resultados correctos en la mayoría de los casos.

Los principales inconvenientes identificados estuvieron relacionados con los límites de tokens impuestos por el plan gratuito de Groq y con respuestas parciales ocasionadas por la recuperación incompleta de artículos extensos.

### Caso de error 1: límite de tokens de Groq (HTTP 413)

Durante las pruebas 1 y 11 el asistente no logró completar la respuesta debido a un error HTTP 413 generado por Groq. El problema ocurrió cuando el agente ejecutó varias búsquedas consecutivas y acumuló demasiados fragmentos dentro del contexto enviado al modelo.

La causa principal fue el crecimiento excesivo del historial de mensajes durante el ciclo de tool-calling. Cada búsqueda recuperaba varios fragmentos de texto relativamente extensos y, al combinar múltiples rondas de recuperación, se superó el límite de tokens permitido por el plan gratuito.

Para mitigar este problema se redujo el valor de `TOP_K`, se limitaron los resultados enviados al modelo y se implementó un mecanismo para evitar búsquedas repetidas durante una misma conversación. Como mejora futura se propone utilizar un modelo con mayores límites o incorporar una etapa de resumen del contexto recuperado.

### Caso de error 2: respuesta parcial sobre vigencia de la licencia

En la prueba 3 el sistema respondió correctamente que la licencia de conducción para servicio particular posee vigencia indefinida, pero omitió la información relacionada con los periodos de refrendación establecidos por la norma.

El problema ocurrió porque la recuperación semántica encontró únicamente una parte del artículo modificado y el modelo generó la respuesta utilizando esa información parcial sin consultar el contenido completo de la disposición legal.

Como mejora futura se propone que, cuando una respuesta dependa de un artículo específico o de una modificación normativa importante, el agente consulte automáticamente la herramienta `leer_pagina` para verificar el contexto completo antes de responder.

En términos generales, los resultados muestran que la arquitectura propuesta recupera correctamente la información jurídica en la mayoría de los escenarios y que las principales limitaciones observadas están relacionadas con restricciones operativas del modelo y no con fallos estructurales de la solución RAG implementada.

## 6. Conclusiones

El proyecto permitió implementar una solución RAG funcional para la consulta de normativa colombiana de tránsito y movilidad combinando recuperación semántica, modelos de embeddings, bases vectoriales y modelos de lenguaje.

La utilización de ChromaDB junto con Qwen3-Embedding-0.6B permitió recuperar información relevante de manera eficiente, mientras que el modelo gpt-oss-120b fue capaz de construir respuestas comprensibles a partir del contexto recuperado.

Las herramientas especializadas desarrolladas para el proyecto aportaron valor adicional al sistema al permitir búsquedas restringidas por documento, lectura de páginas específicas y cálculos automáticos de multas.

Entre las principales limitaciones identificadas se encuentran la calidad de algunos documentos PDF, la formulación ambigua de ciertas consultas y la dependencia de servicios externos para la generación de respuestas y búsquedas web.

Como trabajo futuro se plantea incorporar recuperación híbrida mediante BM25 y embeddings, técnicas de re-ranking, verificación automática de artículos completos mediante la herramienta leer_pagina, optimización del consumo de tokens y una interfaz web que facilite la interacción con usuarios finales.

Tiempo de indexación: en CPU, la primera indexación con Qwen3-Embedding-0.6B tardó varios minutos y en algunos equipos mucho más. Por esta razón se decidió reutilizar la base vectorial persistente siempre que fuera posible.

Límite de tokens de Groq: durante las pruebas se identificaron restricciones asociadas al plan gratuito. Una consulta que provocó múltiples búsquedas consecutivas generó un error relacionado con el límite de tokens disponible. Para mitigar este comportamiento se redujo el valor de TOP_K, se limitaron los resultados enviados al modelo y se evitó la ejecución de búsquedas repetidas.
