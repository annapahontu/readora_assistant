# Readora

Readora is a reading assistant. It answers questions about books using data from Google Books and Hardcover, including reader opinions.

The technical documentation (architecture, agent, tools, tests and decisions) is in [docs/](docs/README.md). The agent evaluation is in [eval/](eval/README.md).

## Features

| Feature | Status |
| --- | --- |
| Search by free text, title, author or ISBN | Implemented |
| Full book record with the Hardcover block | Implemented |
| Hardcover reader reviews | Implemented |
| Chat with the agent (`POST /chat`) | Implemented |
| Agent evaluation with DeepEval | Implemented |
| NiceGUI chat interface (`/chat-ui/`) | Implemented |
| Deployment on Azure App Service | Implemented, with the API and the chat interface: [/docs](https://readora-e7e9a7a5etbchvgw.swedencentral-01.azurewebsites.net/docs) and [/chat-ui/](https://readora-e7e9a7a5etbchvgw.swedencentral-01.azurewebsites.net/chat-ui/) |
| Book identification from a cover photo | Extension |
| Recommendations with RAG (Azure AI Search) | Extension |

## Getting started

### Requirements

- Python 3.12.
- A Google Books key and a Hardcover token.
- A chat deployment in Azure AI Foundry.

### Installation (Windows, PowerShell)

From the project root:

```powershell
py -3.12 -m venv .venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
.venv\Scripts\activate
python -m pip install -r requirements.txt
```

### The `.env` file

Create a `.env` file in the root with these variables. It is not committed to the repository.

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

- `FOUNDRY_ENDPOINT` is the Azure OpenAI v1 endpoint (`…openai.azure.com/openai/v1`).
- `FOUNDRY_JUDGE_DEPLOYMENT` is the model that judges the evaluation. Only `eval/` uses it.
- `FOUNDRY_JUDGE_ENDPOINT` and `FOUNDRY_JUDGE_KEY` are optional. If they are not set, the judge uses the same endpoint and key as Foundry.
- `STORAGE_SECRET` signs the cookie that remembers the interface's light or dark mode. It is optional: if missing, one is generated at startup and the preference is forgotten when the server restarts.

### Start the server

```powershell
python -m uvicorn app.main:app --reload --port 8000
```

The interactive documentation is at <http://localhost:8000/docs>.

The chat interface is at <http://localhost:8000/chat-ui/> (with the trailing slash). It uses the same server as the API and calls the chat service directly. The code is in `app/frontend/`:

- `theme.py`: palette, typography and paper texture.
- `chat_panel.py`: the conversation of each tab (messages, retries, new conversation).
- `chat_page.py`: the page and the NiceGUI mounting (`mount_frontend`, called from `app/main.py`).

### Deploy to Azure

`infra/` (Terraform) creates the resource group, Foundry with `gpt-4.1-mini` and the web app on App Service F1, and `scripts/deploy.ps1` uploads the code. The steps are in [docs/despliegue.md](docs/despliegue.md). The keys go in `infra/terraform.tfvars`, which git ignores.

## Endpoints

| Method | Path | Description |
| --- | --- | --- |
| GET | `/books/search` | Searches books by `query`, `title`, `author` (at least one), `lang` and `order_by` |
| GET | `/books/isbn/{isbn}` | Looks up a book by ISBN |
| GET | `/books/{book_id}` | Full record, with the `hardcover` block (or `null` if Hardcover does not respond) |
| GET | `/books/{book_id}/reviews` | Up to 5 positive and 3 critical reviews, without spoilers |
| POST | `/chat` | Talks to the agent. Body: `message` (1–1000 characters) and optional `session_id` |

Search example from PowerShell:

```powershell
Invoke-RestMethod "http://localhost:8000/books/search?title=Anathema&author=Keri%20Lake"
```

Chat example (the agent answers in Spanish):

```powershell
$body = @{ message = "¿Cuántas páginas tiene Anathema de Keri Lake?" } | ConvertTo-Json
Invoke-RestMethod -Uri http://localhost:8000/chat -Method Post -ContentType "application/json" -Body $body
```

The `/chat` response includes `answer`, `session_id`, the `tools` used, their result (`tool_results`), the `books` consulted, the `tokens` and `content_filtered`. To continue the conversation, send the `session_id` in the next request.

Errors return a clear message: 404 if the book does not exist, 503 if there is a rate limit or the service does not respond, and 422 if the message is not valid.

## Tests

```powershell
python -m pytest                                   # all
python -m pytest tests/api                         # one folder
python -m pytest --cov --cov-report=term-missing   # with coverage of app/
```

The tests do not call any API or Foundry: the APIs are simulated with `respx` and the agent with a fake client. The tests for each layer are in `tests/`, with one file per module.

To test the agent with the real model, there are two scripts. They spend Foundry tokens:

```powershell
python -m scripts.chat       # interactive conversation in the terminal
python -m scripts.try_agent  # set of reference questions
```

## Data sources

- **Google Books**: the book record (title, authors, synopsis, ISBN, pages, publisher, date, genres and cover).
- **Hardcover**: the average rating, the number of readers, moods, tags, content warnings, the series and the reviews. Hardcover data is always shown with its origin, for example "4,0 en Hardcover" (the agent's answers are in Spanish).
