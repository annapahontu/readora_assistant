# Decisiones técnicas

Registro breve de las decisiones técnicas de Readora, en formato ADR (Architecture Decision Record). Las fechas son aproximadas y salen del historial del proyecto.

## 1. Google Books y Hardcover en lugar de scraping de Goodreads

- **Fecha:** noviembre de 2026 (inicio del proyecto).
- **Contexto:** necesitamos la ficha de un libro (título, autores, sinopsis, ISBN, páginas) y la opinión de los lectores. Goodreads es la referencia más conocida, pero no tiene API pública y bloquea el scraping.
- **Decisión:** usar la API de Google Books para la ficha y la API GraphQL de Hardcover para los datos de la comunidad lectora.
- **Alternativas descartadas:** scraping de Goodreads (sin API, bloqueado y frágil ante cualquier cambio de su web).
- **Consecuencias:** dos fuentes con datos que no siempre coinciden (páginas, ediciones, ISBN), así que la ficha combina ambas. Google Books necesita clave (sin ella la cuota anónima puede ser 0) y Hardcover un token, con un límite de 60 peticiones por minuto.

## 2. Hardcover como fuente de los datos de la comunidad

- **Fecha:** noviembre de 2026.
- **Contexto:** Google Books trae la ficha, pero no lo que piensan los lectores: valoraciones fiables, ambiente, tropes, avisos de contenido ni reviews.
- **Decisión:** tomar de Hardcover la nota, el número de lectores, los moods, los tags, los avisos de contenido, la saga y las reviews. Estos datos se presentan siempre indicando que vienen de Hardcover (por ejemplo, "4,0 en Hardcover").
- **Alternativas descartadas:** usar solo la nota de Google Books, que muchas veces no existe o tiene muy pocos votos.
- **Consecuencias:** hay que tratar las particularidades de Hardcover: errores con status 200 (en `errors` o en `search.error`), fichas duplicadas del mismo libro (se elige la de más lectores), ISBN que no coinciden con los de Google Books (se busca después por título y autor) y tags que no siempre son tropes o que se contradicen.

## 3. Arquitectura por capas con tools que solo llaman a services

- **Fecha:** noviembre de 2026.
- **Contexto:** el proyecto es de formación y tiene que ser fácil de explicar. Además, los datos de libros se usan desde dos sitios: los endpoints REST y el chat.
- **Decisión:** separar routes, controllers, services y repositories, con los repositories como única capa que habla con las APIs de datos. Las tools del agente llaman a los mismos services que los endpoints, nunca a repositories ni APIs.
- **Alternativas descartadas:** que las tools llamen directamente a las APIs, lo que duplicaría la lógica (combinar fuentes, caché, limpieza) y la manera de tratar los errores.
- **Consecuencias:** la caché, la limpieza de datos y la combinación de Google Books y Hardcover se escriben una sola vez. Cambiar de proveedor solo afecta a su repository. La conexión con el modelo de Foundry es una excepción (ver la decisión 7).

## 4. Tool calling en lugar de un flujo fijo

- **Fecha:** noviembre de 2026.
- **Contexto:** las preguntas de los usuarios son muy variadas: de qué va un libro, si es largo, qué opinan los lectores, qué más ha escrito la autora. Un flujo fijo pediría siempre todos los datos.
- **Decisión:** darle al agente tools y que el modelo decida cuáles llamar y en qué orden según la pregunta.
- **Alternativas descartadas:** un flujo fijo que buscara el libro, pidiera ficha y reviews y se lo pasara todo al modelo. Gastaría más tokens y llamadas en cada pregunta y no permitiría encadenar consultas, como buscar un libro del que no se tiene el id.
- **Consecuencias:** el modelo puede equivocarse al elegir una tool, así que los docstrings de las tools y las instrucciones tienen que ser muy claros. Por eso hay reglas como "nunca inventes un `book_id`" y un máximo de 5 vueltas de tools por mensaje.

