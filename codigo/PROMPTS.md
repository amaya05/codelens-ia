# Prompts para revisar código con cualquier IA (ChatGPT, Claude, Gemini, Copilot)

Copiar el prompt, reemplazar `<<CÓDIGO>>` por el código fuente y `<<LENGUAJE>>` / `<<CONTEXTO>>`
si se conocen. Funcionan solos o como complemento del reporte de `codelens.py`
(en ese caso, pegar también el JSON del reporte donde se indica).

---

## Prompt maestro (las 3 tareas en una sola consulta)

```
Actúa como auditor senior de calidad de software y docente universitario de programación.
Analiza el siguiente programa en <<LENGUAJE>>. Contexto del ejercicio: <<CONTEXTO o "no disponible">>.

Realiza TRES análisis independientes y responde EXACTAMENTE con este formato:

## 1. ¿Generado con IA?
- Veredicto: PROBABLE IA / INDETERMINADO / PROBABLE HUMANO
- Puntaje estimado (0-100) y nivel de confianza (baja/media/alta).
- Evidencias a favor de IA y evidencias a favor de autoría humana, citando números de línea.
  Considera: comentarios narrativos en cada línea, docstrings/JSDoc sistemáticos, type hints completos,
  formato perfectamente uniforme, validaciones defensivas de plantilla, bloques "Example usage",
  placeholders ("your_api_key_here", "In a real application"), emojis en prints, nombres largos y
  genéricos; frente a TODOs, código comentado, prints de depuración, typos, nombres inconsistentes.
- No afirmes certeza: es una estimación. Sugiere cómo verificarlo (p.ej. defensa oral).

## 2. Errores
Tabla: | # | Línea | Severidad (alta/media/baja) | Error | Por qué falla | Corrección (código) |
Incluye: errores de sintaxis/compilación, variables no definidas, tipos incompatibles,
división por cero, índices fuera de rango, bucles infinitos, código inalcanzable, retornos
faltantes, comparaciones incorrectas (== en strings Java, "is" con literales en Python,
= en lugar de ==), switch sin break, recursos o memoria no liberados, y ERRORES DE LÓGICA
respecto a lo que el programa intenta hacer (casos borde, off-by-one, fórmulas).

## 3. Malas prácticas
Tabla: | # | Línea | Severidad | Práctica | Impacto | Recomendación |
Incluye: números mágicos, nombres poco descriptivos, funciones largas o con muchos parámetros,
anidamiento profundo, código duplicado (DRY), variables globales, excepciones silenciadas o
genéricas, secretos en el código, inyección SQL, eval, imports/variables sin uso, falta de
documentación, violaciones de convenciones del lenguaje (PEP 8, camelCase), mezcla de
responsabilidades (SOLID), salida por consola en lógica de negocio.

## Resumen
Máximo 4 líneas con el estado general y las 3 correcciones prioritarias.

Reglas: no inventes líneas que no existen; si algo es dudoso, márcalo como "posible".
Código:
<<CÓDIGO>>
```

---

## Prompt 1 — Solo detección de IA

```
Eres un perito en autoría de código. Estima si el siguiente código fue generado por una IA.
Evalúa cada criterio con una puntuación 0-10 y una cita de línea como evidencia:
1) comentarios narrativos tipo tutorial, 2) documentación sistemática (docstrings/JSDoc con Args/Returns),
3) type hints / tipado exhaustivo, 4) uniformidad perfecta de formato, 5) validaciones defensivas
estereotipadas, 6) bloques de demostración ("Example usage", main de ejemplo), 7) artefactos de chat
(placeholders, "in a real application", emojis), 8) nombres largos genéricos, 9) ausencia de rastros
humanos (TODO, código comentado, prints de depuración, typos), 10) sofisticación desproporcionada
para el nivel del ejercicio.
Devuelve: tabla de criterios, puntaje final 0-100 (promedio ponderado), veredicto
(PROBABLE IA / INDETERMINADO / PROBABLE HUMANO), confianza, y 2 preguntas que el docente
puede hacer al autor para confirmar la autoría.
Código:
<<CÓDIGO>>
```

## Prompt 2 — Solo errores

```
Actúa como compilador/intérprete de <<LENGUAJE>> y como tester experto.
1) Lista los errores que impedirían compilar o ejecutar el programa.
2) Lista los errores en tiempo de ejecución (excepciones) indicando la entrada que los provoca.
3) Lista los errores de lógica: resultados incorrectos aunque el programa no falle.
Para cada uno: línea, severidad, explicación breve, caso de prueba que lo demuestra y código corregido.
Finalmente entrega el programa completo corregido.
Código:
<<CÓDIGO>>
```

## Prompt 3 — Solo malas prácticas

```
Actúa como revisor de código (code review) aplicando Clean Code, SOLID, DRY, KISS, OWASP
y la guía de estilo oficial de <<LENGUAJE>>.
Identifica las malas prácticas agrupadas en: Legibilidad · Diseño/Arquitectura · Robustez ·
Seguridad · Rendimiento · Estilo/Convenciones.
Para cada una: línea, severidad (alta/media/baja), principio violado, impacto y un ejemplo
"antes → después". Termina con una nota de calidad del 0 al 20 justificada.
Código:
<<CÓDIGO>>
```

---

## Prompt para combinar con la herramienta CodeLens-IA

```
Te adjunto (1) un código fuente y (2) el reporte JSON de un analizador estático (CodeLens-IA).
Valida cada hallazgo del reporte (confirma o descarta falsos positivos explicando por qué),
agrega los errores y malas prácticas que el analizador no detectó (sobre todo de lógica y diseño)
y emite tu propio veredicto de autoría IA contrastándolo con el puntaje del reporte.
Usa el formato de 3 secciones: 1. ¿Generado con IA?  2. Errores  3. Malas prácticas.
Código:
<<CÓDIGO>>
Reporte JSON:
<<JSON>>
```
