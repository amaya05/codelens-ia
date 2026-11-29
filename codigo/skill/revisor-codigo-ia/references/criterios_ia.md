# Criterios para estimar si un código fue generado con IA

Ningún indicador por sí solo prueba la autoría. Se evalúa la **combinación** de señales.

## Señales típicas de código generado por IA
| Señal | Ejemplo |
|---|---|
| Comentarios narrativos sobre cada línea | `# Initialize the list`, `// Check if the item exists` |
| Docstrings/JSDoc en todas las funciones, con formato Args/Returns/@param | incluso en funciones triviales |
| Type hints completos (Python) | `def f(x: int) -> List[str]:` en código de nivel inicial |
| Formato perfecto y uniforme | sin espacios sobrantes, espaciado idéntico en todo el archivo |
| Validaciones defensivas de plantilla | `raise ValueError("... cannot be negative")` en cada método |
| Bloque de demostración | `# Example usage`, `if __name__ == "__main__": main()` |
| Placeholders y frases de chat | `your_api_key_here`, `In a real application...`, `Replace with...` |
| Emojis en mensajes de consola | `print("✅ Done")`, `🚀`, `📊` |
| Nombres largos y genéricos | `calculate_total_value`, `process_data`, `result` |
| Inglés impecable en un curso en español | o mezcla: comentarios en inglés, enunciado en español |
| Sofisticación desproporcionada | dataclasses, logging, typing en un ejercicio introductorio |

## Señales típicas de autoría humana (estudiante)
- `TODO`, `FIXME`, código comentado, `print("aqui")` de depuración.
- Comentarios informales, faltas ortográficas, mezcla de idiomas espontánea.
- Nombres cortos o inconsistentes (`camelCase` y `snake_case` mezclados), `x1`, `aux`, `temp`.
- Formato irregular, líneas en blanco variables, indentación mixta.
- Errores "humanos": typos en nombres de variables, lógica a medio terminar.

## Recomendaciones para el docente
- Si el puntaje es alto, pide al autor que **explique oralmente** dos funciones y que haga un cambio en vivo.
- Compara con entregas anteriores del mismo estudiante (estilo habitual).
- Los detectores pueden fallar en ambos sentidos: código humano muy pulcro (profesional) puntúa medio-alto,
  y código de IA editado a mano puntúa bajo.
