---
name: revisor-codigo-ia
description: Audita código fuente para (1) estimar si fue generado con IA, (2) encontrar errores y (3) detectar malas prácticas. Úsalo cuando el usuario suba o pegue código y pida revisarlo, auditarlo, calificarlo o saber si lo hizo una IA.
---

# Revisor de código: IA · Errores · Malas prácticas

Este skill combina un **analizador estático** (`scripts/codelens.py`, reglas deterministas)
con el **razonamiento del modelo** (errores de lógica y contexto que las reglas no ven).
El resultado siempre tiene tres secciones fijas.

## Paso 1 — Ejecutar el analizador

```bash
python scripts/codelens.py <archivo_o_carpeta> --json /tmp/codelens.json --html reporte_codelens.html
```

- Soporta Python (AST), Java, JavaScript/TypeScript, C/C++, C#, PHP y Go.
- Si el código vino pegado en el chat, guárdalo primero en un archivo con la extensión correcta.
- Lee `/tmp/codelens.json`: contiene `puntaje_ia`, `veredicto_ia`, `indicadores` y `hallazgos`.
- Umbrales ajustables con `--config config.json` (ver `config.ejemplo.json`).

## Paso 2 — Revisar el código tú mismo (no te limites a copiar la salida)

1. **Valida cada hallazgo** de la herramienta: descarta falsos positivos y explica por qué.
2. **Busca lo que la herramienta no puede ver**:
   - Errores de lógica respecto a la intención del programa (fórmulas mal, condiciones invertidas,
     off-by-one, casos borde: lista vacía, división por cero en datos, índices -1, `null`).
   - Flujo de datos: variables usadas antes de asignarse en algunos caminos, tipos incompatibles,
     excepciones no controladas en entradas del usuario.
   - Diseño: responsabilidades mezcladas (UI + lógica + datos), acoplamiento, violaciones SOLID/DRY/KISS.
3. **Autoría IA**: combina el puntaje con criterios cualitativos de `references/criterios_ia.md`.
   Nunca afirmes con certeza que fue IA: es una estimación con evidencias.

## Paso 3 — Entregar el informe con este formato exacto

```
## 1. ¿Generado con IA?
Veredicto: <PROBABLE IA | INDETERMINADO | PROBABLE HUMANO>  — Puntaje: NN/100 — Confianza: <baja|media|alta>
Evidencias a favor de IA: (viñetas, citando líneas)
Evidencias a favor de autoría humana: (viñetas, citando líneas)
Recomendación: (p.ej. pedir al autor que explique las funciones X e Y)

## 2. Errores
| # | Línea | Severidad | Error | Por qué falla | Corrección |

## 3. Malas prácticas
| # | Línea | Severidad | Práctica | Impacto | Recomendación |

## Resumen
3-4 líneas: estado general y las 3 correcciones más importantes.
```

- Severidad: **alta** (rompe el programa o es un riesgo de seguridad), **media** (bug latente
  o mantenibilidad seria), **baja** (estilo/legibilidad).
- Marca con "(IA)" los hallazgos que agregaste tú y con "(herramienta)" los de codelens.
- Si el usuario lo pide, entrega también `reporte_codelens.html`.
