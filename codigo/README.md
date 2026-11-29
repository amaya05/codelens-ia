# CodeLens-IA
### Solución práctica para analizar código fuente: detección de IA · errores · malas prácticas

**Curso:** Diseño Adaptativo — Ingeniería de Software

CodeLens-IA es una solución que, dado el código fuente de un programa, hace tres cosas:

| # | Función | Cómo lo hace |
|---|---------|--------------|
| 1 | **Identifica si el código fue generado con IA** | Calcula un puntaje 0–100 a partir de 10 indicadores estilométricos y explica la evidencia de cada uno. |
| 2 | **Identifica errores** | Análisis estático: sintaxis, nombres no definidos, divisiones por cero, bucles infinitos, código inalcanzable, comparaciones incorrectas, argumentos incorrectos, fugas de memoria, etc. |
| 3 | **Identifica malas prácticas** | Code smells, seguridad (secretos, inyección SQL, eval), métricas (longitud, complejidad, anidamiento), convenciones de nombres, duplicación. |

---

## 1. Componentes de la entrega

```
codelens-ia/
├── scripts/codelens.py          ← Software: analizador (Python 3.8+, sin dependencias)
├── skill/revisor-codigo-ia/     ← Skill para Claude: herramienta + revisión del modelo
│   ├── SKILL.md
│   ├── scripts/codelens.py
│   └── references/criterios_ia.md
├── PROMPTS.md                   ← Prompts listos para ChatGPT / Claude / Gemini / Copilot
├── config.ejemplo.json          ← Umbrales adaptables sin modificar código
├── ejemplos/                    ← Programas de prueba (Python, Java, JavaScript)
└── reportes/                    ← Reportes generados (HTML y JSON)
```

La solución tiene **tres niveles**, que se pueden usar por separado o juntos:

1. **Software (`codelens.py`)**: rápido, repetible y objetivo; no necesita internet ni IA.
2. **Prompts (`PROMPTS.md`)**: para usar con cualquier asistente de IA; detectan errores de lógica que las reglas no ven.
3. **Skill (`skill/`)**: une ambos. Claude ejecuta la herramienta, valida sus hallazgos, agrega errores de lógica y entrega un informe con formato fijo.

---

## 2. Uso del software

```bash
# Un archivo
python scripts/codelens.py ejemplos/notas_estudiante.py

# Una carpeta completa + reporte HTML y JSON
python scripts/codelens.py ejemplos --html reportes/reporte.html --json reportes/reporte.json

# Con umbrales personalizados
python scripts/codelens.py proyecto/ --config config.ejemplo.json --html reporte.html
```

**Lenguajes:** Python (análisis profundo con AST), Java, JavaScript/TypeScript, C/C++, C#, PHP, Go.

**Código de salida:** `1` si hay errores de severidad alta (sirve para integración continua), `0` si no.

### Uso del skill (Claude)
Subir la carpeta `skill/revisor-codigo-ia` como skill y pedir: *"Revisa este código: ¿lo hizo una IA?, ¿qué errores y malas prácticas tiene?"*

### Uso de los prompts
Abrir `PROMPTS.md`, copiar el **Prompt maestro**, pegar el código y enviarlo a cualquier IA.

---

## 3. ¿Cómo funciona?

### 3.1 Detección de código generado por IA
Cada indicador produce una señal de 0 a 1 (1 = muy típico de IA) con un peso. El puntaje es el promedio ponderado × 100.

