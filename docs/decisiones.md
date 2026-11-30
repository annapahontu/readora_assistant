# Technical decisions

Record of Readora's technical decisions, in ADR format: context, decision and consequences.

## 1. Google Books and Hardcover as sources

- **Context:** a book's record and reader opinion are not in a single API. Goodreads has no public API and blocks scraping.
- **Decision:** use Google Books for the record and the Hardcover GraphQL API for reading community data.
- **Consequences:** the two sources do not always agree on pages, editions or ISBN, so the record combines both and says where each piece of data comes from. Google Books needs a key, and Hardcover a token with a limit of 60 requests per minute.

## 2. Hardcover for community data

- **Context:** Google Books has no reliable ratings, mood, tropes, content warnings or reviews.
- **Decision:** take the rating, readers, moods, tags, content warnings, series and reviews from Hardcover. It is always stated that they come from Hardcover.
- **Consequences:** its quirks have to be handled: errors with status 200, duplicate records (the one with the most readers is chosen), ISBNs that do not match Google Books, and tags that are not tropes or contradict each other.

## 3. Layers with tools that only call services

- **Context:** book data is used from the REST endpoints and from the chat.
- **Decision:** separate routes, controllers, services and repositories. The repositories are the only layer that talks to the data APIs, and the tools call the same services as the endpoints.
- **Rejected alternatives:** having the tools call the APIs directly, which would duplicate the cache, the data cleaning and the error handling.
- **Consequences:** each piece of logic is written once, and changing provider only affects its repository.

## 4. Tool calling instead of a fixed flow

- **Context:** the questions are very varied: what a book is about, whether it is long, what readers think, what else an author has written.
- **Decision:** give the agent tools and let the model choose which to call and in what order.
- **Rejected alternatives:** a fixed flow that always requests all the data, which spends more tokens and does not allow chaining queries.
- **Consequences:** the model may choose the wrong tool, so the docstrings and the instructions must be clear. There is a maximum of 5 tool rounds per message.

## 5. Microsoft Agent Framework with the agent in the backend

- **Context:** a tool calling loop and a conversation memory are needed.
- **Decision:** use Microsoft Agent Framework (`agent-framework-foundry`, version pinned in `requirements.txt`), run inside the FastAPI app.
- **Rejected alternatives:** writing the loop by hand with the OpenAI SDK, or using Foundry Agent Service, which would take the agent out of the backend and make it harder to debug.
- **Consequences:** the tools are plain Python functions and are tested without the model.

## 6. `gpt-4.1-mini` as the agent's model

- **Context:** the project budget is limited and the model must support tool calling.
- **Decision:** use `gpt-4.1-mini` in a Standard or Global Standard deployment.
- **Rejected alternatives:** larger models, because of cost.
- **Consequences:** it is cheap and chooses tools well, but it does not always follow all the instructions. The evaluation measures those cases.

## 7. Connecting to Foundry with `OpenAIChatCompletionClient` and a key

- **Context:** `FOUNDRY_ENDPOINT` is an Azure OpenAI v1 endpoint with a key. The `FoundryChatClient` client requires a project endpoint and an Entra ID credential.
- **Decision:** connect with `OpenAIChatCompletionClient`, using `FOUNDRY_ENDPOINT`, `FOUNDRY_KEY` and `FOUNDRY_CHAT_DEPLOYMENT`. The connection lives in `app/agents/readora_agent.py`, not in a repository, because the framework manages communication with the model. On App Service, the key goes in the application settings.
- **Rejected alternatives:** `FoundryChatClient` with Entra ID and Managed Identity, more secure but with more configuration.
- **Consequences:** the same configuration locally and in Azure. The key never goes in the code or the logs.

## 8. Real reviews as context for the agent

