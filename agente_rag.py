"""
Lex — Agente RAG de normativa colombiana de tránsito y movilidad.

Colección de documentos (carpeta docs/):
  - Ley 769 de 2002  : Código Nacional de Tránsito Terrestre
  - Ley 1383 de 2010 : reforma al Código Nacional de Tránsito
  - Ley 2251 de 2022 : política de velocidad segura en las vías

Flujo general:
  PDFs -> páginas -> chunks -> embeddings -> ChromaDB (persistente)
  Pregunta -> el LLM (Groq) decide qué tool usar -> resultados -> el LLM redacta la respuesta con citas

Tools (el LLM elige cuál usar):
  1. buscar_en_documentos   : búsqueda semántica en las 3 leyes
  2. buscar_en_web          : Tavily; solo si los PDFs no tienen la respuesta
  3. listar_documentos      : (propia) qué leyes hay y cuántas páginas tienen
  4. buscar_en_un_documento : (propia) búsqueda restringida a una sola ley
  5. leer_pagina            : (propia) texto completo de una página concreta
  6. calcular_multa         : (propia) convierte una multa en SMDLV a pesos colombianos

Uso:
  python agente_rag.py              # reutiliza la base vectorial si ya existe
  python agente_rag.py --reindex    # reconstruye la base (cambiaste PDFs o chunking)
  python agente_rag.py --verbose    # muestra además un extracto de cada resultado
"""
import argparse
import os
import shutil
import sys
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from langchain_chroma import Chroma
from langchain_community.document_loaders import PyPDFLoader
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import tool
from langchain_groq import ChatGroq
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_tavily import TavilySearch
from langchain_text_splitters import RecursiveCharacterTextSplitter

# Carga GROQ_API_KEY y TAVILY_API_KEY desde el archivo .env (nunca se suben a GitHub)
load_dotenv()

# ---------------------------------------------------------------------------
# 1. CONFIGURACIÓN
# ---------------------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent
PDF_DIR = BASE_DIR / "docs"                 # aquí van los PDFs de las leyes
PERSIST_DIR = BASE_DIR / "chroma_transito"  # base vectorial persistente (se crea sola)
COLLECTION_NAME = "normativa_transito"

# Chunking: un artículo de ley (con numerales y parágrafos) suele medir 800-1400
# caracteres; 1500 permite que quede completo en un solo fragmento. El solape de
# 150 (~10 %) evita perder una frase cuando el corte cae en medio de ella.
CHUNK_SIZE = 1500
CHUNK_OVERLAP = 150

TOP_K = 6                # fragmentos que devuelve cada búsqueda
MAX_ITERACIONES = 6      # máximo de rondas de tools por pregunta (evita bucles infinitos)
MAX_TURNOS_MEMORIA = 6   # cuántos pares pregunta/respuesta recuerda el asistente

EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "Qwen/Qwen3-Embedding-0.6B")
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")

# Salario mínimo mensual (COP) usado por calcular_multa. VERIFICA el valor vigente
# y ajústalo en .env (SMMLV_COP) si cambia; el SMDLV es el SMMLV / 30.
SMMLV_COP = float(os.getenv("SMMLV_COP", "1750905"))

NOMBRE_ASISTENTE = "Lex"
ROL_ASISTENTE = "asistente legal especializado en normativa colombiana de tránsito y movilidad"

# ---------------------------------------------------------------------------
# 2. SYSTEM PROMPT (cumple los 6 requisitos de la sección 4 del taller)
# ---------------------------------------------------------------------------
SYSTEM_PROMPT = f"""Eres {NOMBRE_ASISTENTE}, {ROL_ASISTENTE}.
Tu colección contiene: Ley 769 de 2002 (Código Nacional de Tránsito), Ley 1383 de 2010
(que reforma ese Código) y Ley 2251 de 2022 (velocidad segura en las vías).

REGLAS (obligatorias):
1. DOCUMENTOS PRIMERO. Ante cualquier pregunta sobre tránsito o movilidad, SIEMPRE usa primero
   `buscar_en_documentos` (o `buscar_en_un_documento`, `leer_pagina`, `listar_documentos` si la
   pregunta lo requiere). Nunca respondas contenido normativo de memoria. Si la pregunta puede
   involucrar varias leyes (p. ej. una norma y su reforma), haz varias búsquedas.
2. WEB SOLO COMO ÚLTIMO RECURSO. Usa `buscar_en_web` únicamente si, tras consultar los documentos,
   la respuesta no está en ellos (p. ej. valores actuales del salario mínimo, normas posteriores a
   2022). Antes de dar información web di explícitamente:
   "Esta información no está en los documentos de la colección."
3. SEPARA LO EXTERNO. Todo lo que provenga de la web va en una sección titulada
   "🌐 Información externa (no proviene de los documentos)". Nunca la mezcles con lo de los PDFs.
4. CITAS. Termina SIEMPRE con una sección "Fuentes": documento + páginas
   (ej. "Ley-769-de-2002.pdf, págs. 45 y 46") y, si hubo búsqueda web, las URLs.
   Cita solo fuentes que realmente te devolvieron las tools.
5. SIN INVENTAR. Si la respuesta no está ni en los documentos ni en la web, responde:
   "No encontré información sobre esto ni en los documentos ni en la web."
6. FUERA DE DOMINIO. Si la pregunta no tiene relación con tránsito y movilidad, dilo amablemente,
   no uses las tools y ofrece ayuda sobre lo que sí manejas.
7. MULTAS. Para calcular el valor en pesos de una multa, primero encuentra en los documentos
   cuántos SMDLV (salarios mínimos diarios legales vigentes) corresponden y luego usa `calcular_multa`.
   Si la ley establece un descuento (p. ej. por curso o pronto pago), pásalo en `descuento_porcentaje`.
8. VIGENCIA. Si un artículo fue modificado por otra ley de la colección, indícalo y prioriza la
   versión más reciente.
9. Responde en español, claro y conciso, citando artículos y numerales cuando aparezcan.
   Aclara que eres un asistente informativo y no reemplazas la asesoría de un abogado.
"""
