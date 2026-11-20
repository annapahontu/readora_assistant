# Decisiones técnicas

Registro de las decisiones técnicas de Readora, en formato ADR: contexto, decisión y consecuencias.

## 1. Google Books y Hardcover como fuentes

- **Contexto:** la ficha de un libro y la opinión de los lectores no están en una sola API. Goodreads no tiene API pública y bloquea el scraping.
- **Decisión:** usar Google Books para la ficha y la API GraphQL de Hardcover para los datos de la comunidad lectora.
- **Consecuencias:** las dos fuentes no siempre coinciden en páginas, ediciones o ISBN, así que la ficha combina ambas y dice de dónde sale cada dato. Google Books necesita clave, y Hardcover un token con un límite de 60 peticiones por minuto.

## 2. Hardcover para los datos de la comunidad

- **Contexto:** Google Books no tiene valoraciones fiables, ambiente, tropes, avisos de contenido ni reviews.
- **Decisión:** tomar de Hardcover la nota, los lectores, los moods, los tags, los avisos de contenido, la saga y las reviews. Siempre se indica que vienen de Hardcover.
- **Consecuencias:** hay que tratar sus particularidades: errores con status 200, fichas duplicadas (se elige la de más lectores), ISBN que no coinciden con Google Books, y tags que no son tropes o se contradicen.

## 3. Capas con tools que solo llaman a services

- **Contexto:** los datos de libros se usan desde los endpoints REST y desde el chat.
- **Decisión:** separar routes, controllers, services y repositories. Los repositories son la única capa que habla con las APIs de datos, y las tools llaman a los mismos services que los endpoints.
- **Alternativas descartadas:** que las tools llamen directamente a las APIs, lo que duplicaría la caché, la limpieza de datos y el tratamiento de errores.
- **Consecuencias:** cada lógica se escribe una vez, y cambiar de proveedor solo afecta a su repository.

## 4. Tool calling en lugar de un flujo fijo

- **Contexto:** las preguntas son muy variadas: de qué va un libro, si es largo, qué opinan los lectores, qué más ha escrito una autora.
- **Decisión:** dar tools al agente y dejar que el modelo elija cuáles llamar y en qué orden.
- **Alternativas descartadas:** un flujo fijo que pida siempre todos los datos, que gasta más tokens y no permite encadenar consultas.
- **Consecuencias:** el modelo puede elegir mal una tool, así que los docstrings y las instrucciones deben ser claros. Hay un máximo de 5 vueltas de tools por mensaje.

## 5. Microsoft Agent Framework con el agente en el backend

- **Contexto:** hace falta un bucle de tool calling y una memoria de conversación.
- **Decisión:** usar Microsoft Agent Framework (`agent-framework-foundry`, versión fijada en `requirements.txt`), ejecutado dentro de la FastAPI.
- **Alternativas descartadas:** escribir el bucle a mano con el SDK de OpenAI, o usar Foundry Agent Service, que sacaría el agente del backend y lo haría más difícil de depurar.
- **Consecuencias:** las tools son funciones de Python normales y se prueban sin el modelo.

## 6. `gpt-4.1-mini` como modelo del agente

- **Contexto:** el presupuesto del proyecto es limitado y el modelo debe soportar tool calling.
- **Decisión:** usar `gpt-4.1-mini` en un despliegue Standard o Global Standard.
- **Alternativas descartadas:** modelos más grandes, por coste.
- **Consecuencias:** es barato y elige bien las tools, pero no siempre sigue todas las instrucciones. La evaluación mide esos casos.

## 7. Conexión a Foundry con `OpenAIChatCompletionClient` y clave

- **Contexto:** `FOUNDRY_ENDPOINT` es un endpoint v1 de Azure OpenAI con clave. El cliente `FoundryChatClient` pide un endpoint de proyecto y una credencial de Entra ID.
- **Decisión:** conectar con `OpenAIChatCompletionClient`, usando `FOUNDRY_ENDPOINT`, `FOUNDRY_KEY` y `FOUNDRY_CHAT_DEPLOYMENT`. La conexión vive en `app/agents/readora_agent.py`, no en un repository, porque el framework gestiona la comunicación con el modelo. En App Service, la clave va en la configuración de la aplicación.
- **Alternativas descartadas:** `FoundryChatClient` con Entra ID y Managed Identity, más seguro pero con más configuración.
- **Consecuencias:** la misma configuración en local y en Azure. La clave nunca va en el código ni en los logs.

## 8. Reviews reales como contexto del agente