| Indicador | Peso | Lo que mide |
|---|---|---|
| Artefactos de asistentes de IA | 2.2 | `your_api_key_here`, "In a real application", "Replace with", emojis, bloques ``` |
| Comentarios narrativos tipo tutorial | 1.5 | `# Initialize...`, `// Check if...`, `# Paso 1` |
| Documentación sistemática | 1.3 | % de funciones con docstring/JSDoc y con formato Args/Returns/@param |
| Ausencia de rastros humanos | 1.3 | Falta de TODO, código comentado, prints de depuración, mezcla de estilos |
| Densidad de comentarios | 1.0 | Líneas de comentario por cada 100 de código |
| Formato perfectamente uniforme | 1.0 | Consistencia de espacios, indentación, operadores |
| Nombres largos y descriptivos | 1.0 | Longitud media de identificadores |
| Validaciones defensivas de plantilla | 0.9 | `raise ValueError(...)`, `throw new IllegalArgumentException` |
| Anotaciones de tipo (Python) | 0.8 | % de parámetros con type hints |
| Bloque de demostración | 0.8 | `# Example usage`, `main()` de ejemplo |

**Veredicto:** ≥ 60 *probablemente IA* · 40–59 *indeterminado* · < 40 *probablemente humano* · < 15 líneas *no concluyente*.

> **Validación:** con los ejemplos, el código estilo estudiante obtuvo 11 y 20 puntos, y el código estilo IA 90 y 91.
> Módulos de la biblioteca estándar de Python, escritos por personas antes de que existieran estos asistentes, obtuvieron entre 31 y 42 (es código profesional muy documentado).
> El puntaje es un **indicio, no una prueba**: se recomienda confirmar con una defensa oral del código.

### 3.2 Errores detectados (resumen)
| Python (AST) | Java / JS / C / C++ / C# / PHP / Go |
|---|---|
| Error de sintaxis o de indentación | Llaves/paréntesis desbalanceados |
| Nombre no definido (NameError) | `=` dentro de `if`/`while` |
| Llamada con número incorrecto de argumentos | `;` justo después de `if(...)`/`for(...)` |
| División por cero, bucle `while True` sin salida | Strings comparados con `==` (Java/C) |
| Código inalcanzable | Código inalcanzable tras `return`/`break` |
| `x = lista.sort()` (asigna None) | `case` sin `break` (fall-through) |
| Retorno inconsistente / None implícito | División por cero |
| `is` con literales, claves duplicadas en dict | `gets()`, fugas de memoria (malloc/free, new/delete) |
| Valor por defecto mutable, método sin `self`, función redefinida | |

### 3.3 Malas prácticas detectadas (resumen)
Secretos en el código · inyección SQL · `eval`/`exec` · excepciones silenciadas o genéricas · `except:` sin tipo ·
variables globales · `import *` · imports y variables sin uso · nombres de una letra · convenciones (PEP 8, camelCase, PascalCase) ·
ocultar funciones integradas (`max`, `list`) · funciones largas · demasiados parámetros · anidamiento profundo ·
complejidad ciclomática alta · código duplicado · números mágicos · líneas largas · `range(len())` · concatenación en bucle ·
archivos sin `with` · TODO pendientes · prints de depuración · `var` y `==` en JavaScript · `goto` · funciones inseguras de C.

---

## 4. Diseño adaptativo de la solución

- **Configurable sin tocar código:** todos los umbrales (líneas por función, complejidad, parámetros, umbrales de IA) se ajustan con un JSON. Así se puede usar una configuración tolerante para un curso inicial y otra estricta para un curso avanzado.
- **Multi-lenguaje por estrategia:** un analizador profundo (AST) para Python y uno basado en patrones para lenguajes con sintaxis tipo C. Para agregar un lenguaje basta con registrar su extensión y sus reglas.
- **Explicable:** cada hallazgo indica línea, regla, severidad y una sugerencia de corrección; cada indicador de IA muestra su evidencia.
- **Varias salidas:** consola (rápido), HTML (para presentar o entregar) y JSON (para integrarlo con otras herramientas o con una IA).
- **Combinable con IA:** el skill y los prompts complementan el análisis estático con razonamiento sobre la lógica del programa.

## 5. Limitaciones
- La detección de IA es probabilística: el código humano muy profesional puede salir *indeterminado*, y el código de IA editado a mano puede salir *humano*.
- En lenguajes distintos de Python el análisis se basa en patrones y no reemplaza a un compilador.
- Los errores de lógica que dependen de la intención del programa se cubren con los prompts o el skill.
