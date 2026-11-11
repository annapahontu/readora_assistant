# Tools del agente

Las tools son las funciones que el agente de Readora puede llamar para obtener datos de libros. Están en `app/tools/book_tools.py` y la lista `READORA_TOOLS` es la que recibe el agente.

Cada tool es una función de Python decorada para Microsoft Agent Framework. El framework genera el esquema que recibe el modelo a partir de:

- el **nombre** de la función;
- su **docstring**, que es la descripción de la tool;
- `Annotated[tipo, Field(description=...)]` en cada parámetro.

**El docstring y las descripciones de los parámetros son lo que lee el modelo para decidir qué tool usar.** Deben decir qué hace la tool, cuándo usarla, cuándo no y dar ejemplos.

## search_books

- **Qué hace:** busca libros por título y, opcionalmente, autor en Google Books. Devuelve hasta 5 candidatos ordenados de mayor a menor coincidencia con lo pedido. Primero hace una búsqueda estricta (`intitle:` / `inauthor:`) y, si no encuentra nada, una de texto libre.
- **Cuándo la usa:** siempre como primer paso cuando el usuario menciona un libro y todavía no hay `book_id` en la conversación. Si los candidatos son ediciones del mismo libro, usa el primero; si son libros realmente distintos, pregunta al usuario.
- **Cuándo no:** para listar los libros de un autor (para eso está `get_books_by_author`).
- **Parámetros:**
  - `title` (obligatorio): título del libro, sin el nombre de la saga.
  - `author` (opcional): autor, si el usuario lo menciona.
- **Pregunta de ejemplo:** "¿Qué tal está Anathema de Keri Lake?" → `search_books(title="Anathema", author="Keri Lake")`
- **Resultado (abreviado):**

```json
{"results":[{"book_id":"YuHh0QEACAAJ","title":"Anathema","authors":["Keri Lake"],"year":"2026"},
            {"book_id":"p_R10QEACAAJ","title":"Anathema (Standard Edition)","authors":["Keri Lake"],"year":"2025"}]}
```

## get_book_details

- **Qué hace:** devuelve la ficha de un libro: título, autores, editorial, fecha, idioma, ISBN, páginas, géneros y sinopsis de Google Books, más un bloque de Hardcover con nota, lectores, géneros, moods, tags y saga.
  - Si Google Books no tiene autor, páginas o sinopsis, se usan los de Hardcover. La sinopsis de Hardcover se marca con `description_source`.
  - Si las páginas de las dos fuentes difieren, se dan las dos cifras.
  - Los avisos de contenido solo se incluyen si se piden.
- **Cuándo la usa:** preguntas sobre de qué va un libro, si es largo, su género, su ambiente, sus tropes, si tiene avisos de contenido o si encaja con los gustos del usuario.
- **Cuándo no:** para opiniones de lectores (usa `get_reviews`). Tampoco si no tiene el `book_id`: entonces llama antes a `search_books`.
- **Parámetros:**
  - `book_id` (obligatorio): copiado tal cual de un resultado de `search_books` de la conversación. Nunca se inventa ni se reutiliza el de otro libro.
  - `include_content_warnings` (opcional, `false` por defecto): solo `true` si el usuario pregunta por avisos de contenido, temas sensibles o la edad adecuada.
- **Pregunta de ejemplo:** "¿Anathema es muy largo?" → `get_book_details(book_id=<book_id de search_books>)`
- **Resultado (abreviado):**

```json
{"book_id":"uY3l0AEACAAJ","title":"Anathema (The Eating Woods, #1)","authors":["Keri Lake"],
 "publisher":"Keri Lake Author","published_date":"2024-09-13","language":"en",
 "pages":{"google_books":696,"hardcover":599},"genres":["Fiction / Fantasy / Dark Fantasy"],
 "description":"From the author of Nocticadia comes a spellbinding gothic dark fantasy...",
 "hardcover":{"source":"Hardcover","rating":4.01,"ratings_count":127,"users_count":607,
              "moods":["dark","mysterious"],"tags":["Plot driven"],"series":"The Eating Woods","series_position":1.0}}
```

## get_reviews