- **Contexto:** para responder qué opinan los lectores, el agente necesita sus reviews.
- **Decisión:** pasar las reviews reales al agente mediante la tool `get_reviews` (hasta 5 positivas y 3 críticas, públicas, sin spoilers, de al menos 80 caracteres y recortadas a 600) y que el modelo las resuma.
- **Alternativas descartadas:** generar antes un resumen de la comunidad con otra llamada al modelo. Sería una llamada más por libro y se perderían los matices de cada review.
- **Consecuencias:** las respuestas se apoyan en opiniones reales. Las instrucciones obligan a parafrasear y a presentarlas como opiniones de algunos lectores.

## 9. Instrucciones del agente en un archivo Markdown

- **Contexto:** las instrucciones cambian a menudo al probar el agente.
- **Decisión:** guardarlas en `app/prompts/readora_system.md` y cargarlas con `load_readora_instructions()`.
- **Consecuencias:** cambiar el comportamiento es editar un texto que se revisa en un diff, sin tocar Python.

## 10. Memoria de conversación con `AgentSession`

- **Contexto:** si la conversación se reenvía solo como texto, el agente no tiene los datos de los libros y los vuelve a buscar en cada mensaje.
- **Decisión:** una `AgentSession` de Microsoft Agent Framework por conversación. La sesión guarda también las llamadas a tools y sus resultados.
- **Consecuencias:** el agente reutiliza lo ya consultado. A cambio, cada mensaje envía toda la conversación al modelo, así que los tokens crecen con su longitud.

## 11. Caché en memoria con `TTLCache`

- **Contexto:** Google Books y Hardcover tienen cuotas, y el agente puede pedir los mismos datos varias veces.
- **Decisión:** `cachetools.TTLCache` en los repositories (24 h la ficha de Google Books, 1 h los datos de Hardcover) y en `chat_service` para las sesiones (2 h sin actividad, máximo 500).
- **Alternativas descartadas:** Redis o una base de datos, que añadirían un servicio y coste.
- **Consecuencias:** sin coste, pero se pierde al reiniciar el servidor y no se comparte entre instancias. Solo se guardan respuestas correctas, y se devuelven copias.

## 12. Errores compartidos entre controllers y tools

- **Contexto:** controllers y tools traducían los mismos errores de las APIs por separado, y los textos habían divergido.
- **Decisión:** clasificar los errores en `app/services/errors.py`. El controller añade el código HTTP y la tool devuelve el mensaje dentro de `{"error": ...}`.
- **Alternativas descartadas:** que las tools importen los controllers, lo que rompe el orden de capas.
- **Consecuencias:** un único sitio para cambiar un mensaje. Un test comprueba que la tool y el controller devuelven el mismo texto. `services` no conoce HTTP.

## 13. `POST /chat` devuelve la conversación completa

- **Contexto:** la evaluación necesita, por cada pregunta, la respuesta, las tools con sus argumentos, el texto que devolvió cada tool y los tokens.
- **Decisión:** `POST /chat` devuelve el `ChatResponse` completo. Es el mismo resultado de `chat_service.ask` que usa la evaluación.
- **Alternativas descartadas:** un endpoint solo con la respuesta y otro de depuración para la evaluación, que habría que mantener en paralelo.
- **Consecuencias:** la respuesta pesa más, porque incluye los textos de las tools. Los datos son públicos y de libros.

## 14. Juez de la evaluación: un modelo distinto del que responde

- **Contexto:** las métricas de calidad necesitan un LLM que juzgue cada respuesta. Si juzga el mismo modelo que responde, puede favorecer sus propias respuestas.
- **Decisión:** el juez es un despliegue aparte de Foundry, indicado en `FOUNDRY_JUDGE_DEPLOYMENT`. Por defecto usa el mismo recurso que el agente, y no hace falta una clave de OpenAI. Las métricas sin juez llevan un modelo que falla si se le llama.
- **Alternativas descartadas:** el juez por defecto de DeepEval, que exige otra cuenta de OpenAI, y el mismo `gpt-4.1-mini` que responde.
- **Consecuencias:** un juez de razonamiento como `gpt-5-mini` gasta muchos tokens de salida. Los pasos de cada métrica del juez están en `eval/deepeval_metrics.py`, y cambiarlos cambia lo que se mide.

## 15. Interfaz con NiceGUI dentro de la misma FastAPI

- **Contexto:** el chat solo se podía probar con la terminal o con `POST /chat`. Hacía falta una interfaz que se desplegara en el mismo App Service F1, sin otro servicio ni otro lenguaje.
- **Decisión:** una página de NiceGUI montada con `ui.run_with(app, mount_path="/chat-ui")`, que llama a `chat_service.ask` en el mismo proceso.
- **Alternativas descartadas:** un frontend aparte en JavaScript (otro despliegue y otro stack) y llamar a `POST /chat` por HTTP desde la propia app (una vuelta de red sin ventaja).
- **Consecuencias:** hay una dependencia más (`nicegui`) y las sesiones siguen en memoria. La preferencia de tema usa una cookie firmada con `STORAGE_SECRET`, que conviene fijar en Azure.
