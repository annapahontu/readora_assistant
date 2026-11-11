# Readora

Readora es un asistente de lectura que conversa con el usuario mediante un agente de IA. Para responder sus preguntas consulta datos reales de libros y de la comunidad lectora.

Este README es la visión general. La documentación técnica (arquitectura, decisiones, tools, agente y pruebas) está en [docs/](docs/README.md).

## Estado del proyecto

| Funcionalidad | Estado |
| --- | --- |
| Búsqueda de libros por texto, título, autor o ISBN | Implementado |
| Ficha completa (Google Books + bloque de Hardcover) | Implementado |
| Caché en memoria de las llamadas a APIs externas | Implementado |
| Reviews reales de lectores de Hardcover | Implementado |
| Tools del agente (`search_books`, `get_book_details`, `get_reviews`, `get_books_by_author`) | Implementado |
| Chat con agente (Microsoft Agent Framework + modelo de Azure AI Foundry) | En desarrollo: agente y `chat_service.ask` hechos, falta el endpoint `/chat` |
| Recomendaciones con RAG (ingesta con un script de Python y Azure AI Search) | Planificado |
| Pruebas automáticas (100 % de cobertura de `app/`) | Implementado |
| Evaluación del LLM | Planificado |
| Interfaz con NiceGUI | Planificado |
| Despliegue en Azure App Service | Planificado |

## Ampliaciones futuras

Quedan fuera del alcance actual, pero el diseño permite añadirlas más adelante:

- **Identificación por foto de la portada.** El usuario haría una foto a un libro y un modelo multimodal sacaría el título y el autor para buscar la ficha. De momento se ha dejado fuera.
- **Memoria del lector.** Una base de datos propia guardaría los gustos y los libros leídos de cada usuario, para que el agente los recuerde entre conversaciones.
- **Ingesta programada con Azure Functions.** El script de ingesta del índice de recomendaciones se ejecutaría periódicamente en lugar de lanzarse a mano.
- **Paso a Foundry Agent Service.** El agente, que ahora vive en nuestro backend, pasaría a gestionarse como servicio en Azure AI Foundry.
- **Nuevas tools.** Irán añadiéndose durante el proyecto a medida que el chat necesite más capacidades.

## Arquitectura

```mermaid
flowchart LR
    U[Usuario] --> API[FastAPI]
    API --> CS[chat_service.ask]
    CS --> AG[Agente<br/>Microsoft Agent Framework]
    AG <--> LLM[Azure AI Foundry<br/>gpt-4.1-mini]
    AG --> T[Tools<br/>book_tools.py]
    API --> C[Controllers]
    C --> S[Services]
    T --> S
    S --> R[Repositories]
    R --> GB[Google Books API]
    R --> HC[Hardcover API]
```

Los endpoints REST siguen siempre el mismo recorrido: **routes → controllers → services → repositories**. En el chat, `chat_service.ask` ejecuta el agente, que decide qué tools usar; esas tools llaman a los mismos services. El resto de la aplicación solo usa `chat_service.ask`, nunca el framework directamente. Cada capa tiene una responsabilidad:

| Capa | Responsabilidad |
| --- | --- |
| `routes` | Declaran los endpoints: solo la ruta y los parámetros |
| `controllers` | Validan la petición y traducen los errores a respuestas HTTP |
| `services` | Lógica de negocio: combinan varias fuentes y devuelven schemas Pydantic |
| `repositories` | La única capa que habla con APIs externas. Devuelven diccionarios limpios y gestionan la caché |
| `schemas` | Modelos Pydantic de entrada y salida |
| `core` | Configuración leída de variables de entorno |
| `tools` | Funciones que el agente puede llamar. Su docstring es lo que lee el modelo para decidir cuál usar |
| `agents` | Creación y configuración del agente: cliente del modelo, instrucciones, tools y opciones |
| `prompts` | Instrucciones del agente en Markdown, separadas del código |

