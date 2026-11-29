#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
CodeLens-IA  v1.0
=================
Analizador de código fuente que realiza tres análisis:

  1. DETECCIÓN DE IA: estima (0-100) qué tan probable es que el código haya
     sido generado con una herramienta de IA, explicando cada indicador.
  2. ERRORES: errores de sintaxis, bugs lógicos y bugs latentes.
  3. MALAS PRÁCTICAS: code smells, problemas de seguridad, estilo y diseño.

Lenguajes:
  - Python ............ análisis profundo con el árbol sintáctico (AST).
  - Java, JavaScript/TypeScript, C/C++, C#, PHP, Go ... análisis por patrones.

Uso:
  python codelens.py <archivo_o_carpeta> [--html reporte.html] [--json r.json]
                     [--config config.json] [--quiet]

Solo usa la biblioteca estándar (Python 3.8+). Los umbrales se pueden adaptar
con un archivo JSON (--config), sin tocar el código.
"""

import argparse
import ast
import builtins
import hashlib
import html
import io
import json
import os
import re
import sys
import tokenize
from dataclasses import dataclass, field, asdict
from datetime import datetime
from typing import Dict, List, Optional, Tuple

VERSION = "1.0"

# --------------------------------------------------------------------------
# Configuración (adaptable vía --config)
# --------------------------------------------------------------------------
CONFIG_DEFECTO = {
    "max_lineas_funcion": 50,
    "max_parametros": 5,
    "max_anidamiento": 4,
    "max_complejidad": 10,
    "max_largo_linea": 100,
    "max_lineas_archivo": 500,
    "min_lineas_duplicadas": 6,
    "numeros_permitidos": [0, 1, -1, 2, 10, 100],
    "max_reportes_por_regla": 8,
    "umbral_ia_alto": 60,
    "umbral_ia_bajo": 40,
}

EXTENSIONES = {
    ".py": "python",
    ".java": "java",
    ".js": "javascript", ".jsx": "javascript", ".mjs": "javascript",
    ".ts": "typescript", ".tsx": "typescript",
    ".c": "c", ".h": "c",
    ".cpp": "cpp", ".cc": "cpp", ".cxx": "cpp", ".hpp": "cpp",
    ".cs": "csharp",
    ".php": "php",
    ".go": "go",
}

SEVERIDAD_ORDEN = {"alta": 0, "media": 1, "baja": 2}


def clamp(v: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, v))


# --------------------------------------------------------------------------
# Modelos de datos
# --------------------------------------------------------------------------
@dataclass
class Hallazgo:
    tipo: str          # "error" | "mala_practica"
    severidad: str     # "alta" | "media" | "baja"
    linea: int
    regla: str
    mensaje: str
    sugerencia: str = ""


@dataclass
class Indicador:
    nombre: str
    valor: float       # 0..1  (1 = muy típico de código generado por IA)
    peso: float
    evidencia: str
    solo_si_presente: bool = False   # su ausencia no es evidencia de autoría humana


@dataclass
class Resultado:
    archivo: str
    lenguaje: str
    lineas_totales: int
    lineas_codigo: int = 0
    puntaje_ia: float = 0.0
    veredicto_ia: str = ""
    confianza_ia: str = ""
    indicadores: List[Indicador] = field(default_factory=list)
    hallazgos: List[Hallazgo] = field(default_factory=list)

    @property
    def errores(self):
        return [h for h in self.hallazgos if h.tipo == "error"]

    @property
    def malas_practicas(self):
        return [h for h in self.hallazgos if h.tipo == "mala_practica"]


class Colector:
    """Acumula hallazgos evitando duplicados y limitando repeticiones por regla."""

    def __init__(self, cfg):
        self.cfg = cfg
        self.items: List[Hallazgo] = []
        self._vistos = set()
        self._conteo: Dict[str, int] = {}
        self._omitidos: Dict[str, Tuple[int, Hallazgo]] = {}

    def add(self, tipo, severidad, linea, regla, mensaje, sugerencia=""):
        clave = (regla, linea, mensaje)
        if clave in self._vistos:
            return
        self._vistos.add(clave)
        n = self._conteo.get(regla, 0)
        if n >= self.cfg["max_reportes_por_regla"]:
            prev = self._omitidos.get(regla)
            self._omitidos[regla] = ((prev[0] if prev else 0) + 1,
                                     Hallazgo(tipo, severidad, linea, regla, mensaje, sugerencia))
            return
        self._conteo[regla] = n + 1
        self.items.append(Hallazgo(tipo, severidad, int(linea or 0), regla, mensaje, sugerencia))

    def finalizar(self) -> List[Hallazgo]:
        for regla, (cant, ejemplo) in self._omitidos.items():
            self.items.append(Hallazgo(
                ejemplo.tipo, "baja", 0, regla,
                f"... y {cant} ocurrencia(s) más de '{regla}' no listadas individualmente.",
                ejemplo.sugerencia))
        self.items.sort(key=lambda h: (0 if h.tipo == "error" else 1,
                                       SEVERIDAD_ORDEN.get(h.severidad, 3), h.linea or 10**9))
        return self.items


# --------------------------------------------------------------------------
# Patrones compartidos
# --------------------------------------------------------------------------
RE_SECRETO = re.compile(
    r"""(?i)\b\w*(password|passwd|pwd|secret|api[_-]?key|apikey|token|access[_-]?key|"""
    r"""clave|contrase(?:ñ|n)a)\w*\s*(?::\s*\w+\s*)?[:=]\s*[fbru]?["']([^"'\s]{3,})["']""")

RE_COMENTARIO_TUTORIAL = re.compile(
    r"""(?ix)^\s*(
        (step|paso)\s*\d | initiali[sz]e | inicializ | create\s | crea(r)?\s | check\s | checks\s |
        verific | comprob | valida | calculate | calcula | return(s)?\s | retorna | devuelve |
        define\s | defin(e|ir)\s | loop\s | iterate | itera | recorre | get\s | obtene?r? |
        set\s | establece | handle | manej | example | ejemplo | import\s | importa |
        this\s(function|method|class|module|script) | est[ae]\s(funci[oó]n|m[eé]todo|clase|m[oó]dulo|script) |
        helper | auxiliar | main\s | (la\s)?funci[oó]n\s+principal | update\s | actualiza |
        add\s | agrega | a[ñn]ade | print\s | imprime | mostrar | muestra | convert | convierte |
        ensure | asegura | note\s*: | nota\s*: | edge\scase | caso\sborde | store | almacena |
        read\s | lee(r)?\s | write\s | escribe | process | procesa | parse | build\s | construye |
        call\s | llama(r)?\s | use\s | usa(r)?\s | if\s+the | si\s+el | si\s+la | otherwise | de\slo\scontrario
    )""")

RE_ARTEFACTO_CHAT = re.compile(
    r"""(?i)(```|\bhere'?s\b|\bhere\sis\b|aqu[ií]\stienes|aqu[ií]\sest[aá]|\bcertainly\b|
    \bas\san\sai\b|como\s(una\s)?ia\b|your[_\s-]?api[_\s-]?key|\byour_\w+|\bYOUR_[A-Z_]+|<your[\w\s-]*>|
    path/to/|example\.com|feel\sfree|si[ée]ntete\slibre|replace\swith|reempl[aá]za(lo)?\scon|
    in\sa\sreal(-world)?\s(application|scenario|app|implementation)|en\sun\s(entorno|escenario|caso|sistema)\sreal|
    for\sdemonstration|para\s(fines\s(de\s)?)?demostraci[oó]n|simplified\sversion|versi[oó]n\ssimplificada|
    [✅❌⚠\U0001F680\U0001F4CA\U0001F4A1\U0001F389\U0001F50D\U0001F4DD✨])""", re.X)

RE_MARCA_HUMANA = re.compile(
    r"""(?i)(\bojo\b|jaja|jeje|\bxd\b|no\ss[eé]\s(por\s?qu[eé]|porque)|\bnose\b|\?\?|!!|chapuza|parche|
    \bwtf\b|\bidk\b|\blol\b|no\stocar|no\sborrar|\bmagia\b|\bprofe\b|\btarea\b|asdf|\bkk\b|ya\sfunciona|
    no\sfunciona|arreglar|\bfix\s?me\b|temporal\b|provisional\b|\bpq\b|\bxq\b|\bq\b)""", re.X)

RE_TODO = re.compile(r"\b(TODO|FIXME|XXX|HACK|BUG)\b")

RE_PRINT_DEBUG = re.compile(
    r"""(?i)(print|console\.log|System\.out\.print\w*|printf|echo|Console\.Write\w*|fmt\.Print\w*)\s*\(?\s*[fb]?["'][^"']*"""
    r"""(\baqu[ií]\b|\bhere\b|\btest\b|\bprueba\b|\bdebug\b|\bllega\b|\bentr[oó]\b|\bpas[oó]\b|xxx|asdf|\bok\d*\b|\bchecking\b|-{3,}|\*{3,})""")

RE_VALIDACION_PLANTILLA = re.compile(
    r"""(raise\s+(ValueError|TypeError|KeyError|IndexError|RuntimeError|NotImplementedError)\s*\(|
    throw\s+new\s+(IllegalArgumentException|IllegalStateException|Error|TypeError|RangeError|
    ArgumentException|ArgumentNullException|ArgumentOutOfRangeException|InvalidArgumentException|
    InvalidOperationException)\b|if\s+not\s+isinstance\s*\(|logger\.(error|exception|warning)\s*\(|
    logging\.(error|exception|warning)\s*\(|console\.error\s*\(|print\s*\(\s*f?["']Error)""", re.X)

RE_DEMO = re.compile(r"(?i)(example\s+usage|usage\s+example|ejemplo\s+de\s+uso|\bdemo\b|demostraci[oó]n|"
                     r"sample\s+usage|test\s+the|probar\s+(la|el|las|los)|prueba\s+de\s+(la|el))")


# --------------------------------------------------------------------------
# Utilidades de texto
# --------------------------------------------------------------------------
def leer_archivo(ruta: str) -> str:
    for enc in ("utf-8", "latin-1"):
        try:
            with open(ruta, encoding=enc) as fh:
                return fh.read()
        except UnicodeDecodeError:
            continue
    raise IOError(f"No se pudo leer {ruta}")


def escanear_c_like(texto: str, lenguaje: str):
    """Separa comentarios y vacía literales de texto (conserva saltos de línea).

    Devuelve (codigo_limpio, comentarios) donde comentarios = [(linea_ini, linea_fin, texto)].
    """
    salida = []
    comentarios = []
    i, n = 0, len(texto)
    linea = 1
    while i < n:
        c = texto[i]
        sig = texto[i + 1] if i + 1 < n else ""
        if (c == "/" and sig == "/") or (c == "#" and lenguaje == "php"):
            j = texto.find("\n", i)
            j = n if j == -1 else j
            comentarios.append((linea, linea, texto[i:j]))
            salida.append(" " * (j - i))
            i = j
        elif c == "/" and sig == "*":
            j = texto.find("*/", i + 2)
            j = n if j == -1 else j + 2
            bloque = texto[i:j]
            comentarios.append((linea, linea + bloque.count("\n"), bloque))
            salida.append(re.sub(r"[^\n]", " ", bloque))
            linea += bloque.count("\n")
            i = j
        elif c in "\"'`" and not (c == "'" and lenguaje in ("c", "cpp", "java", "csharp", "go")
                                  and i + 2 < n and texto[i + 2] == "'"):
            q = c
            j = i + 1
            while j < n and texto[j] != q:
                if texto[j] == "\\":
                    j += 1
                elif texto[j] == "\n" and q != "`":
                    break
                j += 1
            lit = texto[i:j + 1]
            interior = lit[1:-1] if lit.endswith(q) and len(lit) >= 2 else lit[1:]
            salida.append(q + re.sub(r"[^\n]", " ", interior) + (q if lit.endswith(q) and len(lit) >= 2 else ""))
            linea += lit.count("\n")
            i = j + 1
        else:
            if c == "\n":
                linea += 1
            salida.append(c)
            i += 1
    return "".join(salida), comentarios