## 5. Microsoft Agent Framework con el agente en nuestro backend

- **Fecha:** 10 de noviembre de 2026.
- **Contexto:** necesitamos un agente que gestione el bucle de tool calling (llamar al modelo, ejecutar las tools, devolver los resultados) y la memoria de la conversación.
- **Decisión:** usar Microsoft Agent Framework para Python (paquete `agent-framework-foundry`, con la versión fijada en `requirements.txt`), con el agente ejecutándose dentro de nuestra FastAPI. Antes de construir el agente real se validó con un spike (`scripts/spike_agent.py`) que el framework funcionaba con nuestro modelo de Foundry y elegía bien las tools.
- **Alternativas descartadas:** escribir el bucle de tool calling a mano con el SDK de OpenAI (más código que mantener), o usar Foundry Agent Service desde el principio (el agente viviría fuera de nuestro backend y sería más difícil de depurar en un proyecto de formación).
- **Consecuencias:** las tools son funciones de Python normales y se prueban sin el modelo. Foundry Agent Service queda como posible evolución.

## 6. gpt-4.1-mini como modelo del agente

- **Fecha:** noviembre de 2026.
- **Contexto:** el presupuesto total es de 45 € y el modelo tiene que soportar tool calling.
- **Decisión:** usar `gpt-4.1-mini`, desplegado en Azure AI Foundry con un despliegue Standard o Global Standard (nunca Provisioned).
- **Alternativas descartadas:** modelos más grandes, por coste.
- **Consecuencias:** es barato y elige bien las tools, pero no siempre sigue todas las instrucciones (por ejemplo, a veces vuelve a pedir una ficha que ya tiene en la sesión). Esto se medirá en la evaluación del LLM.

## 7. Conexión a Foundry con OpenAIChatCompletionClient y clave

- **Fecha:** 11 de noviembre de 2026.
- **Contexto:** el `FOUNDRY_ENDPOINT` del proyecto es un endpoint v1 de Azure OpenAI (`…openai.azure.com/openai/v1`) con clave. `FoundryChatClient`, el cliente que muestra la documentación de Microsoft Agent Framework, pide un endpoint de proyecto de Foundry y una credencial de Entra ID.
- **Decisión:** conectar con `OpenAIChatCompletionClient` usando `FOUNDRY_ENDPOINT`, `FOUNDRY_KEY` y `FOUNDRY_CHAT_DEPLOYMENT`. En esta fase no se usa Entra ID, Managed Identity ni Key Vault: en el despliegue, la clave irá en la configuración de la aplicación de App Service. La conexión vive en `app/agents/readora_agent.py` y no en un repository, porque el framework gestiona él mismo la comunicación con el modelo.
- **Alternativas descartadas:** `FoundryChatClient` con Entra ID y Managed Identity, más seguro pero con más configuración de la que necesita esta fase.
- **Consecuencias:** configuración sencilla y la misma en local y en Azure. La clave debe tratarse con cuidado: nunca en el código ni en los logs.

## 8. Reviews en bruto como contexto del chat

- **Fecha:** noviembre de 2026.
- **Contexto:** para responder qué opinan los lectores, el agente necesita sus reviews. Se llegó a hacer un endpoint (`/books/{book_id}/community`) que generaba con IA un resumen de la opinión de la comunidad, pero se retiró.
- **Decisión:** pasar al agente las reviews reales (hasta 5 positivas y 3 críticas, públicas, sin spoilers, de al menos 80 caracteres y recortadas a 600 caracteres) mediante la tool `get_reviews`, y que el modelo las resuma al responder.
- **Alternativas descartadas:** generar antes un resumen de la comunidad con otra llamada al modelo. Sería una llamada más por libro y el agente perdería los matices de cada review.
- **Consecuencias:** el agente responde a preguntas concretas (si engancha, si el ritmo es lento) a partir de opiniones reales. Las instrucciones le obligan a parafrasear sin copiar frases y a presentarlas como opiniones de algunos lectores.