- **Context:** to answer what readers think, the agent needs their reviews.
- **Decision:** pass the real reviews to the agent through the `get_reviews` tool (up to 5 positive and 3 critical, public, without spoilers, at least 80 characters and trimmed to 600) and have the model summarize them.
- **Rejected alternatives:** first generating a community summary with another model call. It would be one more call per book and the nuances of each review would be lost.
- **Consequences:** answers rely on real opinions. The instructions require paraphrasing and presenting them as the opinions of some readers.

## 9. Agent instructions in a Markdown file

- **Context:** the instructions change often while testing the agent.
- **Decision:** store them in `app/prompts/readora_system.md` and load them with `load_readora_instructions()`.
- **Consequences:** changing the behavior means editing a text that is reviewed in a diff, without touching Python.

## 10. Conversation memory with `AgentSession`

- **Context:** if the conversation is resent only as text, the agent does not have the book data and looks it up again in every message.
- **Decision:** one Microsoft Agent Framework `AgentSession` per conversation. The session also stores the tool calls and their results.
- **Consequences:** the agent reuses what it has already queried. In exchange, each message sends the whole conversation to the model, so tokens grow with its length.

## 11. In-memory cache with `TTLCache`

- **Context:** Google Books and Hardcover have quotas, and the agent may request the same data several times.
- **Decision:** `cachetools.TTLCache` in the repositories (24 h for the Google Books record, 1 h for Hardcover data) and in `chat_service` for sessions (2 h without activity, maximum 500).
- **Rejected alternatives:** Redis or a database, which would add a service and cost.
- **Consequences:** no cost, but it is lost when the server restarts and is not shared between instances. Only successful responses are stored, and copies are returned.

## 12. Errors shared between controllers and tools

- **Context:** controllers and tools translated the same API errors separately, and the texts had diverged.
- **Decision:** classify errors in `app/services/errors.py`. The controller adds the HTTP code and the tool returns the message inside `{"error": ...}`.
- **Rejected alternatives:** having the tools import the controllers, which breaks the layer order.
- **Consequences:** a single place to change a message. A test checks that the tool and the controller return the same text. `services` knows nothing about HTTP.

## 13. `POST /chat` returns the full conversation

- **Context:** for each question, the evaluation needs the answer, the tools with their arguments, the text each tool returned and the tokens.
- **Decision:** `POST /chat` returns the full `ChatResponse`. It is the same `chat_service.ask` result that the evaluation uses.
- **Rejected alternatives:** one endpoint with only the answer and a separate debug endpoint for the evaluation, which would have to be maintained in parallel.
- **Consequences:** the response is larger, because it includes the tool texts. The data is public book data.

## 14. Evaluation judge: a different model from the one that answers

- **Context:** the quality metrics need an LLM to judge each answer. If the same model that answers also judges, it may favor its own answers.
- **Decision:** the judge is a separate Foundry deployment, set in `FOUNDRY_JUDGE_DEPLOYMENT`. By default it uses the same resource as the agent, and no OpenAI key is needed. The metrics without a judge carry a model that fails if it is called.
- **Rejected alternatives:** DeepEval's default judge, which requires another OpenAI account, and the same `gpt-4.1-mini` that answers.
- **Consequences:** a reasoning judge such as `gpt-5-mini` spends many output tokens. The steps of each judge metric are in `eval/deepeval_metrics.py`, and changing them changes what is measured.

## 15. NiceGUI interface inside the same FastAPI app

- **Context:** the chat could only be tested from the terminal or with `POST /chat`. An interface was needed that deployed to the same App Service F1, without another service or another language.
- **Decision:** a NiceGUI page mounted with `ui.run_with(app, mount_path="/chat-ui")`, which calls `chat_service.ask` in the same process.
- **Rejected alternatives:** a separate JavaScript frontend (another deployment and another stack) and calling `POST /chat` over HTTP from the app itself (a network round trip with no benefit).
- **Consequences:** there is one more dependency (`nicegui`) and sessions are still in memory. The theme preference uses a cookie signed with `STORAGE_SECRET`, which should be set in Azure.