def limpiar_python(texto: str):
    """Devuelve (codigo_sin_comentarios_ni_contenido_de_strings, comentarios[(l, l, txt)])."""
    lineas = texto.splitlines()
    comentarios = []
    limpio = [list(l) for l in lineas]
    try:
        for tok in tokenize.generate_tokens(io.StringIO(texto).readline):
            if tok.type == tokenize.COMMENT:
                (sl, sc), _ = tok.start, tok.end
                if sl <= 2 and (tok.string.startswith("#!") or "coding" in tok.string):
                    pass
                else:
                    comentarios.append((sl, sl, tok.string))
                if sl - 1 < len(limpio):
                    for k in range(sc, len(limpio[sl - 1])):
                        limpio[sl - 1][k] = " "
            elif tok.type == tokenize.STRING:
                (sl, sc), (el, ec) = tok.start, tok.end
                for ln in range(sl, el + 1):
                    if ln - 1 >= len(limpio):
                        break
                    ini = sc if ln == sl else 0
                    fin = ec if ln == el else len(limpio[ln - 1])
                    for k in range(ini, min(fin, len(limpio[ln - 1]))):
                        if limpio[ln - 1][k] not in "\"'":
                            limpio[ln - 1][k] = " "
    except (tokenize.TokenError, IndentationError, SyntaxError):
        comentarios = []
        for i, l in enumerate(lineas, 1):
            m = re.search(r"(^|\s)(#.*)$", l)
            if m and not (i <= 2 and (m.group(2).startswith("#!") or "coding" in m.group(2))):
                comentarios.append((i, i, m.group(2)))
        return texto, comentarios
    return "\n".join("".join(l) for l in limpio), comentarios


def lineas_de_comentario(comentarios) -> List[str]:
    """Convierte la lista de comentarios en líneas de texto limpias (sin //, #, *)."""
    res = []
    for _, _, txt in comentarios:
        for parte in txt.splitlines():
            p = re.sub(r"^\s*(/\*\*?|\*/|\*|//+|#+)\s?", "", parte).strip()
            p = re.sub(r"\*/\s*$", "", p).strip()
            if p:
                res.append(p)
    return res


def es_codigo_comentado(txt: str, lenguaje: str) -> bool:
    t = re.sub(r"^\s*(#+|//+|/\*+|\*)\s?", "", txt).strip()
    t = re.sub(r"\*/\s*$", "", t).strip()
    if len(t) < 4:
        return False
    if lenguaje == "python":
        if re.match(r"^[A-ZÁÉÍÓÚa-záéíóúñ]+(\s+[a-záéíóúñ]+){3,}[.:]?$", t):
            return False  # frase en lenguaje natural
        try:
            arbol = ast.parse(t)
            return any(isinstance(n, (ast.Assign, ast.AugAssign, ast.Call, ast.Return, ast.Import,
                                      ast.ImportFrom, ast.If, ast.For, ast.While, ast.FunctionDef))
                       for n in ast.walk(arbol))
        except SyntaxError:
            return bool(re.match(r"^(if|for|while|def|return|print|import)\b.*[:)]$", t))
    return bool(re.search(r";\s*$", t) or re.match(
        r"^(if|for|while|return|int|var|let|const|System\.|console\.|printf|std::|\w+\s*=\s*[^=])", t)
        and re.search(r"[;(){}=]", t))


def detectar_duplicados(lineas_codigo: List[str], col: Colector, cfg):
    """Busca bloques de N líneas significativas repetidos (copiar/pegar)."""
    n = cfg["min_lineas_duplicadas"]
    triviales = {"", "{", "}", "};", ")", "]", "else:", "else", "} else {", "try:", "pass", "break;",
                 "break", "return;", "return", "end", "});", "*/", "/*", "default:", "continue;"}
    sig = []
    for num, l in enumerate(lineas_codigo, 1):
        norm = re.sub(r"\s+", " ", l.strip())
        if norm in triviales or len(norm) < 4:
            continue
        sig.append((num, norm))
    vistos: Dict[str, int] = {}
    reportados = set()
    ultimo_fin = -1
    for k in range(len(sig) - n + 1):
        ventana = sig[k:k + n]
        h = hashlib.md5("\n".join(x[1] for x in ventana).encode()).hexdigest()
        ini = ventana[0][0]
        if h in vistos:
            idx_prev = vistos[h]
            prev_ini = sig[idx_prev][0]
            if k - idx_prev >= n and ini > ultimo_fin and prev_ini not in reportados:
                col.add("mala_practica", "media", ini, "codigo-duplicado",
                        f"Bloque de {n}+ líneas duplicado (también en la línea {prev_ini}).",
                        "Extraer la lógica repetida a una función reutilizable (principio DRY).")
                reportados.add(prev_ini)
                ultimo_fin = ventana[-1][0]
        else:
            vistos[h] = k


def chequeos_comunes_texto(lineas: List[str], col: Colector, cfg, lenguaje: str):
    """Chequeos independientes del lenguaje sobre el texto original."""
    for i, l in enumerate(lineas, 1):
        if len(l) > cfg["max_largo_linea"]:
            col.add("mala_practica", "baja", i, "linea-larga",
                    f"Línea de {len(l)} caracteres (máx. {cfg['max_largo_linea']}).",
                    "Dividir la expresión o extraer variables intermedias para mejorar la legibilidad.")
        m = RE_SECRETO.search(l)
        if m and not re.search(r"(?i)(getenv|environ|input\(|process\.env|<|example|xxx|\*\*\*)", l):
            col.add("mala_practica", "alta", i, "secreto-hardcodeado",
                    f"Credencial/secreto escrito directamente en el código ('{m.group(1)}').",
                    "Leer secretos desde variables de entorno o un gestor de secretos; nunca versionarlos.")
        if RE_TODO.search(l) and re.search(r"(#|//|/\*|\*)", l):
            col.add("mala_practica", "baja", i, "codigo-pendiente",
                    "Marcador TODO/FIXME: hay código incompleto o pendiente de corrección.",
                    "Completar la tarea o registrarla en el gestor de incidencias.")
        if RE_PRINT_DEBUG.search(l):
            col.add("mala_practica", "baja", i, "print-depuracion",
                    "Mensaje de depuración olvidado en el código.",
                    "Eliminarlo o usar un logger con nivel DEBUG.")
    if lenguaje != "python":
        for i, l in enumerate(lineas, 1):
            if re.search(r"""(?i)["'`][^"'`]*\b(SELECT|INSERT\s+INTO|UPDATE|DELETE\s+FROM)\b[^;\n]*["'`]\s*(\+|\.)\s*\$?\w""", l) \
                    or re.search(r"""(?i)["'`][^"'`]*\b(SELECT|INSERT\s+INTO|UPDATE|DELETE\s+FROM)\b[^"'`]*(\$\{|\{\$|\$[a-z_])""", l):
                col.add("mala_practica", "alta", i, "inyeccion-sql",
                        "Consulta SQL construida concatenando/interpolando variables: riesgo de inyección SQL.",
                        "Usar consultas parametrizadas (PreparedStatement, PDO::prepare, placeholders ?).")
    if len(lineas) > cfg["max_lineas_archivo"]:
        col.add("mala_practica", "baja", 1, "archivo-largo",
                f"El archivo tiene {len(lineas)} líneas (máx. {cfg['max_lineas_archivo']}).",
                "Dividir en módulos con responsabilidades separadas (alta cohesión).")
    indent_tabs = any(l.startswith("\t") for l in lineas)
    indent_esp = any(l.startswith("  ") for l in lineas)
    if indent_tabs and indent_esp:
        col.add("mala_practica", "media" if lenguaje == "python" else "baja", 1, "indentacion-mixta",
                "Se mezclan tabulaciones y espacios para indentar.",
                "Usar un solo estilo (recomendado: 4 espacios) y un formateador automático.")


# --------------------------------------------------------------------------
# Análisis de Python (AST)
# --------------------------------------------------------------------------
BUILTINS_SOMBREABLES = {"list", "dict", "str", "int", "float", "id", "input", "sum", "max", "min", "len",
                        "type", "filter", "map", "set", "tuple", "object", "range", "open", "format",
                        "next", "iter", "hash", "all", "any", "bytes", "sorted", "zip", "print", "file"}
METODOS_RETORNAN_NONE = {"sort", "reverse", "append", "extend", "insert", "remove", "clear"}
NOMBRES_CORTOS_OK = {"i", "j", "k", "_", "x", "y", "z", "n", "m", "e", "f", "a", "b"}


def _es_num(nodo) -> bool:
    return isinstance(nodo, ast.Constant) and isinstance(nodo.value, (int, float)) and not isinstance(nodo.value, bool)


def _termina(stmts) -> bool:
    """True si la secuencia de sentencias siempre termina con return/raise."""
    if not stmts:
        return False
    ult = stmts[-1]
    if isinstance(ult, (ast.Return, ast.Raise)):
        return True
    if isinstance(ult, ast.If):
        return _termina(ult.body) and _termina(ult.orelse)
    if isinstance(ult, ast.Try):
        if ult.finalbody and _termina(ult.finalbody):
            return True
        cuerpo = ult.orelse if ult.orelse else ult.body
        return _termina(cuerpo) and all(_termina(h.body) for h in ult.handlers)
    if isinstance(ult, (ast.With, ast.AsyncWith)):
        return _termina(ult.body)
    if isinstance(ult, ast.While) and isinstance(ult.test, ast.Constant) and ult.test.value is True:
        return True
    if isinstance(ult, ast.Expr) and isinstance(ult.value, ast.Call):
        f = ult.value.func
        nombre = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")
        return nombre in ("exit", "abort", "_exit")
    if hasattr(ast, "Match") and isinstance(ult, ast.Match):
        return all(_termina(c.body) for c in ult.cases) and any(
            isinstance(c.pattern, ast.MatchAs) and c.pattern.pattern is None for c in ult.cases)
    return False


def _walk_sin_funciones(nodo):
    """Recorre el árbol sin entrar en funciones/clases anidadas."""
    pila = list(ast.iter_child_nodes(nodo))
    while pila:
        n = pila.pop()
        yield n
        if not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            pila.extend(ast.iter_child_nodes(n))


def _profundidad(stmts, nivel=0) -> int:
    maxp = nivel
    for s in stmts:
        if isinstance(s, (ast.If, ast.For, ast.AsyncFor, ast.While, ast.With, ast.AsyncWith, ast.Try)):
            for campo in ("body", "orelse", "finalbody"):
                sub = getattr(s, campo, None) or []
                # un "elif" no suma nivel de anidamiento
                extra = 0 if (campo == "orelse" and len(sub) == 1 and isinstance(sub[0], ast.If)) else 1
                maxp = max(maxp, _profundidad(sub, nivel + extra))
            for h in getattr(s, "handlers", []):
                maxp = max(maxp, _profundidad(h.body, nivel + 1))
    return maxp


def _complejidad(func) -> int:
    c = 1
    for n in _walk_sin_funciones(func):
        if isinstance(n, (ast.If, ast.For, ast.AsyncFor, ast.While, ast.IfExp, ast.ExceptHandler, ast.Assert)):
            c += 1
        elif isinstance(n, ast.BoolOp):
            c += len(n.values) - 1
        elif isinstance(n, ast.comprehension):
            c += 1 + len(n.ifs)
    return c


