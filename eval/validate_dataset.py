"""Valida eval/dataset/casos.json y muestra cuántos casos hay por categoría y por libro.

Uso, desde la raíz del proyecto:  python -m eval.validate_dataset

Comprueba:
- que cada caso cumple el modelo Caso (eval/schema.py);
- que los ids no se repiten;
- que los libros existen en books.json y las tools en READORA_TOOLS;
- que las grabaciones sintéticas (overlays) existen en eval/recordings/synthetic/;
- que en cada turno todas las claves aparecen en la respuesta ideal y nada de lo prohibido aparece en ella.
Muestra también los casos que aún no ha revisado una persona.
"""

import sys
from collections import Counter

from eval.recorder import SYNTHETIC_DIR
from eval.schema import TARGET_PER_CATEGORY, TOOL_NAMES, find_patterns, load_books, load_cases


def main() -> int:
    from app.tools.book_tools import READORA_TOOLS

    errors: list[str] = []
    real_tools = {tool.name for tool in READORA_TOOLS}
    if real_tools != TOOL_NAMES:
        errors.append(f"TOOL_NAMES de eval/schema.py no coincide con READORA_TOOLS: {sorted(real_tools)}")

    try:
        cases = load_cases()
    except ValueError as exc:
        print(f"Dataset no válido.\n{exc}")
        return 1
    books = load_books()

    ids = Counter(case.id for case in cases)
    errors += [f"id repetido: {case_id}" for case_id, n in ids.items() if n > 1]
    for case in cases:
        errors += [f"{case.id}: libro desconocido '{key}'" for key in case.libros if key not in books]
        errors += [f"{case.id}: no existe el overlay '{name}'" for name in case.overlays
                   if not (SYNTHETIC_DIR / name).is_dir()]
        # Las comprobaciones por código tienen que cuadrar con la respuesta ideal de cada turno.
        for number, (ideal, keys, banned) in enumerate(zip(case.respuesta_ideal, case.claves, case.prohibido), start=1):
            missing = [key for key in keys if key not in find_patterns(keys, ideal)]
            errors += [f"{case.id} turno {number}: la clave '{key}' no aparece en la respuesta ideal" for key in missing]
            errors += [f"{case.id} turno {number}: lo prohibido '{p}' aparece en la respuesta ideal"
                       for p in find_patterns(banned, ideal)]

    groups = Counter(case.grupo_consistencia for case in cases if case.grupo_consistencia)
    errors += [f"el grupo de consistencia '{group}' solo tiene un caso" for group, n in groups.items() if n < 2]

    print(f"{len(cases)} casos\n")
    print("Por categoría (actual / objetivo):")
    by_category = Counter(case.categoria for case in cases)
    for category, target in TARGET_PER_CATEGORY.items():
        mark = "" if by_category[category] == target else "  <- distinto del objetivo"
        print(f"  {category.value:<22} {by_category[category]:>3} / {target}{mark}")

    print("\nPor dificultad:")
    for difficulty, n in sorted(Counter(case.dificultad.value for case in cases).items()):
        print(f"  {difficulty:<22} {n:>3}")

    print("\nPor libro (un caso puede usar varios):")
    by_book = Counter(key for case in cases for key in case.libros)
    for key in books:
        print(f"  {key:<22} {by_book[key]:>3}  {books[key]['titulo']}")
    no_book = sum(1 for case in cases if not case.libros)
    print(f"  {'(sin libro)':<22} {no_book:>3}")

    if groups:
        print("\nGrupos de consistencia (misma pregunta con distintas palabras):")
        for group, n in groups.items():
            print(f"  {group:<22} {n:>3} formulaciones")

    pending = [case.id for case in cases if not case.revisado]
    print(f"\nPendientes de revisión humana: {len(pending)} de {len(cases)}")

    if errors:
        print("\nErrores:")
        for error in errors:
            print(f"  - {error}")
        return 1
    print("\nDataset válido.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
