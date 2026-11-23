# Readora

Readora es un asistente de lectura. Responde preguntas sobre libros con datos de Google Books y Hardcover, incluida la opinión de los lectores.

La documentación técnica (arquitectura, agente, tools, pruebas y decisiones) está en [docs/](docs/README.md). La evaluación del agente está en [eval/](eval/README.md).

## Funcionalidades

| Funcionalidad | Estado |
| --- | --- |
| Búsqueda por texto, título, autor o ISBN | Implementada |
| Ficha completa con el bloque de Hardcover | Implementada |
| Reviews de lectores de Hardcover | Implementada |
| Chat con el agente (`POST /chat`) | Implementado |
| Evaluación del agente con DeepEval | Implementada |
| Interfaz de chat con NiceGUI (`/chat-ui/`) | Implementada |
| Despliegue en Azure App Service | Implementado, con la API y la interfaz de chat: [/docs](https://readora-e7e9a7a5etbchvgw.swedencentral-01.azurewebsites.net/docs) y [/chat-ui/](https://readora-e7e9a7a5etbchvgw.swedencentral-01.azurewebsites.net/chat-ui/) |
| Identificación de libros por foto de portada | Ampliación |
| Recomendaciones con RAG (Azure AI Search) | Ampliación |

## Puesta en marcha

### Requisitos

- Python 3.12.
- Clave de Google Books y token de Hardcover.
- Un despliegue de chat en Azure AI Foundry.

### Instalación (Windows, PowerShell)

Desde la raíz del proyecto:

```powershell
py -3.12 -m venv .venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
.venv\Scripts\activate
python -m pip install -r requirements.txt
```

### Archivo `.env`

Crea un archivo `.env` en la raíz con estas variables. No se sube al repositorio.

```env
GOOGLE_BOOKS_API_KEY=
HARDCOVER_TOKEN=
FOUNDRY_ENDPOINT=
FOUNDRY_KEY=
FOUNDRY_CHAT_DEPLOYMENT=gpt-4.1-mini
FOUNDRY_JUDGE_DEPLOYMENT=
FOUNDRY_JUDGE_ENDPOINT=
FOUNDRY_JUDGE_KEY=
LOG_LEVEL=INFO
```

- `FOUNDRY_ENDPOINT` es el endpoint v1 de Azure OpenAI (`…openai.azure.com/openai/v1`).
- `FOUNDRY_JUDGE_DEPLOYMENT` es el modelo que juzga la evaluación. Solo lo usa `eval/`.
- `FOUNDRY_JUDGE_ENDPOINT` y `FOUNDRY_JUDGE_KEY` son opcionales. Si no se indican, el juez usa los mismos de Foundry.
- `STORAGE_SECRET` firma la cookie que recuerda el modo claro u oscuro de la interfaz. Es opcional: si falta, se genera uno al arrancar y la preferencia se olvida al reiniciar el servidor.

### Arrancar el servidor

```powershell
python -m uvicorn app.main:app --reload --port 8000
```

La documentación interactiva está en <http://localhost:8000/docs>.

La interfaz del chat está en <http://localhost:8000/chat-ui/> (con la barra final). Usa el mismo servidor que la API y llama directamente al servicio del chat. El código está en `app/frontend/`:

- `theme.py`: paleta, tipografía y textura de papel.
- `chat_panel.py`: la conversación de cada pestaña (mensajes, reintentos, nueva conversación).
- `chat_page.py`: la página y el montaje de NiceGUI (`mount_frontend`, llamado desde `app/main.py`).

### Desplegar en Azure

`infra/` (Terraform) crea el grupo de recursos, Foundry con `gpt-4.1-mini` y la web app en App Service F1, y `scripts/deploy.ps1` sube el código. Los pasos están en [docs/despliegue.md](docs/despliegue.md). Las claves van en `infra/terraform.tfvars`, que git ignora.

## Endpoints

| Método | Ruta | Descripción |
| --- | --- | --- |
| GET | `/books/search` | Busca libros por `query`, `title`, `author` (al menos uno), `lang` y `order_by` |
| GET | `/books/isbn/{isbn}` | Busca un libro por ISBN |
| GET | `/books/{book_id}` | Ficha completa, con el bloque `hardcover` (o `null` si Hardcover no responde) |
| GET | `/books/{book_id}/reviews` | Hasta 5 reviews positivas y 3 críticas, sin spoilers |
| POST | `/chat` | Conversa con el agente. Body: `message` (1–1000 caracteres) y `session_id` opcional |

Ejemplo de búsqueda desde PowerShell:

```powershell
Invoke-RestMethod "http://localhost:8000/books/search?title=Anathema&author=Keri%20Lake"
```

Ejemplo de chat:

```powershell
$body = @{ message = "¿Cuántas páginas tiene Anathema de Keri Lake?" } | ConvertTo-Json
Invoke-RestMethod -Uri http://localhost:8000/chat -Method Post -ContentType "application/json" -Body $body
```

La respuesta de `/chat` incluye `answer`, `session_id`, las `tools` usadas, su resultado (`tool_results`), los `books` consultados, los `tokens` y `content_filtered`. Para seguir la conversación, envía el `session_id` en la siguiente petición.

Los errores devuelven un mensaje claro: 404 si el libro no existe, 503 si hay límite de peticiones o el servicio no responde, y 422 si el mensaje no es válido.

## Pruebas

```powershell
python -m pytest                                   # todas
python -m pytest tests/api                         # una carpeta
python -m pytest --cov --cov-report=term-missing   # con cobertura de app/
```

Las pruebas no llaman a ninguna API ni a Foundry: las APIs se simulan con `respx` y el agente con un cliente falso. Las pruebas de cada capa están en `tests/`, con un archivo por módulo.

Para probar el agente con el modelo real, hay dos scripts. Gastan tokens de Foundry:

```powershell
python -m scripts.chat       # conversación interactiva en la terminal
python -m scripts.try_agent  # batería de preguntas de referencia
```

## Fuentes de datos

- **Google Books**: la ficha del libro (título, autores, sinopsis, ISBN, páginas, editorial, fecha, géneros y portada).
- **Hardcover**: la nota media, el número de lectores, los moods, los tags, los avisos de contenido, la saga y las reviews. Los datos de Hardcover se muestran siempre indicando su origen, por ejemplo "4,0 en Hardcover".
