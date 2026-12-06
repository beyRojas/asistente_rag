# Informe técnico — Lex, asistente RAG multi-documento

**Integrantes:** Norbey Esteban Rojas Becerra, Sebastián Ramos Vargas, Santiago Rivera

**Dominio:** normativa colombiana de tránsito y movilidad (Ley 769 de 2002, Ley 1383 de 2010 y Ley 2251 de 2022).

## 1. Arquitectura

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

Se diseñó una batería de pruebas para validar el comportamiento del sistema en diferentes escenarios de uso.

Las pruebas incluyeron:

- Consultas sobre una sola ley.
- Consultas que requieren relacionar varias normas.
- Uso de herramientas desarrolladas específicamente para el proyecto.
- Consultas que requieren información externa.
- Preguntas fuera del dominio de tránsito y movilidad.
- Casos donde la información solicitada no existe dentro de la colección.

Cada respuesta fue verificada manualmente contra los documentos originales para validar la exactitud de la recuperación y de las fuentes citadas.

Las pruebas permitieron comprobar que el sistema identifica correctamente cuándo utilizar búsqueda documental, cuándo consultar una herramienta especializada y cuándo es necesario recurrir a información externa.

### Caso de error 1

Durante algunas consultas formuladas de manera muy general, el sistema recuperó fragmentos relacionados con el tema solicitado, pero insuficientes para construir una respuesta completamente precisa.

La principal causa fue la ambigüedad presente en la consulta original y las limitaciones inherentes a la recuperación semántica.

Como mejora futura se propone incorporar técnicas de re-ranking y recuperación híbrida para priorizar fragmentos más relevantes.

### Caso de error 2

En determinadas consultas que requerían múltiples búsquedas consecutivas, el sistema generó un consumo elevado de tokens debido a la cantidad de información recuperada.

Esto ocasionó errores relacionados con límites de procesamiento del servicio utilizado.

La situación se mitigó reduciendo la cantidad de resultados recuperados, limitando el tamaño de los fragmentos enviados al modelo y evitando búsquedas repetidas durante una misma conversación.

## 6. Conclusiones

El proyecto permitió implementar una solución RAG funcional para la consulta de normativa colombiana de tránsito y movilidad combinando recuperación semántica, modelos de embeddings, bases vectoriales y modelos de lenguaje.

La utilización de ChromaDB junto con Qwen3-Embedding-0.6B permitió recuperar información relevante de manera eficiente, mientras que el modelo gpt-oss-120b fue capaz de construir respuestas comprensibles a partir del contexto recuperado.

Las herramientas especializadas desarrolladas para el proyecto aportaron valor adicional al sistema al permitir búsquedas restringidas por documento, lectura de páginas específicas y cálculos automáticos de multas.

Entre las principales limitaciones identificadas se encuentran la calidad de algunos documentos PDF, la formulación ambigua de ciertas consultas y la dependencia de servicios externos para la generación de respuestas y búsquedas web.

Como trabajo futuro se plantea incorporar mecanismos de evaluación automática, recuperación híbrida mediante BM25 y embeddings, técnicas de re-ranking e interfaces gráficas que faciliten la interacción con usuarios finales.

Tiempo de indexación: en CPU, la primera indexación con Qwen3-Embedding-0.6B tardó varios minutos y en algunos equipos mucho más. Por esta razón se decidió reutilizar la base vectorial persistente siempre que fuera posible.

Límite de tokens de Groq: durante las pruebas se identificaron restricciones asociadas al plan gratuito. Una consulta que provocó múltiples búsquedas consecutivas generó un error relacionado con el límite de tokens disponible. Para mitigar este comportamiento se redujo el valor de TOP_K, se limitaron los resultados enviados al modelo y se evitó la ejecución de búsquedas repetidas.
