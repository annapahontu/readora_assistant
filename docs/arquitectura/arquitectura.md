# Arquitectura

Readora es una aplicación FastAPI escrita en Python 3.12. Tiene dos formas de entrada:

- **Endpoints REST de libros** (`/books/...`): búsqueda, ficha completa y reviews.
- **Chat con un agente de IA**: un agente de Microsoft Agent Framework que usa el modelo `gpt-4.1-mini` de Azure AI Foundry y consulta los datos de libros mediante tools. Hoy se usa desde `chat_service.ask` (y desde los scripts de prueba). El endpoint `POST /chat` todavía no existe.

## Diagrama

```mermaid
flowchart LR
    U[Usuario] --> API[FastAPI]
    API --> R1[routes] --> C[controllers] --> S[services]
    API -. "POST /chat (pendiente)" .-> CS[chat_service.ask]
    CS --> AG[Agente<br/>Microsoft Agent Framework]
    AG <--> LLM[Azure AI Foundry<br/>gpt-4.1-mini]
    AG --> T[tools<br/>book_tools.py]
    T --> S
    S --> REP[repositories]
    REP --> GB[Google Books API]
    REP --> HC[Hardcover API]
```

## Capas

El código está en `app/`, organizado por capas. Cada una tiene una única responsabilidad:

| Capa | Carpeta | Responsabilidad |
| --- | --- | --- |
| routes | `app/routes/` | Declaran los endpoints: solo la ruta y los parámetros. |
| controllers | `app/controllers/` | Validan la petición y traducen los errores a `HTTPException` (400, 404, 502, 503) con mensajes sin claves ni URLs. |
| services | `app/services/` | Lógica de negocio. `book_service` combina Google Books y Hardcover y devuelve schemas Pydantic. `chat_service` es la puerta de entrada al agente. |
| repositories | `app/repositories/` | La única capa que habla con las APIs de datos (Google Books y Hardcover). Devuelven diccionarios con nombres de campo estables y gestionan la caché. |
| schemas | `app/schemas/` | Modelos Pydantic de entrada y salida (`BookSummary`, `BookDetails`, `HardcoverInfo`, `BookReviews`, `AuthorBook`...). |
| core | `app/core/` | Configuración leída de variables de entorno (`.env` en local, configuración de la aplicación en App Service). |
| tools | `app/tools/` | Funciones que el agente puede llamar. Solo llaman a services y devuelven JSON compacto. Ver [tools.md](../tools.md). |
| agents | `app/agents/` | Construcción del agente: cliente del modelo, instrucciones, tools y opciones. Ver [agente.md](../agente.md). |
| prompts | `app/prompts/` | Instrucciones del agente en Markdown, separadas del código, y la función que las carga. |

Los endpoints REST siguen siempre el orden **routes → controllers → services → repositories**. Ninguna route ni ningún controller llama directamente a una API externa.