- **Qué hace:** devuelve reviews reales de lectores de Hardcover, separadas en positivas (nota 4 o más) y críticas (nota 3 o menos o sin nota), cada una con su nota. Son hasta 5 positivas y 3 críticas, públicas, sin spoilers, de al menos 80 caracteres, sin duplicados y recortadas a 600 caracteres.
- **Cuándo la usa:** cuando el usuario pregunta qué opina la gente, qué critican o algo que solo saben los lectores: si engancha, si se lee rápido, si el ritmo es lento, si el romance funciona.
- **Cuándo no:** para preguntas que se responden con la ficha, como las páginas o el género.
- **Parámetros:**
  - `book_id` (obligatorio): igual que en `get_book_details`.
- **Pregunta de ejemplo:** "¿Qué dicen los lectores de Anathema?" → `get_reviews(book_id=<book_id de search_books>)`
- **Resultado (abreviado):**

```json
{"source":"Hardcover","total_reviews":27,
 "positive":[{"rating":4.0,"text":"Anathema is a richly atmospheric gothic fantasy that skillfully blends..."}],
 "critical":[{"rating":3.0,"text":"..."}]}
```

## get_books_by_author

- **Qué hace:** devuelve hasta 10 libros de un autor en Hardcover, ordenados por número de lectores, con título, año, saga y posición, nota y lectores. Quita los duplicados, las fichas sin lectores y los libros de otros autores. No devuelve `book_id`.
- **Cuándo la usa:** cuando el usuario pregunta qué más ha escrito un autor, por otros libros de la misma saga o qué leer después de un libro que le ha gustado del mismo autor.
- **Cuándo no:** para buscar un libro concreto. Si después el usuario pregunta por uno de esos libros, el agente lo busca con `search_books` para obtener su `book_id`.
- **Parámetros:**
  - `author` (obligatorio): nombre completo del autor. Debe ser una persona, nunca una editorial.
- **Pregunta de ejemplo:** "¿Qué más ha escrito Keri Lake?" → `get_books_by_author(author="Keri Lake")`
- **Resultado (abreviado):**

```json
{"source":"Hardcover","author":"Keri Lake",
 "books":[{"title":"Anathema","year":2024,"series":"The Eating Woods","series_position":1.0,"rating":4.01,"users_count":607},
          {"title":"Nocticadia","year":2023,"series":"Nocticadia","series_position":1.0,"rating":4.09,"users_count":579}]}
```

## Normas comunes

- **Solo llaman a services**, nunca a repositories ni a APIs. Así reutilizan la caché, la limpieza de datos y la combinación de fuentes de los endpoints REST.
- **Devuelven un JSON compacto en texto**, solo con los campos útiles para el modelo: sin campos vacíos, URLs, precios ni enlaces de compra.
- **Nunca lanzan excepciones.** Si algo falla o no hay resultados, devuelven `{"error": "mensaje claro"}` para que el modelo se lo explique al usuario. Los mensajes son los mismos que los de los endpoints (libro no encontrado, límite de peticiones, servicio no disponible) y nunca incluyen claves ni URLs.
- **Los ejemplos de los docstrings no llevan un `book_id` real.** Se escribe `<book_id de search_books>`, porque el modelo llegó a copiar el id de ejemplo y consultar el libro equivocado.

## Cómo añadir una tool nueva

El catálogo de tools se ampliará durante el proyecto. Para añadir una:

1. **Lógica en un service.** Si necesita datos nuevos, añade primero la función al repository que corresponda y después al service. La tool no debe contener lógica de negocio.
2. **Define la función** en `app/tools/book_tools.py` (o en un archivo nuevo de `app/tools/` si es de otro tema) con el decorador `@_readora_tool`.
3. **Escribe el docstring** con qué hace, cuándo usarla, cuándo no y al menos un ejemplo de llamada, sin ids reales.
4. **Describe cada parámetro** con `Annotated[tipo, Field(description=...)]`. Los opcionales llevan valor por defecto.
5. **Devuelve JSON compacto** con `_to_json` y `_compact`, y envuelve la llamada al service en `try/except` devolviendo `_error_from_exception(exc)`. Si no hay resultados, devuelve `_error("...")`.
6. **Añádela a `READORA_TOOLS`.**
7. **Si cambia cuándo debe usarse**, revisa las instrucciones de `app/prompts/readora_system.md` para que no contradigan el docstring.
8. **Pruebas** en `tests/tools/test_book_tools.py`: añade la tool a `EXPECTED_PARAMS` y a `TOOL_CALLS` (para comprobar que nunca lanza excepciones), y prueba su resultado normal, sin resultados y con fallo de la API.
9. **Pruébala con datos reales** con `python -m scripts.try_tools` y con el modelo con `python -m scripts.chat`.
