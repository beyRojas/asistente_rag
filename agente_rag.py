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

load_dotenv()

# ---------------------------------------------------------------------------
# 1. CONFIGURACIÓN
# ---------------------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent
PDF_DIR = BASE_DIR / "docs"                 # PDFs de las leyes
PERSIST_DIR = BASE_DIR / "chroma_transito"  # base vectorial persistente
COLLECTION_NAME = "normativa_transito"

# Chunking: un artículo de ley (con numerales y parágrafos) suele medir 800-1400
# caracteres; 1500 permite que quede completo en un solo fragmento. El solape de
# 150 (~10 %) evita perder una frase cuando el corte cae en medio de ella.
CHUNK_SIZE = 1500
CHUNK_OVERLAP = 150

TOP_K = 4                # fragmentos que devuelve cada búsqueda
MAX_ITERACIONES = 6      # máximo de rondas de tools por pregunta (evita bucles infinitos)
MAX_TURNOS_MEMORIA = 6   # cuántos pares pregunta/respuesta recuerda el asistente

EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "Qwen/Qwen3-Embedding-0.6B")
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")

# Salario mínimo mensual (COP) usado por calcular_multa. 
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


# ---------------------------------------------------------------------------
# 4. TRAZABILIDAD
# ---------------------------------------------------------------------------
class Traza:
    """Guarda las fuentes que devuelve cada tool para mostrarlas en consola."""

    def __init__(self, verbose=False):
        self.verbose = verbose
        self.fuentes: list[str] = []

    def registrar(self, fuentes: list[str]):
        self.fuentes = fuentes

    def tomar(self) -> list[str]:
        """Devuelve las fuentes de la última tool y limpia el registro."""
        f, self.fuentes = self.fuentes, []
        return f


def _fmt_fragmentos(docs) -> tuple[str, list[str]]:
    """Convierte fragmentos en texto para el LLM (con su documento y página) + lista de fuentes únicas."""
    bloques, fuentes = [], []
    for d in docs:
        doc, pag = d.metadata.get("documento", "?"), d.metadata.get("pagina", "?")
        bloques.append(f"[Documento: {doc} | Pág. {pag}]\n{d.page_content}")
        etiqueta = f"{doc}, pág. {pag}"
        if etiqueta not in fuentes:
            fuentes.append(etiqueta)
    return "\n\n---\n\n".join(bloques), fuentes