**Excepción deliberada: la conexión con Foundry.** El agente habla con el modelo de Azure AI Foundry directamente desde `app/agents/readora_agent.py`, a través del cliente de Microsoft Agent Framework, y no desde un repository. El framework gestiona él mismo la conversación con el modelo y la ejecución de las tools, así que envolverlo en un repository no aportaría nada en esta fase. Los repositories siguen siendo la única capa que habla con las APIs de datos de libros. Ver la [decisión 7](../decisiones.md#7-conexión-a-foundry-con-openaichatcompletionclient-y-clave).

### Todo el chat pasa por `chat_service.ask`

`app/services/chat_service.py` es la única puerta de entrada al agente. El resto de la aplicación (y en el futuro el endpoint `/chat`) solo llama a:

```python
await chat_service.ask(message, session_id)
```

Nadie fuera de `chat_service` importa Microsoft Agent Framework ni el agente. Así, si cambia el framework o el modelo, solo cambian `app/agents/` y `chat_service`.

`ask` devuelve un diccionario con:

- `session_id`: para seguir la misma conversación.
- `answer`: la respuesta del agente.
- `tools`: las tools llamadas en ese mensaje, en orden y con sus argumentos.
- `books`: los libros consultados (`book_id`, título y autor).
- `tokens`: tokens de entrada, salida y total, si el framework los da.

Además registra en el log cada tool llamada con sus argumentos y el total de tokens, nunca claves.

## Recorrido de una pregunta al chat

Ejemplo: el usuario pregunta "¿Qué tal está Anathema de Keri Lake?".

1. **`chat_service.ask`** recupera la sesión de la conversación (o crea una nueva) y ejecuta el agente con el mensaje.
2. **El agente** envía al modelo `gpt-4.1-mini` las instrucciones de `app/prompts/readora_system.md`, el historial de la sesión, el mensaje y el esquema de las cuatro tools.
3. **El modelo decide** qué necesita. Como no tiene el `book_id`, pide `search_books(title="Anathema", author="Keri Lake")`.
4. **El framework ejecuta la tool.** `search_books` llama a `book_service.search_by_title_author`, que llama a `google_books_repository.search_books`, que hace la petición a Google Books (o usa la caché).
5. **La vuelta:** el repository devuelve diccionarios limpios, el service los convierte en schemas Pydantic y los ordena por coincidencia, y la tool los convierte en un JSON compacto. El framework se lo devuelve al modelo.
6. **Siguiente vuelta.** Con el `book_id`, el modelo pide `get_book_details`. Esta vez `book_service.get_details` combina la ficha de Google Books con los datos de Hardcover (nota, lectores, moods, tags, saga).
7. **Respuesta final.** Cuando el modelo tiene lo que necesita, redacta la respuesta. Como mucho hay 5 vueltas de tools por mensaje.
8. **`chat_service.ask`** extrae de la respuesta las tools llamadas, los libros consultados y los tokens, lo registra en el log y lo devuelve junto con el `session_id`.

## Sesiones de conversación

Cada conversación es una `AgentSession` de Microsoft Agent Framework. La sesión guarda todos los mensajes, **incluidas las llamadas a tools y sus resultados**. Por eso, si el usuario pregunta después "¿Y tiene avisos de contenido?", el agente ya tiene la ficha y no necesita volver a buscar el libro.

- Para seguir una conversación se pasa el `session_id` devuelto por la llamada anterior. Con `None`, un id desconocido o uno caducado se empieza una conversación nueva.
- `chat_service.reset_session(session_id)` olvida una conversación.

### Caché de sesiones

Las sesiones se guardan en memoria en `chat_service`, en un `TTLCache`:

- Una conversación sin actividad durante **2 horas** se olvida (`SESSION_TTL`). Cada mensaje renueva ese plazo.
- Como máximo se guardan **500** conversaciones (`MAX_SESSIONS`).

### Límites

- Las sesiones se pierden al reiniciar el servidor.
- No se comparten entre instancias: con varias instancias de App Service, cada una tendría sus propias sesiones.
- Cada mensaje envía al modelo toda la conversación, fichas y reviews incluidas, así que los tokens crecen con la longitud de la conversación.

Para conservar conversaciones entre reinicios haría falta guardarlas en una base de datos; el framework permite convertir una sesión a diccionario (`session.to_dict()`). Encaja con la ampliación futura de memoria del lector.

## Caché de las APIs

Los repositories guardan en memoria (`TTLCache`) las respuestas correctas de las APIs:

| Dato | Duración |
| --- | --- |
| Ficha de Google Books | 24 h |
| Libro en Hardcover y libros de un autor | 1 h |
| Reviews de Hardcover | 1 h |

- Las búsquedas de Google Books no se cachean.
- Los errores no se guardan. Un "no encontrado" de Hardcover sí se guarda.
- La caché devuelve siempre una copia, así que modificar un resultado no altera lo guardado.
- Como las sesiones, se vacía al reiniciar y no se comparte entre instancias.

## Esta fase y lo futuro

| Parte | Estado |
| --- | --- |
| Endpoints de libros, caché y reviews | Implementado |
| Agente con tools, `chat_service.ask` y sesiones | Implementado (fase actual) |
| Endpoint `POST /chat` | Pendiente |
| Recomendaciones con RAG: extracción de filtros, embeddings con `text-embedding-3-small`, búsqueda híbrida en Azure AI Search y elección de 3 libros por el modelo | Futuro |
| Ingesta (`scripts/ingest.py`): extraer libros de Hardcover y Google Books, transformarlos y generar embeddings, y cargarlos en Azure AI Search | Futuro |
| Interfaz con NiceGUI montada en la misma FastAPI | Futuro |
| Despliegue en Azure App Service | Futuro |

En la fase de recomendaciones aparecerán piezas que hoy no existen, como un service de recomendaciones y un repository de Azure AI Search.
