# Pruebas

Las pruebas automáticas comprueban que el código de `app/` hace lo que debe sin llamar a ninguna API real ni a Foundry. Se ejecutan con pytest y cubren el 100 % de `app/`, contando líneas y ramas.

## Organización

Las pruebas están en `tests/`, organizadas por capas igual que `app/`, con un archivo por módulo:

| Archivo | Qué cubre |
| --- | --- |
| `repositories/test_google_books_repository.py` | Búsqueda, ficha, limpieza del HTML de la sinopsis, portadas con https, reintentos ante 503 con esperas de 1 s y 2 s, errores 404, 429 y 403 sin reintento, y búsqueda sin clave. |
| `repositories/test_hardcover_repository.py` | Búsqueda por ISBN y, si no aparece, por título y autor; elección de la ficha con más lectores; envío de `weights` y `typos`; errores en `errors` y en `search.error` con status 200; sin token; reviews (longitud mínima, duplicados, positivas y críticas con su límite) y libros de un autor. |
| `repositories/test_cache.py` | Segunda llamada desde caché, errores y pasos intermedios fallidos que no se guardan, "no encontrado" que sí se guarda, resultados que no modifican la caché, caducidad y regresión de `/books/isbn`. |
| `services/test_book_service.py` | Búsqueda por ISBN, reintento con texto libre, ficha que combina Google Books y Hardcover, edición sin autor ni sinopsis, libro sin ISBN, Hardcover caído o sin token y reviews de libros que no están en Hardcover. |
| `controllers/test_book_controller.py` | Traducción de cada error a 400, 404, 502 o 503 con su mensaje, que los errores inesperados no se traducen, y que ningún mensaje contiene claves, tokens ni URLs. |
| `services/test_errors.py` | Clasificación de cada tipo de error de las APIs (tipo y mensaje) y que los mensajes no llevan claves ni URLs. Lo usan los controllers y las tools, así que dicen lo mismo. |
| `api/test_api_books.py` | Endpoints de libros con el `TestClient` de FastAPI: códigos, forma de las respuestas, validación de parámetros y que `/books/search` y `/books/isbn/{isbn}` no choquen con `/books/{book_id}`. |
| `api/test_api_chat.py` | `POST /chat` con el agente simulado: que la respuesta tiene todos los campos que necesita la evaluación, sesiones, validación del mensaje (vacío, con espacios o de más de 1000 caracteres), filtro de contenido y los 503 cuando Foundry falla o falta configuración. |
| `tools/test_book_tools.py` | Esquema de cada tool (nombre, descripción, parámetros), su JSON para el modelo (sin URLs ni precios, reviews recortadas, avisos solo si se piden) y que nunca lanza excepciones ante ningún fallo. |
| `agents/test_chat_service.py` | Construcción del agente (tools, instrucciones, temperatura, límite de tokens y de vueltas), `chat_service.ask` (respuesta, tools, libros, tokens y log), sesiones y su caducidad. |
| `eval/` (`tests/eval/`) | El ejecutor de la evaluación con `chat_service.ask` simulado, y las métricas de DeepEval (deterministas y el juez con un cliente simulado). No gastan tokens. |

## Cómo se simulan las APIs y Foundry

**`tests/conftest.py`** prepara el entorno de todas las pruebas:

- Define **variables de entorno falsas** y desactiva la carga del `.env` antes de importar la aplicación. Ninguna prueba usa claves reales.
- Activa **respx** para todas las pruebas. respx intercepta todas las peticiones de httpx. Cada prueba indica qué debe responder cada URL, y cualquier petición sin simular hace fallar la prueba. Así es imposible llamar a una API real por accidente.
- **Vacía las cachés y las sesiones** antes de cada prueba, para que ninguna dependa de lo que dejó la anterior.
- Anula la espera de los reintentos y ofrece un **reloj falso** (`clock`) para probar la caducidad de los `TTLCache` sin esperar horas.

**`tests/fixtures/`** contiene respuestas reales de Google Books y Hardcover para *Anathema* de Keri Lake, recortadas y sin claves. Se cargan con `load_fixture("nombre.json")` y respx las devuelve como si vinieran de la API. Incluyen casos raros reales:

- la edición española de *El caballero y la polilla*, sin autor ni sinopsis;
- tres fichas de *Anathema* en Hardcover con 613, 1 y 0 lectores;
- reviews de 3, 4 y 10 caracteres y una repetida;
- el libro *Nightshade* duplicado entre los de Keri Lake;
- los dos tipos de error que Hardcover devuelve con status 200.

**Foundry no se llama nunca.** Las pruebas del agente lo construyen con un cliente de datos falsos, que no se conecta a nada, y prueban `chat_service.ask` con un agente simulado que devuelve una respuesta preparada con llamadas a tools. Así se comprueba todo el código de Readora alrededor del modelo sin gastar tokens.

## Comandos

Desde la raíz del proyecto, con el entorno virtual activado. pytest, pytest-cov y respx están en `requirements.txt`.

```powershell
python -m pytest                                   # todas
python -m pytest -v                                # con el nombre de cada prueba
python -m pytest tests/repositories                # una carpeta
python -m pytest tests/repositories/test_cache.py  # un archivo
python -m pytest -k cache                          # las que contienen "cache" en el nombre
```

La configuración de pytest y de la cobertura está en `pyproject.toml`.

## Cobertura

```powershell
python -m pytest --cov --cov-report=term-missing   # tabla en la terminal con las líneas sin cubrir
python -m pytest --cov --cov-report=html           # informe navegable
start htmlcov\index.html
```

La cobertura actual es del 100 % de `app/`. Si un cambio la baja, la columna `Missing` indica qué líneas o ramas quedan sin probar. Los archivos `.coverage` y `htmlcov/` no se suben al repositorio.

## Pruebas automáticas y evaluación del LLM

Estas pruebas comprueban **nuestro código**: que las APIs se consultan bien, que los datos se combinan y limpian, que los errores se traducen, que las tools devuelven lo correcto y que el agente se construye con su configuración. Son rápidas, gratis y deterministas.

No comprueban la calidad de las respuestas del modelo: si elige la tool adecuada, si sigue las instrucciones o si responde bien. Eso depende del modelo real y lo mide la evaluación en `eval/` (ver [eval/README.md](../eval/README.md)).