# ---------------------------------------------------------------------------
# 5. TOOLS
#    El docstring de cada tool es lo que lee el LLM para decidir cuál usar.
# ---------------------------------------------------------------------------
def crear_tools(vs: Chroma, traza: Traza):
    tavily = TavilySearch(max_results=4)  # cliente de búsqueda web (usa TAVILY_API_KEY)

    # --- Funciones auxiliares (no son tools) ---
    def _inventario() -> dict[str, int]:
        """{documento: nº de páginas}, leído de los metadatos de la base vectorial."""
        metas = vs._collection.get(include=["metadatas"])["metadatas"]
        inv: dict[str, int] = {}
        for m in metas:
            inv[m["documento"]] = max(inv.get(m["documento"], 0), m["pagina"])
        return dict(sorted(inv.items()))

    def _resolver(nombre: str):
        """Acepta nombres parciales ('769', 'ley 2251'). Devuelve (nombre_exacto | None, candidatos)."""
        n = nombre.lower().strip().replace(" ", "_")
        nombres = list(_inventario())
        norm = {d: d.lower().replace("-", "_") for d in nombres}
        n = n.replace("-", "_")
        cand = [d for d in nombres if norm[d] in (n, n + ".pdf")] or \
               [d for d in nombres if n in norm[d]]
        return (cand[0] if len(cand) == 1 else None), cand

    @lru_cache(maxsize=8)
    def _paginas_pdf(nombre: str):
        """Carga un PDF completo una sola vez (caché) para leer_pagina."""
        return PyPDFLoader(str(PDF_DIR / nombre)).load()

    # --- Tool 1: búsqueda semántica general ---
    @tool
    def buscar_en_documentos(consulta: str) -> str:
        """Búsqueda semántica en TODA la colección (Ley 769 de 2002, Ley 1383 de 2010, Ley 2251 de 2022).
        Úsala SIEMPRE primero para cualquier pregunta de tránsito y movilidad. Devuelve los fragmentos
        más relevantes con su documento y número de página. Si la pregunta involucra varios temas o
        leyes, llámala varias veces con consultas distintas."""
        docs = vs.similarity_search(consulta, k=TOP_K)
        texto, fuentes = _fmt_fragmentos(docs)
        traza.registrar(fuentes)
        return texto or "Sin resultados en los documentos."

    # --- Tool 2: búsqueda web (último recurso) ---
    @tool
    def buscar_en_web(consulta: str) -> str:
        """Búsqueda en internet (Tavily). Úsala SOLO si buscar_en_documentos no encontró la respuesta
        (p. ej. normas posteriores a 2022 o valores actuales como el salario mínimo).
        Devuelve título, URL y contenido; todo es información EXTERNA a los documentos."""
        try:
            resp = tavily.invoke({"query": consulta})
        except Exception as e:  # clave inválida, sin red, créditos agotados...
            return f"Error al buscar en la web: {e}"
        resultados = resp.get("results", []) if isinstance(resp, dict) else []
        if not resultados:
            return "La búsqueda web no devolvió resultados."
        traza.registrar([r["url"] for r in resultados])
        return "\n\n".join(
            f"[WEB] {r.get('title', '')}\nURL: {r.get('url', '')}\n{r.get('content', '')}"
            for r in resultados
        )

    # --- Tool 3 (propia): inventario ---
    @tool
    def listar_documentos() -> str:
        """Lista las leyes (PDFs) disponibles en la colección y cuántas páginas tiene cada una.
        Útil cuando el usuario pregunta qué documentos hay o para elegir una ley concreta."""
        inv = _inventario()
        traza.registrar([f"{d} ({n} págs.)" for d, n in inv.items()])
        return "\n".join(f"- {d}: {n} páginas" for d, n in inv.items())

    # --- Tool 4 (propia): búsqueda filtrada por ley ---
    @tool
    def buscar_en_un_documento(consulta: str, documento: str) -> str:
        """Búsqueda semántica restringida a UNA sola ley (acepta nombre parcial, p. ej. '769' o 'ley 2251').
        Úsala cuando el usuario mencione una ley específica o para contrastar una norma con su reforma."""
        exacto, cand = _resolver(documento)
        if not exacto:
            return (f"Documento '{documento}' no encontrado o ambiguo. Coincidencias: {cand or 'ninguna'}. "
                    f"Disponibles: {list(_inventario())}")
        # 'filter' usa el metadato 'documento' guardado en la ingesta
        docs = vs.similarity_search(consulta, k=TOP_K, filter={"documento": exacto})
        texto, fuentes = _fmt_fragmentos(docs)
        traza.registrar(fuentes)
        return texto or f"Sin resultados en {exacto}."

    # --- Tool 5 (propia): lectura exacta de una página ---
    @tool
    def leer_pagina(documento: str, pagina: int) -> str:
        """Devuelve el texto completo de una página concreta de una ley (numeración desde 1, como en
        el PDF). Útil para verificar un artículo exacto o leer su contexto completo."""
        exacto, cand = _resolver(documento)
        if not exacto:
            return f"Documento '{documento}' no encontrado. Disponibles: {list(_inventario())}"
        paginas = _paginas_pdf(exacto)
        if not 1 <= pagina <= len(paginas):
            return f"{exacto} tiene {len(paginas)} páginas; la página {pagina} no existe."
        traza.registrar([f"{exacto}, pág. {pagina}"])
        return f"[Documento: {exacto} | Pág. {pagina}]\n{paginas[pagina - 1].page_content}"

    # --- Tool 6 (propia): cálculo de multas ---
    @tool
    def calcular_multa(valor_en_smdlv: float, descuento_porcentaje: float = 0.0,
                       smmlv: float | None = None) -> str:
        """Convierte una multa expresada en SMDLV (salarios mínimos diarios legales vigentes) a pesos
        colombianos. Primero busca en los documentos cuántos SMDLV corresponden a la infracción.
        - valor_en_smdlv: cantidad de SMDLV de la multa.
        - descuento_porcentaje: descuento que otorgue la ley (0 a 100), por defecto 0.
        - smmlv: salario mínimo mensual en pesos; si se omite se usa el configurado (SMMLV_COP)."""
        if valor_en_smdlv < 0 or not 0 <= descuento_porcentaje <= 100:
            return "Parámetros inválidos: el valor debe ser >= 0 y el descuento estar entre 0 y 100."
        base = smmlv or SMMLV_COP
        smdlv = base / 30                                  # 1 SMDLV = SMMLV / 30
        bruto = valor_en_smdlv * smdlv
        neto = bruto * (1 - descuento_porcentaje / 100)
        traza.registrar([f"cálculo local (SMMLV = ${base:,.0f})"])
        return (f"SMMLV usado: ${base:,.0f} | SMDLV: ${smdlv:,.0f}\n"
                f"Multa: {valor_en_smdlv} SMDLV = ${bruto:,.0f}\n"
                f"Descuento {descuento_porcentaje}% -> total a pagar: ${neto:,.0f} COP")

    return [buscar_en_documentos, buscar_en_web, listar_documentos,
            buscar_en_un_documento, leer_pagina, calcular_multa]