## Puesta en marcha

### Requisitos

- Python 3.12. Las versiones más nuevas pueden no tener wheels de algunas librerías.
- Una clave de Google Books API y un token de la API de Hardcover.

### Entorno virtual e instalación (Windows, PowerShell)

Desde la raíz del proyecto:

```powershell
py -3.12 -m venv .venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
.venv\Scripts\activate
python -m pip install -r requirements.txt
```

### Archivo .env

Crea un archivo `.env` en la raíz con estas variables. Ya está en `.gitignore`, así que nunca se sube al repositorio.

```env
GOOGLE_BOOKS_API_KEY=
HARDCOVER_TOKEN=
FOUNDRY_ENDPOINT=
FOUNDRY_KEY=
FOUNDRY_CHAT_DEPLOYMENT=
FOUNDRY_EMBEDDING_DEPLOYMENT=
SEARCH_ENDPOINT=
SEARCH_KEY=
SEARCH_INDEX=
LOG_LEVEL=
```

El agente usa `FOUNDRY_ENDPOINT` (endpoint v1 de Azure OpenAI, `…openai.azure.com/openai/v1`), `FOUNDRY_KEY` y `FOUNDRY_CHAT_DEPLOYMENT`. En el despliegue estas claves irán en la configuración de la aplicación de App Service. `FOUNDRY_EMBEDDING_DEPLOYMENT` y las de Search serán necesarias para las recomendaciones.

### Arrancar el servidor

```powershell
python -m uvicorn app.main:app --reload --port 8000
```

Abre la documentación interactiva en <http://localhost:8000/docs> para probar los endpoints desde el navegador.

## Endpoints

| Método | Ruta | Descripción | Entrada | Salida |
| --- | --- | --- | --- | --- |
| GET | `/books/search` | Busca libros en Google Books | Query params: `query`, `title`, `author` (al menos uno), `lang` y `order_by` (`relevance` o `newest`) opcionales | Lista de `BookSummary` |
| GET | `/books/isbn/{isbn}` | Busca un libro por ISBN | `isbn` en la ruta | Lista de `BookSummary` |
| GET | `/books/{book_id}` | Ficha completa del libro | `book_id` de Google Books en la ruta | `BookDetails` con un bloque `hardcover` (o `null` si no se encuentra o Hardcover falla) |
| GET | `/books/{book_id}/reviews` | Reviews reales de Hardcover: hasta 5 positivas y 3 críticas, públicas, sin spoilers y de al menos 80 caracteres | `book_id` de Google Books en la ruta | `BookReviews` |

Ejemplo con *Anathema* de Keri Lake (Google Books id `uY3l0AEACAAJ`):

```powershell
curl "http://localhost:8000/books/search?title=Anathema&author=Keri%20Lake"
curl "http://localhost:8000/books/uY3l0AEACAAJ"
curl "http://localhost:8000/books/uY3l0AEACAAJ/reviews"
```

Los errores se devuelven con mensajes claros: 404 significa "Libro no encontrado", 429 o 403 indica que se ha alcanzado el límite de peticiones y 5xx que el servicio no está disponible temporalmente.

## Pruebas

### Tests automáticos

Las herramientas de pruebas (pytest, pytest-cov y respx) ya están en `requirements.txt`. Ejecuta las pruebas:

```powershell
python -m pytest                                   # todas
python -m pytest tests/repositories               # una carpeta
python -m pytest tests/repositories/test_cache.py  # un archivo
python -m pytest -k cache                          # las que contienen "cache" en el nombre
python -m pytest --cov --cov-report=term-missing   # con cobertura de app/ y líneas sin cubrir
python -m pytest --cov --cov-report=html           # informe navegable en htmlcov/index.html
```

La cobertura actual es del **100 % de `app/`**, contando líneas y ramas. Si una prueba nueva o un cambio la baja, `python -m pytest --cov --cov-report=term-missing` muestra qué líneas quedan sin probar.