def analizar_python(texto: str, cfg, col: Colector) -> dict:
    lineas = texto.splitlines()
    limpio, comentarios = limpiar_python(texto)
    perfil = perfil_base(texto, limpio, comentarios, "python")
    chequeos_comunes_texto(lineas, col, cfg, "python")
    detectar_duplicados([re.sub(r"#.*$", "", l) for l in limpio.splitlines()], col, cfg)

    try:
        arbol = ast.parse(texto)
    except SyntaxError as e:
        tipo = "indentación" if isinstance(e, IndentationError) else "sintaxis"
        col.add("error", "alta", e.lineno or 0, "error-sintaxis",
                f"Error de {tipo}: {e.msg}." + (f" Código: '{(e.text or '').strip()}'" if e.text else ""),
                "Corregir la sintaxis; el programa no puede ejecutarse hasta resolverlo.")
        return perfil

    # ---------- Recolección de definiciones ----------
    definidos = set(dir(builtins)) | {"__name__", "__file__", "__doc__", "__builtins__", "__spec__",
                                      "__package__", "__loader__", "__path__", "__annotations__",
                                      "__class__", "__qualname__", "__module__", "__dict__"}
    import_estrella = False
    importados: Dict[str, int] = {}
    for n in ast.walk(arbol):
        if isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del)):
            definidos.add(n.id)
        elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            definidos.add(n.name)
        elif isinstance(n, ast.arg):
            definidos.add(n.arg)
        elif isinstance(n, ast.alias):
            nombre = n.asname or n.name.split(".")[0]
            definidos.add(nombre)
        elif isinstance(n, ast.ExceptHandler) and n.name:
            definidos.add(n.name)
        elif isinstance(n, (ast.Global, ast.Nonlocal)):
            definidos.update(n.names)
        elif type(n).__name__ in ("MatchAs", "MatchStar") and getattr(n, "name", None):
            definidos.add(n.name)
        elif type(n).__name__ == "MatchMapping" and getattr(n, "rest", None):
            definidos.add(n.rest)
        if isinstance(n, ast.ImportFrom) and any(a.name == "*" for a in n.names):
            import_estrella = True
            col.add("mala_practica", "media", n.lineno, "import-comodin",
                    f"'from {n.module} import *' contamina el espacio de nombres.",
                    "Importar explícitamente solo los nombres necesarios.")
        if isinstance(n, (ast.Import, ast.ImportFrom)) and n.col_offset == 0:
            for a in n.names:
                if a.name != "*":
                    importados.setdefault(a.asname or a.name.split(".")[0], n.lineno)

    usados = {n.id for n in ast.walk(arbol) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}
    tiene_all = "__all__" in definidos

    # ---------- ERRORES ----------
    if not import_estrella:
        reportados = set()
        for n in ast.walk(arbol):
            if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and n.id not in definidos \
                    and n.id not in reportados:
                reportados.add(n.id)
                col.add("error", "alta", n.lineno, "nombre-no-definido",
                        f"Se usa '{n.id}' pero nunca se define ni importa (NameError en ejecución).",
                        "Definir/importar la variable o corregir el nombre (posible error tipográfico).")

    funciones_modulo: Dict[str, Tuple[int, Optional[int], int]] = {}
    conteo_defs: Dict[str, int] = {}
    for s in arbol.body:
        if isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef)):
            conteo_defs[s.name] = conteo_defs.get(s.name, 0) + 1
            a = s.args
            pos = list(getattr(a, "posonlyargs", [])) + list(a.args)
            minimo = len(pos) - len(a.defaults) + sum(1 for d in a.kw_defaults if d is None)
            maximo = None if (a.vararg or a.kwarg) else len(pos) + len(a.kwonlyargs)
            funciones_modulo[s.name] = (minimo, maximo, s.lineno)

    with_ctx = set()
    for n in ast.walk(arbol):
        if isinstance(n, (ast.With, ast.AsyncWith)):
            for it in n.items:
                with_ctx.add(id(it.context_expr))

    builtins_reportados = set()
    for n in ast.walk(arbol):
        # Código inalcanzable
        for campo in ("body", "orelse", "finalbody"):
            bloque = getattr(n, campo, None)
            if isinstance(bloque, list):
                for idx, s in enumerate(bloque[:-1]):
                    if isinstance(s, (ast.Return, ast.Raise, ast.Continue, ast.Break)):
                        sig = bloque[idx + 1]
                        col.add("error", "media", sig.lineno, "codigo-inalcanzable",
                                f"Código inalcanzable después de '{type(s).__name__.lower()}' "
                                f"(línea {s.lineno}); nunca se ejecutará.",
                                "Eliminar el código muerto o revisar la lógica del flujo.")
                        break
        # División por cero literal
        if isinstance(n, ast.BinOp) and isinstance(n.op, (ast.Div, ast.FloorDiv, ast.Mod)) \
                and isinstance(n.right, ast.Constant) and n.right.value == 0 \
                and not isinstance(n.right.value, bool):
            col.add("error", "alta", n.lineno, "division-por-cero",
                    "División entre la constante 0 (ZeroDivisionError).",
                    "Corregir el divisor o validar que no sea cero antes de dividir.")
        # 'is' con literales
        if isinstance(n, ast.Compare):
            for op, comp in zip(n.ops, n.comparators):
                if isinstance(op, (ast.Is, ast.IsNot)) and isinstance(comp, ast.Constant) \
                        and isinstance(comp.value, (str, int, float)) and not isinstance(comp.value, bool):
                    col.add("error", "media", n.lineno, "is-con-literal",
                            "Se compara con 'is' contra un literal; compara identidad, no valor.",
                            "Usar '==' / '!=' para comparar valores.")
                if isinstance(op, (ast.Eq, ast.NotEq)) and isinstance(comp, ast.Constant):
                    if comp.value is None:
                        col.add("mala_practica", "baja", n.lineno, "comparacion-none",
                                "Comparación con None usando '=='/'!='.", "Usar 'is None' / 'is not None' (PEP 8).")
                    elif isinstance(comp.value, bool):
                        col.add("mala_practica", "baja", n.lineno, "comparacion-bool",
                                "Comparación explícita con True/False.", "Usar directamente 'if cond:' o 'if not cond:'.")
                if isinstance(op, (ast.Eq, ast.NotEq)) and isinstance(n.left, ast.Call) \
                        and getattr(n.left.func, "id", "") == "type":
                    col.add("mala_practica", "baja", n.lineno, "type-en-vez-de-isinstance",
                            "Se compara type(x) == ...", "Usar isinstance(x, Tipo) (respeta herencia).")
        # Asignar resultado de métodos que retornan None
        if isinstance(n, ast.Assign) and isinstance(n.value, ast.Call) \
                and isinstance(n.value.func, ast.Attribute) and n.value.func.attr in METODOS_RETORNAN_NONE:
            col.add("error", "alta", n.lineno, "asigna-none",
                    f"'.{n.value.func.attr}()' modifica en el lugar y retorna None; la variable quedará en None.",
                    f"Llamar '.{n.value.func.attr}()' sin asignar, o usar sorted()/reversed() si se necesita copia.")
        # Llamada con número incorrecto de argumentos
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in funciones_modulo \
                and conteo_defs.get(n.func.id) == 1:
            if not any(isinstance(a, ast.Starred) for a in n.args) and not any(k.arg is None for k in n.keywords):
                minimo, maximo, ldef = funciones_modulo[n.func.id]
                total = len(n.args) + len(n.keywords)
                if (maximo is not None and total > maximo) or total < minimo:
                    esperado = f"{minimo}" if minimo == maximo else f"{minimo}..{maximo if maximo is not None else '∞'}"
                    col.add("error", "alta", n.lineno, "argumentos-incorrectos",
                            f"'{n.func.id}()' recibe {total} argumento(s) pero espera {esperado} "
                            f"(definida en línea {ldef}) → TypeError.",
                            "Ajustar la llamada a la firma de la función.")
        # Diccionario con claves duplicadas
        if isinstance(n, ast.Dict):
            vistas = set()
            for k in n.keys:
                if isinstance(k, ast.Constant):
                    if k.value in vistas:
                        col.add("error", "media", k.lineno, "clave-duplicada",
                                f"Clave duplicada {k.value!r} en el diccionario; el primer valor se pierde.",
                                "Eliminar o renombrar la clave repetida.")
                    vistas.add(k.value)
        # Bucle infinito
        if isinstance(n, ast.While) and isinstance(n.test, ast.Constant) and n.test.value in (True, 1):
            sale = False
            pila = list(n.body)
            while pila:
                s = pila.pop()
                if isinstance(s, (ast.Return, ast.Raise)):
                    sale = True
                    break
                if isinstance(s, ast.Break):
                    sale = True
                    break
                if isinstance(s, ast.Call):
                    nombre = s.func.attr if isinstance(s.func, ast.Attribute) else getattr(s.func, "id", "")
                    if nombre in ("exit", "_exit", "abort"):
                        sale = True
                        break
                if isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
                    continue
                for hijo in ast.iter_child_nodes(s):
                    if isinstance(hijo, (ast.For, ast.While, ast.AsyncFor)):
                        # un break interno no rompe el bucle externo, pero return/raise sí
                        pila.extend(x for x in ast.walk(hijo) if isinstance(x, (ast.Return, ast.Raise, ast.Call)))
                    else:
                        pila.append(hijo)
            if not sale:
                col.add("error", "alta", n.lineno, "bucle-infinito",
                        "'while True' sin break/return/raise: bucle infinito.",
                        "Agregar una condición de salida.")
        # Recursos sin cerrar
        if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "open" and id(n) not in with_ctx:
            col.add("mala_practica", "media", n.lineno, "recurso-sin-with",
                    "Archivo abierto sin 'with': puede quedar abierto si ocurre una excepción.",
                    "Usar 'with open(...) as f:' (cierre automático).")
        # Excepciones
        if isinstance(n, ast.ExceptHandler):
            silencio = all(isinstance(s, (ast.Pass, ast.Continue)) or
                           (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant)) for s in n.body)
            if n.type is None:
                col.add("mala_practica", "alta" if silencio else "media", n.lineno, "except-desnudo",
                        "'except:' sin tipo captura TODO (incluso KeyboardInterrupt/SystemExit)"
                        + (" y además silencia el error." if silencio else "."),
                        "Capturar excepciones específicas (ValueError, KeyError, ...).")
            elif silencio:
                col.add("mala_practica", "alta", n.lineno, "excepcion-silenciada",
                        "La excepción se captura y se ignora (pass); los errores quedan ocultos.",
                        "Registrar (logging) o manejar el error de forma explícita.")
            elif isinstance(n.type, ast.Name) and n.type.id in ("Exception", "BaseException") \
                    and not any(isinstance(x, ast.Raise) for x in ast.walk(n)):
                col.add("mala_practica", "baja", n.lineno, "except-generico",
                        f"Se captura '{n.type.id}' de forma genérica.",
                        "Capturar solo las excepciones esperadas y dejar propagar las demás.")
        # Seguridad
        if isinstance(n, ast.Call):
            nombre = getattr(n.func, "id", "")
            if nombre in ("eval", "exec"):
                col.add("mala_practica", "alta", n.lineno, "eval-exec",
                        f"Uso de {nombre}(): permite ejecutar código arbitrario.",
                        "Usar ast.literal_eval, json.loads o lógica explícita.")
            if isinstance(n.func, ast.Attribute) and n.func.attr in ("execute", "executemany", "raw") and n.args:
                a0 = n.args[0]
                dinamico = isinstance(a0, ast.JoinedStr) or \
                    (isinstance(a0, ast.BinOp) and isinstance(a0.op, (ast.Add, ast.Mod))) or \
                    (isinstance(a0, ast.Call) and isinstance(a0.func, ast.Attribute) and a0.func.attr == "format")
                if dinamico:
                    col.add("mala_practica", "alta", n.lineno, "inyeccion-sql",
                            "Consulta SQL construida concatenando/formateando texto: riesgo de inyección SQL.",
                            "Usar consultas parametrizadas: cursor.execute('... WHERE id = ?', (valor,)).")
            for kw in n.keywords:
                if kw.arg and re.search(r"(?i)(password|passwd|secret|api_?key|token)", kw.arg) \
                        and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str) \
                        and len(kw.value.value) >= 3:
                    col.add("mala_practica", "alta", n.lineno, "secreto-hardcodeado",
                            f"Credencial escrita en el código (argumento '{kw.arg}').",
                            "Leer secretos desde variables de entorno o un gestor de secretos.")
        if isinstance(n, ast.Global):
            col.add("mala_practica", "media", n.lineno, "variable-global",
                    f"Uso de 'global {', '.join(n.names)}': estado compartido difícil de rastrear.",
                    "Pasar los datos como parámetros/retornos o encapsularlos en una clase.")
        if isinstance(n, ast.For) and isinstance(n.iter, ast.Call) and getattr(n.iter.func, "id", "") == "range" \
                and len(n.iter.args) == 1 and isinstance(n.iter.args[0], ast.Call) \
                and getattr(n.iter.args[0].func, "id", "") == "len":
            col.add("mala_practica", "baja", n.lineno, "range-len",
                    "Iteración con 'range(len(...))'.", "Iterar directamente o usar enumerate().")
        if isinstance(n, (ast.For, ast.While)):
            for s in _walk_sin_funciones(n):
                if isinstance(s, ast.AugAssign) and isinstance(s.op, ast.Add) and \
                        (isinstance(s.value, ast.JoinedStr) or
                         (isinstance(s.value, ast.Constant) and isinstance(s.value.value, str))):
                    col.add("mala_practica", "baja", s.lineno, "concatenacion-en-bucle",
                            "Concatenación de strings con '+=' dentro de un bucle (O(n²)).",
                            "Acumular en una lista y usar ''.join(lista).")
        # Nombres que ocultan funciones integradas
        nombre_def = None
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
            nombre_def = n.id
        elif isinstance(n, ast.arg):
            nombre_def = n.arg
        elif isinstance(n, (ast.FunctionDef, ast.ClassDef)):
            nombre_def = n.name
        if nombre_def in BUILTINS_SOMBREABLES and nombre_def not in builtins_reportados:
            builtins_reportados.add(nombre_def)
            col.add("mala_practica", "media", getattr(n, "lineno", 0), "oculta-builtin",
                    f"El nombre '{nombre_def}' oculta la función integrada de Python.",
                    "Usar un nombre más descriptivo (p.ej. 'lista_alumnos').")

    # Funciones redefinidas / métodos sin self
    for nodo in ast.walk(arbol):
        cuerpo = getattr(nodo, "body", None)
        if isinstance(nodo, (ast.Module, ast.ClassDef)) and isinstance(cuerpo, list):
            vistos = {}
            for s in cuerpo:
                if isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef)) and not s.decorator_list:
                    if s.name in vistos:
                        col.add("error", "media", s.lineno, "funcion-redefinida",
                                f"'{s.name}' se define de nuevo (antes en línea {vistos[s.name]}); "
                                "la primera definición queda anulada.",
                                "Renombrar o eliminar la definición duplicada.")
                    vistos[s.name] = s.lineno
        if isinstance(nodo, ast.ClassDef):
            for s in nodo.body:
                if isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    decos = {getattr(d, "id", getattr(d, "attr", "")) for d in s.decorator_list}
                    if "staticmethod" not in decos and not s.args.args and not s.args.vararg \
                            and not getattr(s.args, "posonlyargs", []):
                        col.add("error", "alta", s.lineno, "metodo-sin-self",
                                f"El método '{s.name}' no recibe 'self' → TypeError al invocarlo desde una instancia.",
                                "Agregar 'self' como primer parámetro o decorarlo con @staticmethod.")

    # ---------- Funciones: métricas y bugs latentes ----------
    sin_doc = []
    for f in ast.walk(arbol):
        if not isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        a = f.args
        for d in list(a.defaults) + [d for d in a.kw_defaults if d is not None]:
            if isinstance(d, (ast.List, ast.Dict, ast.Set)) or \
                    (isinstance(d, ast.Call) and getattr(d.func, "id", "") in ("list", "dict", "set")):
                col.add("error", "media", f.lineno, "default-mutable",
                        f"'{f.name}' usa un valor por defecto mutable: se comparte entre llamadas (bug latente).",
                        "Usar None como defecto y crear la lista/dict dentro de la función.")
        largo = (getattr(f, "end_lineno", f.lineno) or f.lineno) - f.lineno + 1
        if largo > cfg["max_lineas_funcion"]:
            col.add("mala_practica", "media", f.lineno, "funcion-larga",
                    f"'{f.name}' tiene {largo} líneas (máx. {cfg['max_lineas_funcion']}).",
                    "Dividir en funciones más pequeñas con una sola responsabilidad.")
        nparams = len(a.args) + len(a.kwonlyargs) + len(getattr(a, "posonlyargs", []))
        nparams -= 1 if a.args and a.args[0].arg in ("self", "cls") else 0
        if nparams > cfg["max_parametros"]:
            col.add("mala_practica", "media", f.lineno, "demasiados-parametros",
                    f"'{f.name}' recibe {nparams} parámetros (máx. {cfg['max_parametros']}).",
                    "Agrupar parámetros en un objeto/dataclass.")
        prof = _profundidad(f.body)
        if prof > cfg["max_anidamiento"]:
            col.add("mala_practica", "media", f.lineno, "anidamiento-profundo",
                    f"'{f.name}' tiene {prof} niveles de anidamiento (máx. {cfg['max_anidamiento']}).",
                    "Usar retornos tempranos (guard clauses) o extraer funciones.")
        cc = _complejidad(f)
        if cc > cfg["max_complejidad"]:
            col.add("mala_practica", "media", f.lineno, "complejidad-alta",
                    f"Complejidad ciclomática de '{f.name}' = {cc} (máx. {cfg['max_complejidad']}).",
                    "Simplificar condicionales, usar diccionarios de despacho o polimorfismo.")
        # Retorno inconsistente
        nodos = list(_walk_sin_funciones(f))
        es_generador = any(isinstance(x, (ast.Yield, ast.YieldFrom)) for x in nodos)
        returns = [x for x in nodos if isinstance(x, ast.Return)]
        con_valor = [r for r in returns if r.value is not None and
                     not (isinstance(r.value, ast.Constant) and r.value.value is None)]
        if con_valor and not es_generador:
            vacios = [r for r in returns if r.value is None]
            if vacios:
                col.add("error", "media", vacios[0].lineno, "retorno-inconsistente",
                        f"'{f.name}' a veces retorna un valor y a veces 'return' vacío (None).",
                        "Retornar siempre un valor del mismo tipo o lanzar una excepción.")
            elif not _termina(f.body):
                col.add("error", "media", f.lineno, "retorno-implicito-none",
                        f"'{f.name}' retorna un valor en algunos caminos, pero en otros termina sin return "
                        "(retorna None implícitamente).",
                        "Asegurar un return en todos los caminos de ejecución.")
        # Variables locales no usadas
        globales = {nm for x in nodos if isinstance(x, (ast.Global, ast.Nonlocal)) for nm in x.names}
        asignadas = {}
        for x in nodos:
            if isinstance(x, ast.Assign):
                for t in x.targets:
                    if isinstance(t, ast.Name):
                        asignadas.setdefault(t.id, x.lineno)
        leidas = {x.id for x in ast.walk(f) if isinstance(x, ast.Name) and isinstance(x.ctx, ast.Load)}
        for nombre, ln in asignadas.items():
            if nombre not in leidas and not nombre.startswith("_") and nombre not in globales:
                col.add("mala_practica", "baja", ln, "variable-no-usada",
                        f"La variable '{nombre}' se asigna en '{f.name}' pero nunca se usa.",
                        "Eliminarla o usarla; puede indicar un error de lógica.")
        if not f.name.startswith("_") and not ast.get_docstring(f) and largo > 6:
            sin_doc.append((f.lineno, f.name))
    if sin_doc:
        nombres = ", ".join(n for _, n in sin_doc[:8]) + ("..." if len(sin_doc) > 8 else "")
        col.add("mala_practica", "baja", sin_doc[0][0], "sin-documentacion",
                f"{len(sin_doc)} función(es) pública(s) sin docstring: {nombres}.",
                "Documentar propósito, parámetros y retorno de las funciones públicas.")

    # Imports no usados
    if not tiene_all:
        for nombre, ln in importados.items():
            if nombre not in usados and nombre != "*":
                col.add("mala_practica", "baja", ln, "import-no-usado",
                        f"'{nombre}' se importa pero no se usa.", "Eliminar el import innecesario.")

    # Convenciones de nombres (PEP 8)
    reportados = set()
    for n in ast.walk(arbol):
        if isinstance(n, ast.ClassDef) and not re.match(r"^_?[A-Z][A-Za-z0-9]*$", n.name):
            col.add("mala_practica", "baja", n.lineno, "nombre-clase",
                    f"La clase '{n.name}' no usa PascalCase.", "Renombrar, p.ej. 'MiClase' (PEP 8).")
        elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and \
                not re.match(r"^_{0,2}[a-z][a-z0-9_]*_{0,2}$", n.name) and n.name not in reportados:
            reportados.add(n.name)
            col.add("mala_practica", "baja", n.lineno, "nombre-funcion",
                    f"La función '{n.name}' no usa snake_case.", "Renombrar en snake_case (PEP 8).")
    for s in ast.walk(arbol):
        if isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for x in _walk_sin_funciones(s):
                if isinstance(x, ast.Assign):
                    for t in x.targets:
                        if isinstance(t, ast.Name) and t.id not in reportados:
                            if not re.match(r"^_?[a-z][a-z0-9_]*$", t.id) and not t.id.isupper():
                                reportados.add(t.id)
                                col.add("mala_practica", "baja", x.lineno, "nombre-variable",
                                        f"La variable '{t.id}' no usa snake_case.", "Renombrar en snake_case (PEP 8).")
                            elif len(t.id) == 1 and t.id not in NOMBRES_CORTOS_OK:
                                reportados.add(t.id)
                                col.add("mala_practica", "baja", x.lineno, "nombre-poco-descriptivo",
                                        f"Nombre de variable de una letra: '{t.id}'.",
                                        "Usar nombres que expresen la intención.")
    for s in arbol.body:
        if isinstance(s, ast.Assign):
            for t in s.targets:
                if isinstance(t, ast.Name) and len(t.id) == 1 and t.id not in reportados \
                        and t.id not in NOMBRES_CORTOS_OK:
                    reportados.add(t.id)
                    col.add("mala_practica", "baja", s.lineno, "nombre-poco-descriptivo",
                            f"Nombre de variable de una letra: '{t.id}'.", "Usar nombres que expresen la intención.")

    # Números mágicos
    permitidos = set(cfg["numeros_permitidos"])
    constantes_ids = set()
    for s in ast.walk(arbol):
        if isinstance(s, (ast.Assign, ast.AnnAssign)):
            objetivos = s.targets if isinstance(s, ast.Assign) else [s.target]
            if any(isinstance(t, ast.Name) and t.id.isupper() for t in objetivos):
                constantes_ids.update(id(x) for x in ast.walk(s))
        if isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for d in list(s.args.defaults) + [d for d in s.args.kw_defaults if d is not None]:
                constantes_ids.update(id(x) for x in ast.walk(d))
        if isinstance(s, ast.Subscript):
            constantes_ids.update(id(x) for x in ast.walk(s.slice))
    for s in ast.walk(arbol):
        hijos = []
        if isinstance(s, ast.BinOp):
            hijos = [s.left, s.right]
        elif isinstance(s, ast.Compare):
            hijos = [s.left] + list(s.comparators)
        elif isinstance(s, ast.AugAssign):
            hijos = [s.value]
        for h in hijos:
            if _es_num(h) and h.value not in permitidos and id(h) not in constantes_ids:
                col.add("mala_practica", "baja", h.lineno, "numero-magico",
                        f"Número mágico {h.value!r} sin nombre que explique su significado.",
                        "Definir una constante con nombre (p.ej. NOTA_MINIMA = 11).")

    # ---------- Perfil adicional para detección de IA ----------
    funcs = [n for n in ast.walk(arbol) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    clases = [n for n in ast.walk(arbol) if isinstance(n, ast.ClassDef)]
    perfil["num_funciones"] = len(funcs) + len(clases)
    docs = [ast.get_docstring(n) for n in funcs + clases]
    perfil["funciones_documentadas"] = sum(1 for d in docs if d)
    perfil["doc_estructurada"] = sum(1 for d in docs if d and re.search(
        r"(?im)^\s*(Args|Arguments|Returns?|Raises|Parameters|Yields|Example|Parámetros|Parametros|"
        r"Argumentos|Retorna|Devuelve|Lanza|Excepciones)\s*:|:param|:return", d))
    total_ann, con_ann = 0, 0
    for f in funcs:
        args = [x for x in f.args.args + f.args.kwonlyargs if x.arg not in ("self", "cls")]
        total_ann += len(args) + 1
        con_ann += sum(1 for x in args if x.annotation is not None) + (1 if f.returns is not None else 0)
    perfil["ratio_tipos"] = (con_ann / total_ann) if total_ann else None
    ids = [f.name for f in funcs] + [x.arg for x in ast.walk(arbol) if isinstance(x, ast.arg)] + \
          [x.id for x in ast.walk(arbol) if isinstance(x, ast.Name) and isinstance(x.ctx, ast.Store)]
    perfil["identificadores"] = [i for i in ids if i not in ("self", "cls")]
    perfil["main_guard"] = bool(re.search(r"""if\s+__name__\s*==\s*['"]__main__['"]""", texto))
    return perfil


# --------------------------------------------------------------------------
# Análisis de lenguajes tipo C (Java, JS/TS, C/C++, C#, PHP, Go)
# --------------------------------------------------------------------------
KEYWORDS_NO_FUNC = {"if", "for", "while", "switch", "catch", "return", "new", "else", "do", "try",
                    "synchronized", "function", "using", "lock", "foreach", "elif", "sizeof", "typeof",
                    "fixed", "checked", "unchecked", "when", "defer", "go", "select", "with"}

RE_FUNC_GENERICA = re.compile(
    r"\b([A-Za-z_]\w*)\s*\(([^()]*(?:\([^()]*\)[^()]*)*)\)\s*(?:const\s*)?(?:throws\s+[\w.,\s]+)?"
    r"(?:->\s*[\w<>\[\]:]+\s*)?(?::\s*[\w<>\[\]|, ]+\s*)?\{")
RE_FUNC_FLECHA = re.compile(r"\b([A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?\(([^()]*)\)\s*(?::\s*[\w<>\[\]| ]+)?\s*=>\s*\{")
RE_FUNC_GO = re.compile(r"\bfunc\s*(?:\([^)]*\)\s*)?([A-Za-z_]\w*)\s*\(([^()]*)\)[^{\n]*\{")


def _buscar_cierre(codigo: str, pos_llave: int) -> int:
    prof = 0
    for k in range(pos_llave, len(codigo)):
        ch = codigo[k]
        if ch == "{":
            prof += 1
        elif ch == "}":
            prof -= 1
            if prof == 0:
                return k
    return len(codigo) - 1


def _parentesis_desde(codigo: str, pos_abre: int) -> int:
    prof = 0
    for k in range(pos_abre, len(codigo)):
        if codigo[k] == "(":
            prof += 1
        elif codigo[k] == ")":
            prof -= 1
            if prof == 0:
                return k
    return -1


def analizar_c_like(texto: str, lenguaje: str, cfg, col: Colector) -> dict:
    lineas = texto.splitlines()
    codigo, comentarios = escanear_c_like(texto, lenguaje)
    lineas_cod = codigo.splitlines()
    perfil = perfil_base(texto, codigo, comentarios, lenguaje)
    chequeos_comunes_texto(lineas, col, cfg, lenguaje)
    detectar_duplicados(lineas_cod, col, cfg)

    def num_linea(pos: int) -> int:
        return codigo.count("\n", 0, pos) + 1

    # ---------- ERRORES ----------
    # Balance de delimitadores
    pares = {")": "(", "]": "[", "}": "{"}
    pila: List[Tuple[str, int]] = []
    for k, ch in enumerate(codigo):
        if ch in "([{":
            pila.append((ch, k))
        elif ch in ")]}":
            if not pila or pila[-1][0] != pares[ch]:
                col.add("error", "alta", num_linea(k), "delimitador-desbalanceado",
                        f"'{ch}' de cierre sin su apertura correspondiente.",
                        "Revisar llaves/paréntesis/corchetes; el programa no compilará.")
                if pila and pila[-1][0] != pares[ch]:
                    pila.pop()
                continue
            pila.pop()
    for ch, k in pila[:3]:
        col.add("error", "alta", num_linea(k), "delimitador-desbalanceado",
                f"'{ch}' abierto y nunca cerrado.", "Revisar llaves/paréntesis/corchetes; el programa no compilará.")

    for m in re.finditer(r"\b(if|while|for)\s*\(", codigo):
        abre = m.end() - 1
        cierra = _parentesis_desde(codigo, abre)
        if cierra == -1:
            continue
        cond = codigo[abre + 1:cierra]
        ln = num_linea(m.start())
        kw = m.group(1)
        # Asignación dentro de la condición
        if kw in ("if", "while") and lenguaje != "go" and \
                re.search(r"(?<![=!<>+\-*/%&|^~?:])=(?![=>])", cond):
            col.add("error", "alta", ln, "asignacion-en-condicion",
                    f"Asignación '=' dentro de la condición del '{kw}' (¿quiso decir '=='?).",
                    "Usar '==' (o '===' en JS) para comparar.")
        # Punto y coma justo después de la condición
        resto = codigo[cierra + 1:cierra + 40]
        if re.match(r"\s*;", resto):
            previo = codigo[max(0, m.start() - 20):m.start()]
            es_do_while = kw == "while" and re.search(r"}\s*$", previo)
            if not es_do_while:
                col.add("error", "alta", ln, "punto-y-coma-tras-condicion",
                        f"';' inmediatamente después de '{kw}(...)': el bloque siguiente se ejecuta siempre/el bucle queda vacío.",
                        "Eliminar el ';' después de la condición.")

    # Comparación de strings con == (Java, C, C++)
    if lenguaje in ("java", "c", "cpp"):
        for i, l in enumerate(lineas_cod, 1):
            if re.search(r'([=!]=\s*")|("\s*[=!]=)', l) and not re.search(r"'.'", l):
                col.add("error", "alta", i, "comparacion-strings",
                        "Strings comparados con '=='/'!=': se comparan referencias/punteros, no el contenido.",
                        "Usar .equals() en Java o strcmp() en C/C++ (o std::string ==).")

    if lenguaje == "java":
        vars_string = set(re.findall(r"\bString\s+([A-Za-z_]\w*)", codigo))
        for i, l in enumerate(lineas_cod, 1):
            for m in re.finditer(r"([\w.]+(?:\([^()]*\))?)\s*([=!]=)\s*([\w.]+(?:\([^()]*\))?)", l):
                izq, der = m.group(1), m.group(3)
                if "null" in (izq, der):
                    continue
                if izq in vars_string or der in vars_string:
                    col.add("error", "alta", i, "comparacion-strings",
                            f"'{izq} {m.group(2)} {der}' compara referencias de String, no su contenido.",
                            "Usar a.equals(b) (o Objects.equals(a, b)).")

    # División entre cero literal
    for i, l in enumerate(lineas_cod, 1):
        if re.search(r"(?<![/*])/\s*0(?![\w.])", l) or re.search(r"%\s*0(?![\w.])", l):
            col.add("error", "alta", i, "division-por-cero",
                    "División/módulo entre la constante 0.", "Corregir el divisor o validarlo antes.")

    # Código inalcanzable
    def sig_no_vacia(idx):
        for k in range(idx + 1, len(lineas_cod)):
            if lineas_cod[k].strip():
                return k
        return None

    def prev_no_vacia(idx):
        for k in range(idx - 1, -1, -1):
            if lineas_cod[k].strip():
                return k
        return None

    for i, l in enumerate(lineas_cod):
        s = l.strip()
        if re.match(r"^(return\b.*|break|continue|throw\b.*|exit\s*\(.*\)|panic\(.*\));\s*$", s) or \
                (lenguaje == "go" and re.match(r"^(return\b.*|break|continue|panic\(.*\))$", s)):
            p = prev_no_vacia(i)
            if p is not None and re.match(r"^\s*(\}\s*)?(if|else|for|while)\b", lineas_cod[p]) \
                    and not lineas_cod[p].rstrip().endswith(("{", ";")):
                continue
            k = sig_no_vacia(i)
            if k is None:
                continue
            siguiente = lineas_cod[k].strip()
            if not re.match(r"^(\}|case\b|default\b|\w+\s*:(?!:)|#|else\b|break;?$)", siguiente):
                col.add("error", "media", k + 1, "codigo-inalcanzable",
                        f"Código inalcanzable después de '{s.split()[0].rstrip(';')}' (línea {i + 1}).",
                        "Eliminar el código muerto o revisar la lógica.")

    # Switch sin break (fall-through)
    if lenguaje != "go":
        for i, l in enumerate(lineas_cod):
            if re.match(r"^\s*(case\b[^:]*|default\s*):", l):
                p = prev_no_vacia(i)
                if p is None:
                    continue
                prev = lineas_cod[p].strip()
                orig_prev = lineas[p] if p < len(lineas) else ""
                if re.match(r"^(case\b|default\b)", prev) and prev.endswith(":"):
                    continue
                if re.search(r"(?i)fall", orig_prev) or re.search(r"(?i)fall", lineas[i - 1] if i else ""):
                    continue
                if prev.endswith("{") or prev.startswith("}") or prev == "}":
                    continue
                if re.search(r"\b(break|return|throw|continue|goto|exit|System\.exit)\b", prev):
                    continue
                if re.search(r"(case\b[^:]*|default\s*):", prev) and re.search(r"\b(break|return|throw)\b", prev):
                    continue
                col.add("error", "media", i + 1, "switch-sin-break",
                        "Posible 'case' sin break: la ejecución continúa en el siguiente caso (fall-through).",
                        "Agregar 'break' (o comentar explícitamente '// fall through' si es intencional).")

    # C / C++: funciones inseguras y memoria
    if lenguaje in ("c", "cpp"):
        for i, l in enumerate(lineas, 1):
            if re.search(r"\bgets\s*\(", l):
                col.add("error", "alta", i, "funcion-insegura",
                        "gets() no limita el tamaño: desbordamiento de búfer garantizado con entradas largas.",
                        "Usar fgets(buf, sizeof buf, stdin).")
            if re.search(r'scanf\s*\(\s*"[^"]*%s', l):
                col.add("mala_practica", "alta", i, "funcion-insegura",
                        "scanf(\"%s\") sin ancho máximo: riesgo de desbordamiento de búfer.",
                        "Indicar ancho, p.ej. scanf(\"%49s\", buf), o usar fgets().")
            if re.search(r"\b(strcpy|strcat|sprintf)\s*\(", l):
                col.add("mala_practica", "media", i, "funcion-insegura",
                        "Función sin control de límites (strcpy/strcat/sprintf).",
                        "Usar strncpy/strncat/snprintf o std::string.")
        n_alloc = len(re.findall(r"\b(malloc|calloc|realloc)\s*\(", codigo))
        n_free = len(re.findall(r"\bfree\s*\(", codigo))
        if n_alloc > n_free:
            col.add("error", "media", 1, "fuga-memoria",
                    f"{n_alloc} reserva(s) de memoria (malloc/calloc) y solo {n_free} free(): posible fuga de memoria.",
                    "Liberar toda la memoria reservada o usar RAII/smart pointers en C++.")
        if lenguaje == "cpp":
            n_new = len(re.findall(r"\bnew\s+\w", codigo))
            n_del = len(re.findall(r"\bdelete\b", codigo))
            if n_new > n_del:
                col.add("error", "media", 1, "fuga-memoria",
                        f"{n_new} 'new' y {n_del} 'delete': posible fuga de memoria.",
                        "Usar std::unique_ptr / std::make_unique.")

    # ---------- MALAS PRÁCTICAS ----------
    for m in re.finditer(r"\bcatch\s*(\([^)]*\))?\s*\{\s*\}", codigo):
        col.add("mala_practica", "alta", num_linea(m.start()), "excepcion-silenciada",
                "Bloque catch vacío: el error se ignora silenciosamente.",
                "Registrar el error (logger) o manejarlo; nunca dejarlo vacío.")
    if lenguaje in ("java", "csharp", "javascript", "typescript", "php"):
        for m in re.finditer(r"\bcatch\s*\(\s*(Exception|Throwable|\\?Exception|System\.Exception)\b", codigo):
            col.add("mala_practica", "baja", num_linea(m.start()), "except-generico",
                    f"Se captura '{m.group(1)}' de forma genérica.", "Capturar excepciones específicas.")
    if lenguaje in ("javascript", "typescript", "php"):
        for i, l in enumerate(lineas_cod, 1):
            if re.search(r"\beval\s*\(", l):
                col.add("mala_practica", "alta", i, "eval-exec", "Uso de eval(): ejecución de código arbitrario.",
                        "Evitar eval; usar JSON.parse o lógica explícita.")
    if lenguaje in ("javascript", "typescript", "php"):
        for i, l in enumerate(lineas_cod, 1):
            if lenguaje != "php" and re.search(r"^\s*var\s", l) or re.search(r"\(\s*var\s", l):
                col.add("mala_practica", "baja", i, "uso-var", "Uso de 'var' (ámbito de función, hoisting).",
                        "Usar 'const' por defecto o 'let' si la variable cambia.")
            if re.search(r"(?<![=!<>])[=!]=(?!=)", l):
                col.add("mala_practica", "baja", i, "igualdad-debil", "Comparación con '=='/'!=' (conversión implícita de tipos).",
                        "Usar '===' / '!=='.")
    if lenguaje in ("c", "cpp", "csharp", "go", "php"):
        for i, l in enumerate(lineas_cod, 1):
            if re.search(r"\bgoto\s+\w+", l):
                col.add("mala_practica", "media", i, "uso-goto", "Uso de 'goto': flujo de control difícil de seguir.",
                        "Reestructurar con bucles, funciones o retornos tempranos.")
    if lenguaje in ("java", "javascript", "typescript", "csharp", "php", "go"):
        patron_print = {"java": r"System\.(out|err)\.print", "javascript": r"console\.log\s*\(",
                        "typescript": r"console\.log\s*\(", "csharp": r"Console\.Write",
                        "php": r"\b(var_dump|print_r)\s*\(", "go": r"fmt\.Print"}[lenguaje]
        n_prints = len(re.findall(patron_print, codigo))
        tiene_main = bool(re.search(r"static\s+void\s+[Mm]ain|func\s+main\s*\(", codigo))
        if n_prints > 8 and not tiene_main:
            col.add("mala_practica", "baja", 1, "salida-por-consola",
                    f"{n_prints} impresiones por consola en código de librería/lógica.",
                    "Usar un logger y separar la lógica de la presentación.")

    # Funciones: tamaño, parámetros, anidamiento, complejidad
    funciones = []
    vistos_pos = set()
    for rx in (RE_FUNC_GENERICA, RE_FUNC_FLECHA, RE_FUNC_GO):
        if rx is RE_FUNC_GO and lenguaje != "go":
            continue
        for m in rx.finditer(codigo):
            nombre = m.group(1)
            if nombre in KEYWORDS_NO_FUNC:
                continue
            llave = codigo.find("{", m.end() - 1)
            if llave in vistos_pos:
                continue
            # Evitar llamadas tipo "new Foo(x) {" y estructuras de control
            antes = codigo[max(0, m.start() - 6):m.start()]
            if re.search(r"\bnew\s*$", antes):
                continue
            vistos_pos.add(llave)
            fin = _buscar_cierre(codigo, llave)
            funciones.append((nombre, m.group(2), num_linea(m.start()), num_linea(fin), llave, fin))
    nombres_funcs = []
    for nombre, params, ini, fin, p_ini, p_fin in funciones:
        nombres_funcs.append(nombre)
        largo = fin - ini + 1
        if largo > cfg["max_lineas_funcion"]:
            col.add("mala_practica", "media", ini, "funcion-larga",
                    f"'{nombre}' tiene {largo} líneas (máx. {cfg['max_lineas_funcion']}).",
                    "Dividir en funciones más pequeñas con una sola responsabilidad.")
        p = [x for x in params.split(",") if x.strip() and x.strip() != "void"]
        if len(p) > cfg["max_parametros"]:
            col.add("mala_practica", "media", ini, "demasiados-parametros",
                    f"'{nombre}' recibe {len(p)} parámetros (máx. {cfg['max_parametros']}).",
                    "Agrupar parámetros en un objeto.")
        cuerpo = codigo[p_ini:p_fin + 1]
        prof, maxp = 0, 0
        for ch in cuerpo:
            if ch == "{":
                prof += 1
                maxp = max(maxp, prof)
            elif ch == "}":
                prof -= 1
        if maxp - 1 > cfg["max_anidamiento"]:
            col.add("mala_practica", "media", ini, "anidamiento-profundo",
                    f"'{nombre}' tiene {maxp - 1} niveles de anidamiento (máx. {cfg['max_anidamiento']}).",
                    "Usar retornos tempranos o extraer funciones.")
        cc = 1 + len(re.findall(r"\b(if|for|while|case|catch)\b|&&|\|\||\?(?![?.:])", cuerpo))
        if cc > cfg["max_complejidad"]:
            col.add("mala_practica", "media", ini, "complejidad-alta",
                    f"Complejidad ciclomática aproximada de '{nombre}' = {cc} (máx. {cfg['max_complejidad']}).",
                    "Simplificar condicionales o dividir la función.")
        # Nombres de métodos (Java/JS: camelCase)
        if lenguaje in ("java", "javascript", "typescript") and re.match(r"^[A-Z]", nombre) \
                and not re.search(r"\bclass\s+" + re.escape(nombre) + r"\b", codigo):
            col.add("mala_practica", "baja", ini, "nombre-funcion",
                    f"El método '{nombre}' debería usar camelCase.", "Renombrar en camelCase.")
        if lenguaje in ("java", "javascript", "typescript", "csharp", "cpp", "c") and "_" in nombre \
                and lenguaje in ("java", "csharp") and not nombre.isupper():
            col.add("mala_practica", "baja", ini, "nombre-funcion",
                    f"El método '{nombre}' usa '_'; la convención es camelCase/PascalCase.", "Renombrar.")

    for m in re.finditer(r"\b(class|interface|struct|enum)\s+([a-z]\w*)", codigo):
        if lenguaje != "go":
            col.add("mala_practica", "baja", num_linea(m.start()), "nombre-clase",
                    f"El tipo '{m.group(2)}' debería usar PascalCase.", "Renombrar con mayúscula inicial.")

    # Variables de una letra fuera de bucles for
    re_decl = re.compile(r"\b(?:int|long|short|float|double|char|bool|boolean|String|string|var|let|const|auto|"
                         r"byte|val|unsigned)\s+([A-Za-z_]\w*)\s*(?=[=;,)])")
    identificadores = list(nombres_funcs)
    reportados = set()
    for i, l in enumerate(lineas_cod, 1):
        for m in re_decl.finditer(l):
            nombre = m.group(1)
            identificadores.append(nombre)
            if len(nombre) == 1 and nombre not in NOMBRES_CORTOS_OK and nombre not in reportados \
                    and not re.search(r"\bfor\s*\(", l):
                reportados.add(nombre)
                col.add("mala_practica", "baja", i, "nombre-poco-descriptivo",
                        f"Nombre de variable de una letra: '{nombre}'.", "Usar nombres que expresen la intención.")
    if lenguaje == "go":
        identificadores += re.findall(r"\b([A-Za-z_]\w*)\s*:=", codigo)

    # Números mágicos
    permitidos = {str(x) for x in cfg["numeros_permitidos"]}
    for i, l in enumerate(lineas_cod, 1):
        s = l.strip()
        if not s or re.match(r"^(#|import|package|using|@)", s) or \
                re.search(r"\b(final|const|static\s+readonly|constexpr|#define|enum)\b", l) or \
                re.match(r"^[A-Z][A-Z0-9_]*\s*=", s) or re.match(r"^case\b", s):
            continue
        for m in re.finditer(r"(?<![\w.\[])(\d+\.?\d*)(?![\w.\]])", l):
            val = m.group(1).rstrip(".")
            if val not in permitidos and val.rstrip("0").rstrip(".") not in permitidos and val != "0.0":
                col.add("mala_practica", "baja", i, "numero-magico",
                        f"Número mágico {val} sin nombre que explique su significado.",
                        "Definir una constante con nombre.")
                break

    # ---------- Perfil para IA ----------
    documentadas, estructuradas = 0, 0
    for nombre, _, ini, *_ in funciones:
        k = ini - 2
        while k >= 0 and re.match(r"^\s*@\w+", lineas[k]):
            k -= 1
        bloque = []
        while k >= 0 and re.match(r"^\s*(/\*\*?|\*|//|///|#)", lineas[k]):
            bloque.append(lineas[k])
            k -= 1
        if bloque:
            documentadas += 1
            if re.search(r"(@param|@returns?|@throws|<param|<returns>|Args:|Returns:|Parámetros|Retorna)",
                         "\n".join(bloque)):
                estructuradas += 1
    perfil["num_funciones"] = len(funciones)
    perfil["funciones_documentadas"] = documentadas
    perfil["doc_estructurada"] = estructuradas
    perfil["ratio_tipos"] = None
    perfil["identificadores"] = identificadores
    perfil["main_guard"] = bool(re.search(r"static\s+void\s+[Mm]ain\s*\(|\bint\s+main\s*\(|func\s+main\s*\(", codigo))
    return perfil


# --------------------------------------------------------------------------
# Detección de código generado por IA
# --------------------------------------------------------------------------
def perfil_base(texto: str, codigo_limpio: str, comentarios, lenguaje: str) -> dict:
    lineas = texto.splitlines()
    lineas_coment = set()
    for ini, fin, _ in comentarios:
        lineas_coment.update(range(ini, fin + 1))
    cod_lineas = codigo_limpio.splitlines()
    n_codigo = sum(1 for i, l in enumerate(cod_lineas, 1) if l.strip() and re.search(r"\S", l))
    return {
        "lenguaje": lenguaje,
        "texto": texto,
        "lineas": lineas,
        "codigo_limpio": codigo_limpio,
        "comentarios": comentarios,
        "comentarios_txt": lineas_de_comentario([c for c in comentarios
                                                  if not c[2].lstrip().startswith(("/**", "///"))]),
        "n_lineas_comentario": len(lineas_coment),
        "n_lineas_codigo": n_codigo,
    }


def evaluar_ia(perfil: dict, cfg) -> Tuple[float, str, str, List[Indicador]]:
    ind: List[Indicador] = []
    lenguaje = perfil["lenguaje"]
    lineas = perfil["lineas"]
    n_cod = max(1, perfil["n_lineas_codigo"])
    coms = perfil["comentarios_txt"]

    # 1. Densidad de comentarios
    ratio = perfil["n_lineas_comentario"] / n_cod
    ind.append(Indicador(
        "Densidad de comentarios", clamp((ratio - 0.05) / 0.25), 1.0,
        f"{ratio * 100:.0f} líneas de comentario por cada 100 de código "
        "(la IA suele comentar casi cada bloque; el código humano típico tiene 5-10%)."))

    # 2. Comentarios tipo tutorial
    tut = [c for c in coms if RE_COMENTARIO_TUTORIAL.match(c)]
    if coms:
        p = len(tut) / len(coms)
        v = clamp(p / 0.45) * clamp(len(tut) / 4)
    else:
        p, v = 0, 0
    ejemplos = "; ".join(f"“{c[:40]}”" for c in tut[:3])
    ind.append(Indicador(
        "Comentarios narrativos tipo tutorial", v, 1.5,
        f"{len(tut)} de {len(coms)} comentarios describen paso a paso lo que hace la línea siguiente"
        + (f" (ej.: {ejemplos})" if ejemplos else "") + "."))

    # 3. Documentación sistemática
    nf = perfil.get("num_funciones", 0)
    if nf:
        r_doc = perfil.get("funciones_documentadas", 0) / nf
        r_est = perfil.get("doc_estructurada", 0) / nf
        v = clamp(0.55 * r_doc + 0.45 * r_est)
        ev = (f"{perfil.get('funciones_documentadas', 0)}/{nf} funciones/clases documentadas; "
              f"{perfil.get('doc_estructurada', 0)} con formato estructurado (Args/Returns/@param).")
    else:
        v, ev = 0.3, "No hay funciones para evaluar."
    ind.append(Indicador("Documentación sistemática y estructurada", v, 1.3, ev))

    # 4. Anotaciones de tipo (solo Python)
    if perfil.get("ratio_tipos") is not None:
        rt = perfil["ratio_tipos"]
        ind.append(Indicador("Anotaciones de tipo completas", clamp((rt - 0.2) / 0.7), 0.8,
                             f"{rt * 100:.0f}% de parámetros/retornos con type hints "
                             "(poco habitual en código de estudiantes; casi siempre presente en código de IA)."))

    # 5. Uniformidad de formato
    sub = []
    cod = perfil["codigo_limpio"]
    con_esp = len(re.findall(r",[ \n]", cod))
    sin_esp = len(re.findall(r",[^\s]", cod))
    if con_esp + sin_esp >= 5:
        sub.append(clamp((max(con_esp, sin_esp) / (con_esp + sin_esp) - 0.6) / 0.4))
    if lenguaje != "python":
        a = len(re.findall(r"\b(if|for|while|switch|catch)\s\(", cod))
        b = len(re.findall(r"\b(if|for|while|switch|catch)\(", cod))
        if a + b >= 3:
            sub.append(clamp((max(a, b) / (a + b) - 0.6) / 0.4))
    op_a = len(re.findall(r"\w\s(==|!=|<=|>=|\+=|-=|&&|\|\|)\s\w", cod))
    op_b = len(re.findall(r"\w(==|!=|<=|>=|\+=|-=|&&|\|\|)\w", cod))
    if op_a + op_b >= 4:
        sub.append(clamp((max(op_a, op_b) / (op_a + op_b) - 0.6) / 0.4))
    trailing = sum(1 for l in lineas if l != l.rstrip() and l.strip())
    sub.append(1 - clamp(trailing / max(1, len(lineas)) * 8))
    indents = [len(l) - len(l.lstrip(" ")) for l in lineas if l.strip() and l.startswith(" ")]
    if indents:
        unidad = 4 if sum(1 for x in indents if x % 4 == 0) / len(indents) > 0.9 else 2
        sub.append(clamp((sum(1 for x in indents if x % unidad == 0) / len(indents) - 0.8) / 0.2))
    blancos_dobles = len(re.findall(r"\n[ \t]*\n[ \t]*\n[ \t]*\n", perfil["texto"]))
    sub.append(1 - clamp(blancos_dobles / 3))
    v = sum(sub) / len(sub) if sub else 0.5
    ind.append(Indicador("Formato perfectamente uniforme", v, 1.0,
                         f"Consistencia de espaciado/indentación = {v * 100:.0f}% "
                         f"({trailing} líneas con espacios sobrantes al final)."))

    # 6. Ausencia de rastros humanos
    todos = [c for _, _, c in perfil["comentarios"]]
    n_todo = sum(1 for c in todos if RE_TODO.search(c))
    n_comentado = sum(1 for c in todos if es_codigo_comentado(c, lenguaje))
    n_informal = sum(1 for c in todos if RE_MARCA_HUMANA.search(c))
    n_debug = sum(1 for l in lineas if RE_PRINT_DEBUG.search(l))
    ids = [i for i in perfil.get("identificadores", []) if len(i) > 1 and not i.isupper()]
    snake = sum(1 for i in ids if "_" in i.strip("_") and i.lower() == i)
    camel = sum(1 for i in ids if re.match(r"^[a-z]+[A-Z]", i))
    mezcla = 1 if (snake and camel and min(snake, camel) / (snake + camel) > 0.15) else 0
    marcas = n_todo + n_comentado + n_informal + n_debug + mezcla * 2
    detalle = []
    for etiqueta, cant in (("TODO/FIXME", n_todo), ("código comentado", n_comentado),
                           ("comentarios informales", n_informal), ("prints de depuración", n_debug),
                           ("mezcla camelCase/snake_case", mezcla)):
        if cant:
            detalle.append(f"{etiqueta}: {cant}")
    ind.append(Indicador("Ausencia de rastros humanos", clamp(1 - marcas / 4), 1.3,
                         ("Rastros humanos encontrados → " + ", ".join(detalle)) if detalle else
                         "No hay TODOs, código comentado, prints de depuración ni comentarios informales "
                         "(el código humano suele tenerlos)."))

    # 7. Artefactos de asistente/chat
    arte = [(i, l.strip()) for i, l in enumerate(lineas, 1) if RE_ARTEFACTO_CHAT.search(l)]
    if arte:
        ind.append(Indicador("Artefactos típicos de asistentes de IA", clamp(len(arte) / 2), 2.2,
                             f"{len(arte)} línea(s) con marcas de chat/plantilla (placeholders tipo 'your_api_key', "
                             f"'en un entorno real', emojis, ```...). Ej. línea {arte[0][0]}: “{arte[0][1][:60]}”.",
                             solo_si_presente=True))

    # 8. Validación/manejo de errores de plantilla
    n_val = len(RE_VALIDACION_PLANTILLA.findall(perfil["texto"]))
    v = clamp(n_val / max(2.0, nf * 0.6)) if nf else clamp(n_val / 3)
    ind.append(Indicador("Validaciones defensivas de plantilla", v, 0.9,
                         f"{n_val} validaciones/manejos de error estereotipados (raise ValueError, "
                         "throw new IllegalArgumentException, logger.error...)."))

    # 9. Bloque de demostración
    demo = RE_DEMO.search(perfil["texto"])
    if perfil.get("main_guard") or demo:
        v = 1.0 if (perfil.get("main_guard") and demo) else (0.7 if demo else 0.4)
        partes = []
        if perfil.get("main_guard"):
            partes.append("Incluye un punto de entrada (main / if __name__ == '__main__')")
        if demo:
            partes.append(f"contiene texto de ejemplo/demostración (“{demo.group(0)}”)")
        ind.append(Indicador("Bloque de demostración / ejemplo de uso", v, 0.8,
                             (lambda t: t[0].upper() + t[1:])(" y ".join(partes) + "."),
                             solo_si_presente=True))

    # 10. Nombres descriptivos
    ids_all = [i for i in perfil.get("identificadores", []) if i != "_"]
    if len(ids_all) >= 5:
        prom = sum(len(i) for i in ids_all) / len(ids_all)
        cortos = sum(1 for i in ids_all if len(i) <= 2 and i not in ("i", "j", "k")) / len(ids_all)
        v = clamp((prom - 3.5) / 6) * (1 - clamp(cortos * 3))
        ind.append(Indicador("Nombres largos y descriptivos", v, 1.0,
                             f"Longitud media de identificadores: {prom:.1f} caracteres; "
                             f"{cortos * 100:.0f}% de nombres muy cortos (a, x1, tmp...)."))

    usados = [i for i in ind if not (i.solo_si_presente and i.valor == 0)]
    total_peso = sum(i.peso for i in usados)
    puntaje = 100 * sum(i.valor * i.peso for i in usados) / total_peso if total_peso else 0

    if perfil["n_lineas_codigo"] < 20:
        confianza = "baja (archivo muy corto)"
    elif perfil["n_lineas_codigo"] < 80:
        confianza = "media"
    else:
        confianza = "alta"

    if perfil["n_lineas_codigo"] < 15:
        veredicto = "NO CONCLUYENTE (muy poco código para estimar)"
    elif puntaje >= cfg["umbral_ia_alto"]:
        veredicto = "PROBABLEMENTE GENERADO CON IA"
    elif puntaje >= cfg["umbral_ia_bajo"]:
        veredicto = "INDETERMINADO / POSIBLE ASISTENCIA DE IA"
    else:
        veredicto = "PROBABLEMENTE ESCRITO POR UNA PERSONA"
    return round(puntaje, 1), veredicto, confianza, ind


# --------------------------------------------------------------------------
# Orquestación
# --------------------------------------------------------------------------
def analizar_archivo(ruta: str, cfg) -> Optional[Resultado]:
    ext = os.path.splitext(ruta)[1].lower()
    lenguaje = EXTENSIONES.get(ext)
    if not lenguaje:
        return None
    texto = leer_archivo(ruta).replace("\r\n", "\n")
    col = Colector(cfg)
    if lenguaje == "python":
        perfil = analizar_python(texto, cfg, col)
    else:
        perfil = analizar_c_like(texto, lenguaje, cfg, col)
    res = Resultado(archivo=ruta, lenguaje=lenguaje, lineas_totales=len(texto.splitlines()),
                    lineas_codigo=perfil["n_lineas_codigo"])
    res.puntaje_ia, res.veredicto_ia, res.confianza_ia, res.indicadores = evaluar_ia(perfil, cfg)
    res.hallazgos = col.finalizar()
    return res


def recolectar_archivos(rutas: List[str]) -> List[str]:
    archivos = []
    for r in rutas:
        if os.path.isdir(r):
            for raiz, dirs, files in os.walk(r):
                dirs[:] = [d for d in dirs if not d.startswith(".") and d not in
                           ("node_modules", "venv", ".venv", "__pycache__", "build", "dist", "target")]
                for f in sorted(files):
                    if os.path.splitext(f)[1].lower() in EXTENSIONES:
                        archivos.append(os.path.join(raiz, f))
        elif os.path.isfile(r):
            archivos.append(r)
        else:
            print(f"[!] No existe: {r}", file=sys.stderr)
    return archivos


# --------------------------------------------------------------------------
# Reportes
# --------------------------------------------------------------------------
def reporte_consola(resultados: List[Resultado]):
    sep = "=" * 78
    for r in resultados:
        print(sep)
        print(f" ARCHIVO: {r.archivo}  [{r.lenguaje}]  {r.lineas_totales} líneas")
        print(sep)
        print(f"\n 1) ¿GENERADO CON IA?  → {r.veredicto_ia}")
        print(f"    Puntaje IA: {r.puntaje_ia}/100   Confianza: {r.confianza_ia}")
        for i in sorted(r.indicadores, key=lambda x: -x.valor * x.peso):
            barra = "█" * int(round(i.valor * 10)) + "░" * (10 - int(round(i.valor * 10)))
            print(f"    {barra} {i.nombre:<42} {i.valor * 100:5.0f}%")
            print(f"               {i.evidencia}")
        for titulo, lista in (("2) ERRORES", r.errores), ("3) MALAS PRÁCTICAS", r.malas_practicas)):
            print(f"\n {titulo}: {len(lista)}")
            for h in lista:
                ln = f"L{h.linea}" if h.linea else "--"
                print(f"    [{h.severidad.upper():5}] {ln:>5}  ({h.regla}) {h.mensaje}")
                if h.sugerencia:
                    print(f"                   ↳ {h.sugerencia}")
        print()
    if len(resultados) > 1:
        print(sep)
        print(" RESUMEN GENERAL")
        print(sep)
        for r in resultados:
            print(f"  {os.path.basename(r.archivo):<35} IA {r.puntaje_ia:5.1f}  "
                  f"errores {len(r.errores):3}  malas prácticas {len(r.malas_practicas):3}")


def reporte_json(resultados: List[Resultado], ruta: str):
    datos = {"herramienta": f"CodeLens-IA {VERSION}", "fecha": datetime.now().isoformat(timespec="seconds"),
             "resultados": []}
    for r in resultados:
        d = asdict(r)
        d["resumen"] = {"errores": len(r.errores), "malas_practicas": len(r.malas_practicas)}
        datos["resultados"].append(d)
    with open(ruta, "w", encoding="utf-8") as fh:
        json.dump(datos, fh, ensure_ascii=False, indent=2)


def _color_puntaje(p: float, cfg) -> str:
    if p >= cfg["umbral_ia_alto"]:
        return "#c0392b"
    if p >= cfg["umbral_ia_bajo"]:
        return "#d68910"
    return "#1e8449"


def reporte_html(resultados: List[Resultado], ruta: str, cfg):
    e = html.escape
    fecha = datetime.now().strftime("%d/%m/%Y %H:%M")
    tot_err = sum(len(r.errores) for r in resultados)
    tot_mp = sum(len(r.malas_practicas) for r in resultados)
    prom_ia = sum(r.puntaje_ia for r in resultados) / len(resultados) if resultados else 0

    secciones = []
    for idx, r in enumerate(resultados):
        col = _color_puntaje(r.puntaje_ia, cfg)
        filas_ind = "".join(
            f"<tr><td>{e(i.nombre)}</td><td class='bar'><div class='track'><div class='fill' "
            f"style='width:{i.valor * 100:.0f}%'></div></div><span>{i.valor * 100:.0f}%</span></td>"
            f"<td class='muted'>{e(i.evidencia)}</td></tr>"
            for i in sorted(r.indicadores, key=lambda x: -x.valor * x.peso))

        def tabla(lista):
            if not lista:
                return "<p class='ok'>✔ No se encontraron problemas en esta categoría.</p>"
            filas = "".join(
                f"<tr><td><span class='sev {h.severidad}'>{h.severidad}</span></td>"
                f"<td class='num'>{h.linea or '—'}</td><td><code>{e(h.regla)}</code></td>"
                f"<td>{e(h.mensaje)}<div class='sug'>↳ {e(h.sugerencia)}</div></td></tr>" for h in lista)
            return ("<table class='find'><thead><tr><th>Severidad</th><th>Línea</th><th>Regla</th>"
                    f"<th>Descripción y sugerencia</th></tr></thead><tbody>{filas}</tbody></table>")

        cnt = lambda lista, s: sum(1 for h in lista if h.severidad == s)
        codigo_html = "".join(
            f"<span class='ln'>{n}</span>{e(l)}\n" for n, l in enumerate(leer_archivo(r.archivo).splitlines(), 1))
        secciones.append(f"""
<section class="file" id="f{idx}">
  <h2>{e(os.path.basename(r.archivo))} <small>{e(r.lenguaje)} · {r.lineas_totales} líneas · {r.lineas_codigo} de código</small></h2>
  <div class="grid">
    <div class="card gauge-card">
      <h3>1 · ¿Generado con IA?</h3>
      <div class="gauge" style="--p:{r.puntaje_ia};--c:{col}"><div><b>{r.puntaje_ia:.0f}</b><span>/100</span></div></div>
      <p class="verdict" style="color:{col}">{e(r.veredicto_ia)}</p>
      <p class="muted">Confianza del análisis: {e(r.confianza_ia)}</p>
    </div>
    <div class="card"><h3>2 · Errores</h3><p class="big">{len(r.errores)}</p>
      <p class="muted">alta {cnt(r.errores, 'alta')} · media {cnt(r.errores, 'media')} · baja {cnt(r.errores, 'baja')}</p></div>
    <div class="card"><h3>3 · Malas prácticas</h3><p class="big">{len(r.malas_practicas)}</p>
      <p class="muted">alta {cnt(r.malas_practicas, 'alta')} · media {cnt(r.malas_practicas, 'media')} · baja {cnt(r.malas_practicas, 'baja')}</p></div>
  </div>
  <h3>Indicadores de autoría por IA</h3>
  <table class="ind"><thead><tr><th>Indicador</th><th>Señal</th><th>Evidencia</th></tr></thead><tbody>{filas_ind}</tbody></table>
  <h3>Errores detectados</h3>{tabla(r.errores)}
  <h3>Malas prácticas detectadas</h3>{tabla(r.malas_practicas)}
  <details><summary>Ver código fuente analizado</summary><pre class="src">{codigo_html}</pre></details>
</section>""")

    indice = "".join(
        f"<tr><td><a href='#f{i}'>{e(os.path.basename(r.archivo))}</a></td><td>{e(r.lenguaje)}</td>"
        f"<td style='color:{_color_puntaje(r.puntaje_ia, cfg)};font-weight:600'>{r.puntaje_ia:.0f}</td>"
        f"<td>{len(r.errores)}</td><td>{len(r.malas_practicas)}</td></tr>" for i, r in enumerate(resultados))

    doc = f"""<!DOCTYPE html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Reporte CodeLens-IA</title>
<style>
:root{{--bg:#f6f7f9;--card:#fff;--ink:#1d2330;--mut:#6b7280;--line:#e5e7eb;--acc:#3b5bdb}}
*{{box-sizing:border-box}}body{{margin:0;font:15px/1.5 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;background:var(--bg);color:var(--ink)}}
header{{background:#1d2330;color:#fff;padding:28px 32px}}header h1{{margin:0;font-size:24px}}header p{{margin:4px 0 0;color:#aab}}
main{{max-width:1100px;margin:0 auto;padding:24px 20px}}
.sum{{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:14px;margin-bottom:20px}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px}}
.card h3{{margin:0 0 6px;font-size:14px;color:var(--mut);font-weight:600;text-transform:uppercase;letter-spacing:.03em}}
.big{{font-size:36px;font-weight:700;margin:4px 0}}.muted{{color:var(--mut);font-size:13px}}
.file{{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:22px;margin:22px 0}}
.file h2{{margin:0 0 14px;font-size:20px}}.file h2 small{{color:var(--mut);font-weight:400;font-size:13px;margin-left:6px}}
.file>h3{{margin:22px 0 8px;font-size:16px}}
.grid{{display:grid;grid-template-columns:1.3fr 1fr 1fr;gap:14px}}@media(max-width:720px){{.grid{{grid-template-columns:1fr}}}}
.gauge-card{{text-align:center}}
.gauge{{width:130px;height:130px;border-radius:50%;margin:8px auto;background:conic-gradient(var(--c) calc(var(--p)*1%),#eceef2 0);display:grid;place-items:center}}
.gauge>div{{width:100px;height:100px;border-radius:50%;background:#fff;display:grid;place-content:center;text-align:center}}
.gauge b{{font-size:32px;line-height:1}}.gauge span{{color:var(--mut);font-size:12px}}
.verdict{{font-weight:700;margin:6px 0 2px}}
table{{width:100%;border-collapse:collapse;font-size:14px}}th,td{{text-align:left;padding:8px;border-bottom:1px solid var(--line);vertical-align:top}}
th{{font-size:12px;color:var(--mut);text-transform:uppercase}}
.bar{{white-space:nowrap;width:170px}}.track{{display:inline-block;width:110px;height:8px;background:#eceef2;border-radius:4px;vertical-align:middle;margin-right:6px}}
.fill{{height:100%;background:var(--acc);border-radius:4px}}
.sev{{display:inline-block;padding:2px 8px;border-radius:10px;font-size:12px;font-weight:600;text-transform:uppercase}}
.sev.alta{{background:#fde2e1;color:#b42318}}.sev.media{{background:#fef0c7;color:#93370d}}.sev.baja{{background:#e0eaff;color:#2d4fa3}}
.num{{font-variant-numeric:tabular-nums;color:var(--mut)}}.sug{{color:var(--mut);font-size:13px;margin-top:2px}}
code{{background:#f1f3f6;padding:1px 5px;border-radius:4px;font-size:12px}}.ok{{color:#1e8449}}
details{{margin-top:18px}}summary{{cursor:pointer;color:var(--acc)}}
pre.src{{background:#0f1420;color:#e6e6e6;padding:14px;border-radius:10px;overflow:auto;font-size:12.5px;line-height:1.45}}
.ln{{display:inline-block;width:3em;color:#6b7280;user-select:none}}
.note{{font-size:13px;color:var(--mut);border-left:3px solid var(--line);padding-left:12px}}
</style></head><body>
<header><h1>CodeLens-IA · Reporte de análisis de código</h1>
<p>Detección de IA · Errores · Malas prácticas — generado el {fecha} · v{VERSION}</p></header>
<main>
<div class="sum">
  <div class="card"><h3>Archivos</h3><p class="big">{len(resultados)}</p></div>
  <div class="card"><h3>Puntaje IA promedio</h3><p class="big" style="color:{_color_puntaje(prom_ia, cfg)}">{prom_ia:.0f}</p></div>
  <div class="card"><h3>Errores</h3><p class="big">{tot_err}</p></div>
  <div class="card"><h3>Malas prácticas</h3><p class="big">{tot_mp}</p></div>
</div>
<div class="card"><table><thead><tr><th>Archivo</th><th>Lenguaje</th><th>IA</th><th>Errores</th><th>Malas prácticas</th></tr></thead>
<tbody>{indice}</tbody></table></div>
{''.join(secciones)}
<p class="note">El puntaje de IA es una estimación heurística basada en rasgos estilísticos; no es una prueba
concluyente de autoría. Úselo como indicio y compleméntelo con revisión humana (p.ej. pedir al autor que explique
su código). Umbrales: ≥{cfg['umbral_ia_alto']} probable IA · {cfg['umbral_ia_bajo']}–{cfg['umbral_ia_alto'] - 1} indeterminado · &lt;{cfg['umbral_ia_bajo']} probable humano.</p>
</main></body></html>"""
    with open(ruta, "w", encoding="utf-8") as fh:
        fh.write(doc)


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------
def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass
    ap = argparse.ArgumentParser(
        prog="codelens",
        description="CodeLens-IA: detecta código generado por IA, errores y malas prácticas.")
    ap.add_argument("rutas", nargs="+", help="Archivos o carpetas a analizar")
    ap.add_argument("--html", help="Genera un reporte HTML en esta ruta")
    ap.add_argument("--json", help="Genera un reporte JSON en esta ruta")
    ap.add_argument("--config", help="Archivo JSON con umbrales personalizados")
    ap.add_argument("--quiet", action="store_true", help="No imprimir el reporte en consola")
    args = ap.parse_args(argv)

    cfg = dict(CONFIG_DEFECTO)
    if args.config:
        with open(args.config, encoding="utf-8") as fh:
            cfg.update(json.load(fh))

    archivos = recolectar_archivos(args.rutas)
    resultados = []
    for a in archivos:
        try:
            r = analizar_archivo(a, cfg)
            if r:
                resultados.append(r)
        except Exception as ex:  # el analizador nunca debe caerse por un archivo raro
            print(f"[!] No se pudo analizar {a}: {ex}", file=sys.stderr)
    if not resultados:
        print("No se encontraron archivos de código compatibles.", file=sys.stderr)
        return 2
    if not args.quiet:
        reporte_consola(resultados)
    if args.json:
        reporte_json(resultados, args.json)
        print(f"[✓] Reporte JSON: {args.json}")
    if args.html:
        reporte_html(resultados, args.html, cfg)
        print(f"[✓] Reporte HTML: {args.html}")
    return 1 if any(h.severidad == "alta" and h.tipo == "error" for r in resultados for h in r.hallazgos) else 0


if __name__ == "__main__":
    sys.exit(main())