# ---------------------------------------------------------------------------
# 6. AGENTE: el LLM decide qué tool llamar (bucle de tool-calling)
# ---------------------------------------------------------------------------
def responder(pregunta: str, llm_tools, tools_por_nombre: dict, memoria: list, traza: Traza) -> str:
    # Mensajes = prompt del sistema + memoria de turnos previos + pregunta actual
    mensajes = [SystemMessage(SYSTEM_PROMPT)] + memoria + [HumanMessage(pregunta)]
    vistas = set()  # para evitar que el LLM haga la misma búsqueda varias veces
    
    for _ in range(MAX_ITERACIONES):
        ai = llm_tools.invoke(mensajes)   # el LLM responde o pide ejecutar tools
        mensajes.append(ai)
        if not ai.tool_calls:             # sin tools pendientes -> es la respuesta final
            break

        # Ejecutar cada tool que pidió el LLM y devolverle el resultado
        for call in ai.tool_calls:
            nombre, args = call["name"], call["args"]
            
            clave = (nombre, str(args))
            if clave in vistas:
                mensajes.append(ToolMessage(content="Ya hiciste esta búsqueda; responde con lo que tienes.",
                                            tool_call_id=call["id"], name=nombre))
                continue
            vistas.add(clave)
            
            print(f"\n🔧 Tool: {nombre}")
            print(f"   Argumentos: {args}")
            try:
                salida = tools_por_nombre[nombre].invoke(args)
            except Exception as e:
                salida = f"Error ejecutando {nombre}: {e}"
                salida = str(salida)[:5000]
            fuentes = traza.tomar()
            print(f"   Fuentes devueltas: {fuentes if fuentes else '(ninguna)'}")
            if traza.verbose:
                print(f"   Extracto: {str(salida)[:300]}...")
            mensajes.append(ToolMessage(content=str(salida), tool_call_id=call["id"], name=nombre))
    else:
        mensajes.append(AIMessage("Alcancé el límite de consultas sin una respuesta concluyente."))

    respuesta = mensajes[-1].content
    print("\n" + "=" * 60 + f"\n{NOMBRE_ASISTENTE}:\n" + "=" * 60)
    print(respuesta)
    print("=" * 60)

    # Memoria compacta: solo pregunta y respuesta final (sin el ruido de las tools)
    memoria.extend([HumanMessage(pregunta), AIMessage(respuesta)])
    del memoria[:-2 * MAX_TURNOS_MEMORIA]
    return respuesta


# ---------------------------------------------------------------------------
# 7. PROGRAMA PRINCIPAL: arranque y bucle conversacional
# ---------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--reindex", action="store_true", help="Reconstruye la base vectorial")
    ap.add_argument("--verbose", action="store_true", help="Muestra extractos de los resultados")
    args = ap.parse_args()

    # Validar claves antes de cargar modelos pesados
    faltan = [k for k in ("GROQ_API_KEY", "TAVILY_API_KEY") if not os.getenv(k)]
    if faltan:
        sys.exit(f"[ERROR] Faltan variables en .env: {', '.join(faltan)} (ver .env.example)")

    # Preparar base vectorial, tools y LLM
    vs = obtener_vector_store(cargar_embeddings(), args.reindex)
    traza = Traza(args.verbose)
    tools = crear_tools(vs, traza)
    tools_por_nombre = {t.name: t for t in tools}
    llm = ChatGroq(model=GROQ_MODEL, temperature=0.0)  # temperatura 0: respuestas deterministas
    llm_tools = llm.bind_tools(tools)                  # le enseña al LLM las tools disponibles
    print(f"[OK] LLM: {GROQ_MODEL} | tools: {', '.join(tools_por_nombre)}")

    # Bucle conversacional
    print(f"\n{NOMBRE_ASISTENTE} — {ROL_ASISTENTE}")
    print("Escribe tu pregunta ('salir' para terminar).")
    memoria: list = []
    while True:
        try:
            pregunta = input("\nPregunta> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not pregunta or pregunta.lower() in {"salir", "exit", "quit"}:
            break
        try:
            responder(pregunta, llm_tools, tools_por_nombre, memoria, traza)
        except Exception as e:  # p. ej. límite de la API de Groq: no tumba la conversación
            print(f"[ERROR] {e}")
    print("\n¡Hasta luego!")


if __name__ == "__main__":
    main()