Las pruebas **no llaman a ninguna API real ni a Foundry** y no leen el `.env`:

- `tests/conftest.py` define variables de entorno falsas, desactiva la carga del `.env` y vacía las cachés y las sesiones antes de cada prueba.
- `respx` intercepta todas las peticiones de httpx; si alguna prueba intenta una petición no simulada, falla.
- `tests/fixtures/` contiene respuestas reales de Google Books y Hardcover para *Anathema* de Keri Lake, recortadas y sin claves, con casos raros reales: la edición española sin autor ni sinopsis, fichas duplicadas con 1 y 0 lectores, reviews de 3 caracteres o repetidas, y los errores que Hardcover devuelve con status 200.

Las pruebas están organizadas por capas, igual que `app/`, con un archivo por módulo:

| Archivo | Qué prueba |
| --- | --- |
| `repositories/test_google_books_repository.py` | Búsqueda, ficha, limpieza del HTML, reintentos ante 503 y errores 404, 429 y 5xx |
| `repositories/test_hardcover_repository.py` | Búsqueda por ISBN y por título, duplicados, `weights`/`typos`, errores en `errors` y `search.error`, reviews y libros de un autor |
| `services/test_book_service.py` | Ficha completa combinando las dos fuentes, datos de Hardcover si faltan en Google Books, libros sin ISBN y Hardcover caído |
| `repositories/test_cache.py` | Segunda llamada desde caché, errores no guardados, caducidad y regresión de `/books/isbn` |
| `controllers/test_book_controller.py` | Traducción de errores a 400, 404, 502 y 503 sin claves, tokens ni URLs en los mensajes |
| `api/test_api_books.py` | Endpoints con el `TestClient` de FastAPI: códigos, forma de las respuestas, validación y orden de las rutas |
| `tools/test_book_tools.py` | Esquemas de las tools, su salida para el modelo y que nunca lanzan excepciones |
| `agents/test_chat_service.py` | Construcción del agente, `chat_service.ask`, sesiones y su caducidad (con un agente simulado) |

### Script de prueba del agente

```powershell
python -m scripts.try_agent
```

Hace siete preguntas al agente con el modelo real (si un libro le pega a alguien que le gusta el romance, si es largo, sus tropes, qué dicen los lectores, otros libros de la autora, un libro inexistente y una recomendación general) y una conversación de dos mensajes en la misma sesión. Para cada una imprime la respuesta, las tools llamadas en orden con sus argumentos y los tokens. **Gasta tokens de Foundry** (unos 38.000 por ejecución).

### Chat interactivo

```powershell
python -m scripts.chat
```

Para conversar con Readora desde la terminal. Todos los mensajes van a la misma sesión, así que el agente recuerda la conversación y lo que ya consultó, sin volver a buscarlo. Escribe `/nueva` para empezar otra conversación y `/salir` para terminar. Después de cada respuesta muestra las tools usadas y los tokens. **Gasta tokens de Foundry.**

### Script de prueba de las tools

```powershell
python -m scripts.try_tools
```

Ejecuta las tools con *Anathema* de Keri Lake imitando el flujo real del agente. Primero busca el libro con `search_books`, toma el `book_id` del resultado y lo usa en `get_book_details` y `get_reviews`. Después llama a `get_books_by_author`. Imprime el JSON que recibiría el modelo en cada paso. Llama a Google Books y Hardcover de verdad, pero no al modelo.

## Fuentes de datos

- **Google Books API**: es la fuente principal de la ficha (título, autores, sinopsis, ISBN, páginas, editorial, fecha, géneros y portada).
- **Hardcover API** (GraphQL): aporta los datos de la comunidad lectora, es decir, la nota media, el número de lectores, los moods, los tags, los avisos de contenido, la saga y las reviews. Los datos agregados se muestran siempre como datos de Hardcover, por ejemplo "4,0 en Hardcover".