## 9. Instrucciones del agente en un archivo Markdown aparte

- **Fecha:** 11 de noviembre de 2026.
- **Contexto:** las instrucciones del agente cambian a menudo al probarlo con conversaciones reales.
- **Decisión:** guardarlas en `app/prompts/readora_system.md` y cargarlas con `load_readora_instructions()`.
- **Alternativas descartadas:** escribirlas como una cadena de texto dentro del código.
- **Consecuencias:** cambiar el comportamiento del agente es editar un archivo de texto, fácil de leer y de revisar en un diff, sin tocar Python.

## 10. Memoria de conversación con AgentSession

- **Fecha:** 11 de noviembre de 2026.
- **Contexto:** la primera versión de `ask` recibía el historial como texto (preguntas y respuestas). El modelo sabía de qué libro se hablaba, pero no tenía sus datos y volvía a buscarlo en cada mensaje.
- **Decisión:** usar una `AgentSession` de Microsoft Agent Framework por conversación. La sesión guarda también las llamadas a tools y sus resultados.
- **Alternativas descartadas:** seguir reenviando solo el texto del historial.
- **Consecuencias:** en los mensajes siguientes el agente reutiliza lo que ya consultó (por ejemplo, "¿Y tiene avisos de contenido?" pasó de repetir la búsqueda a no usar ninguna tool, con la mitad de tokens). A cambio, cada mensaje envía toda la conversación al modelo y los tokens crecen con su longitud.

## 11. Caché en memoria con TTLCache para las APIs y las sesiones

- **Fecha:** noviembre de 2026.
- **Contexto:** Google Books y Hardcover tienen cuotas y límites, y el agente puede pedir los mismos datos varias veces. Las sesiones de conversación también hay que guardarlas en algún sitio.
- **Decisión:** usar `cachetools.TTLCache` en memoria: en los repositories para las respuestas de las APIs (24 h la ficha de Google Books, 1 h los datos de Hardcover) y en `chat_service` para las sesiones (2 h sin actividad, máximo 500).
- **Alternativas descartadas:** una caché externa como Redis o una base de datos, que añadirían un servicio más y coste.
- **Consecuencias:** sencillo y sin coste, pero los datos se pierden al reiniciar el servidor y no se comparten entre instancias. Solo se guardan respuestas correctas, y la caché devuelve copias para que nadie pueda modificar lo guardado por accidente.

## 12. Ingesta futura con un script de Python bajo demanda

- **Fecha:** noviembre de 2026.
- **Contexto:** las recomendaciones con RAG necesitarán un índice de libros en Azure AI Search, que hay que llenar con un proceso de ingesta (extraer, transformar y cargar).
- **Decisión:** hacer la ingesta con un script de Python (`scripts/ingest.py`) que se ejecuta a mano cuando haga falta, empezando con unos 300 libros.
- **Alternativas descartadas:** Azure Functions para ejecutarla de forma programada. Añade un servicio más y configuración que no hacen falta mientras el índice se actualice pocas veces.
- **Consecuencias:** el índice solo se actualiza cuando alguien lanza el script. La ingesta programada con Azure Functions queda como ampliación futura.

## 13. Identificación por foto y memoria del lector fuera del alcance actual

- **Fecha:** noviembre de 2026.
- **Contexto:** la idea inicial incluía identificar un libro a partir de una foto de su portada y recordar los gustos de cada lector entre conversaciones.
- **Decisión:** dejar las dos cosas como ampliaciones futuras y centrar esta fase en el chat con tools.
- **Alternativas descartadas:** hacerlas ya, lo que retrasaría el chat, que es la parte central.
- **Consecuencias:** el usuario indica el libro por su título o autor. Cuando se aborden, la foto necesitará un modelo multimodal y la memoria del lector una base de datos propia.
