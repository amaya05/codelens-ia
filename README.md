# CodeLens-IA

**¿Lo escribió una persona o una IA?** Esta herramienta analiza código fuente y responde tres preguntas:

1. ¿El código fue generado con IA? Da un puntaje de 0 a 100 con evidencias.
2. ¿Qué errores tiene?
3. ¿Qué malas prácticas de programación presenta?

- **Artículo:** abre `index.html` o la página de GitHub Pages de este repositorio.
- **Código fuente:** `codigo/scripts/codelens.py` (Python 3.8+, sin dependencias).
- **Prompts:** `codigo/PROMPTS.md`.
- **Skill para Claude:** `codigo/skill/revisor-codigo-ia/`.
- **Descarga completa:** `descargas/CodeLens-IA.zip`.

```bash
python codigo/scripts/codelens.py codigo/ejemplos --html reporte.html
```

---
Diego Antonio Amaya Abanto · SI806U Desarrollo Adaptativo e Integración de Software · UNI · 2026-II
