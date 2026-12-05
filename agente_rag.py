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


# ---------------------------------------------------------------------------
# 3. INGESTA: PDFs -> páginas -> chunks -> embeddings -> ChromaDB
# ---------------------------------------------------------------------------
def cargar_pdfs(pdf_dir: Path):
    """Lee todos los PDFs de la carpeta, página por página, con metadatos limpios."""
    if not pdf_dir.is_dir():
        sys.exit(f"[ERROR] No existe la carpeta de PDFs: {pdf_dir}")
    pdf_files = sorted(p for p in pdf_dir.iterdir() if p.suffix.lower() == ".pdf")
    if not pdf_files:
        sys.exit(f"[ERROR] No hay archivos .pdf en {pdf_dir}")

    print(f"PDFs encontrados en {pdf_dir} ({len(pdf_files)}):")
    documentos = []
    for p in pdf_files:
        paginas = PyPDFLoader(str(p)).load()  # un Document por página
        for pg in paginas:
            # Metadatos explícitos: nombre del documento y página (empezando en 1,
            # como se ve en el visor del PDF). Viajan con cada chunk hasta la cita final.
            pg.metadata["documento"] = p.name
            pg.metadata["pagina"] = pg.metadata.get("page", 0) + 1
        documentos.extend(paginas)
        print(f"  - {p.name}: {len(paginas)} páginas")
    print(f"Total de páginas: {len(documentos)}")
    if len(pdf_files) < 3 or len(documentos) < 60:
        print("[AVISO] El taller exige >= 3 PDFs y >= 60 páginas en total.")
    print()
    return documentos


def dividir_en_chunks(documentos):
    """Parte las páginas en fragmentos, intentando cortar en límites naturales de la ley."""
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE,
        chunk_overlap=CHUNK_OVERLAP,
        # Orden de preferencia para cortar: nuevo artículo > capítulo > párrafo > línea > frase > palabra
        separators=["\nARTÍCULO", "\nArtículo", "\nCAPÍTULO", "\n\n", "\n", ".", " "],
        keep_separator="start",  # "ARTÍCULO" queda al inicio del fragmento
    )
    chunks = splitter.split_documents(documentos)  # los metadatos se heredan
    print(f"Páginas: {len(documentos)} -> fragmentos: {len(chunks)} "
          f"(expansión {len(chunks) / len(documentos):.1f}x)\n")
    return chunks


def cargar_embeddings():
    """Modelo de embeddings local (CPU). Convierte texto en vectores para la búsqueda semántica."""
    print(f"Cargando embeddings: {EMBEDDING_MODEL} ...")
    return HuggingFaceEmbeddings(
        model_name=EMBEDDING_MODEL,
        model_kwargs={"device": "cpu"},
        encode_kwargs={"normalize_embeddings": True},  # normalizados -> similitud coseno
        # Qwen3-Embedding rinde mejor si la PREGUNTA lleva su instrucción "query";
        # los fragmentos se codifican sin instrucción.
        query_encode_kwargs={"normalize_embeddings": True, "prompt_name": "query"},
    )


def obtener_vector_store(embeddings, reindex: bool) -> Chroma:
    """Reutiliza la base persistida si existe; si no (o con --reindex), la construye."""
    # Caso 1: ya existe una base con datos -> no se reprocesan los PDFs
    if PERSIST_DIR.exists() and not reindex:
        vs = Chroma(embedding_function=embeddings, persist_directory=str(PERSIST_DIR),
                    collection_name=COLLECTION_NAME)
        total = vs._collection.count()
        if total > 0:
            print(f"[OK] Base vectorial cargada: {PERSIST_DIR.name} ({total} fragmentos)\n")
            return vs

    # Caso 2: hay que (re)construirla desde cero
    if PERSIST_DIR.exists():
        shutil.rmtree(PERSIST_DIR)

    chunks = dividir_en_chunks(cargar_pdfs(PDF_DIR))
    print(f"Indexando {len(chunks)} fragmentos en ChromaDB (puede tardar en CPU)...")
    vs = Chroma.from_documents(
        documents=chunks, embedding=embeddings, persist_directory=str(PERSIST_DIR),
        collection_name=COLLECTION_NAME, collection_metadata={"hnsw:space": "cosine"},
    )
    print(f"[OK] Base vectorial creada: {vs._collection.count()} fragmentos\n")
    return vs
