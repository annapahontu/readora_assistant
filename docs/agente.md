# Agente

El agente de Readora se construye en `app/agents/readora_agent.py` con Microsoft Agent Framework y el modelo `gpt-4.1-mini` de Azure AI Foundry. Recibe las cuatro tools de `READORA_TOOLS` y las instrucciones de `app/prompts/readora_system.md`. El resto de la aplicación lo usa solo a través de `chat_service.ask` (ver [arquitectura](arquitectura/arquitectura.md)).

## Opciones

| Opción | Valor | Dónde se configura | Para qué |
| --- | --- | --- | --- |
| Temperatura | 0.2 | `default_options["temperature"]` del `Agent` (`TEMPERATURE`) | Respuestas estables y pegadas a los datos, con poca creatividad. |
| Límite de tokens de respuesta | 500 | `default_options["max_tokens"]` (`MAX_RESPONSE_TOKENS`) | Respuestas cortas y coste controlado. Se aplica a cada llamada al modelo, no a la conversación entera. |
| Máximo de vueltas de tools | 5 | `client.function_invocation_configuration["max_iterations"]` (`MAX_TOOL_ROUNDS`) | Evitar bucles de llamadas. Por defecto el framework permite 40. |

La conexión usa `OpenAIChatCompletionClient` con `FOUNDRY_ENDPOINT`, `FOUNDRY_KEY` y `FOUNDRY_CHAT_DEPLOYMENT`. Si falta alguna, `create_client()` lanza `AgentConfigError` con un mensaje claro.

## Reglas de las instrucciones

Las instrucciones están en `app/prompts/readora_system.md`. Para cambiar el comportamiento del agente se edita ese archivo, no el código. Muchas reglas nacieron de fallos vistos en conversaciones reales.

### Idioma y tono

- **Responder en español, con los tropes y etiquetas en inglés y en cursiva** (*slow burn*). Los tropes se conocen por su nombre en inglés en la comunidad lectora.
- **Respuestas de 2 a 5 frases salvo que pidan más.** Mantiene las respuestas legibles y el coste bajo.

### Solo datos de las tools

- **Responder solo con lo que devuelven las tools y decir cuándo falta un dato.** Es la regla base: el modelo no debe completar con lo que "sabe" o supone.
- **No mencionar formato ni encuadernación (tapa dura, bolsillo, ebook) ni rellenar datos que falten.** El agente dijo una vez "400 páginas en su edición en tapa dura", cuando ese dato no venía en ninguna parte: Google Books no tenía páginas y el modelo rellenó el hueco. Además de esta regla, ahora la tool envía una sola cifra de páginas cuando solo la tiene una fuente.
- **Presentar la fecha como la de una edición concreta, no como el año original.** Google Books devuelve la fecha de la edición encontrada, que puede ser una reedición.
- **Si las páginas difieren, explicar que dependen de la edición y dar las dos cifras.**
- **Indicar que la nota, los lectores, los moods y los tags vienen de Hardcover.**
- **Al listar libros, enumerar solo los que devolvió la tool**, sin añadir "y otros títulos". El agente llegó a cerrar una lista con "otros títulos menos conocidos" que no venían en los datos.

### Identificar bien el libro

- **Nunca inventar ni reutilizar un `book_id`; si no lo tiene, llamar antes a `search_books`.** Al preguntar por *One Dark Window*, que había salido en `get_books_by_author` (que no da ids), el agente copió el id `uY3l0AEACAAJ` de los ejemplos de los docstrings y acabó hablando de *Anathema*. Además de la regla, se quitaron los ids reales de los ejemplos.
- **No hablar de un libro distinto al que pregunta el usuario.**
- **El autor es el que aparece en `authors`; la editorial no es el autor.** La edición española de *El caballero y la polilla* no tiene autor en Google Books, solo editorial, y el agente buscó libros de "Editorial Hidra". Ahora, además, la tool toma el autor de Hardcover si falta en Google Books.
- **Si la búsqueda devuelve libros realmente distintos, preguntar; si son ediciones del mismo libro, usar la primera.** Al principio preguntaba cuál de las cinco ediciones de *Anathema* quería el usuario. Los resultados se ordenan ahora por coincidencia con lo pedido.

### Usar solo las tools necesarias

- **Para extensión, género o tropes basta con `get_book_details`; `get_reviews` solo para opiniones** o para lo que solo saben los lectores (si engancha, si se lee rápido). Evita gastar tokens en reviews que no hacen falta.
- **Si los datos ya están en la conversación, no volver a llamar a la tool.** Con las sesiones, la ficha ya está en el historial. El modelo no siempre la cumple y a veces vuelve a pedir la ficha; está pendiente de medir en la evaluación del LLM.

### Sinopsis, tropes y tags

- **Si preguntan de qué trata, resumir la sinopsis; si no hay, decirlo.** Con *El caballero y la polilla* (sin sinopsis en Google Books), el agente describía el libro con moods y tags en vez de con la trama. Ahora la tool usa la sinopsis de Hardcover si falta y el agente la traduce al resumirla.
- **Qué es un trope y qué tags no lo son.** El agente presentaba *Plot driven* o *Strong Character Development* como tropes.
- **Separar los tropes de los tags de Hardcover de los deducidos de la sinopsis, y deducir solo lo que la sinopsis dice claramente.** El agente dedujo *friends to lovers* en *Anathema* sin base en la sinopsis. La regla incluye un ejemplo de deducción válida y otra inválida.
- **Ignorar los tags que aparecen junto a su contrario** (*Diverse Characters* y *Not Diverse Characters*). Son votos de usuarios, y el agente elegía uno al azar.

### Opiniones de lectores

- **Solo hablar de opiniones si ha llamado a `get_reviews`.** El agente decía "algunos lectores destacan..." basándose en los tags, sin haber leído ninguna review.
- **Parafrasear sin copiar frases y presentarlas como opiniones de algunos lectores.** Son pocas reviews y no representan a toda la comunidad.

### Avisos de contenido y spoilers

- **Mencionar los avisos de contenido con tacto y solo si se preguntan.** El agente los nombraba en preguntas como "¿Me pegaría si me gusta el romance?". Como la regla sola no bastaba, `get_book_details` solo los incluye si se piden con `include_content_warnings=true`: el modelo no puede mencionar lo que no recibe.
- **No hacer spoilers más allá de la sinopsis.**

### Recomendaciones

- **Nunca recomendar ni mencionar libros que no hayan salido de una tool.**
- **Ante recomendaciones generales, explicar que de momento no puede hacerlas y ofrecer libros de un autor que le guste.** Las recomendaciones con RAG son una fase futura. Antes de esta regla, el agente preguntaba por gustos como si pudiera recomendar.

## Cómo probarlo

Las dos formas usan el modelo real y **gastan tokens de Foundry**.

**Chat interactivo:**

```powershell
python -m scripts.chat
```

Todos los mensajes van a la misma sesión. Después de cada respuesta muestra las tools usadas y los tokens del mensaje y de la conversación. `/nueva` empieza otra conversación y `/salir` termina.

**Batería de preguntas:**

```powershell
python -m scripts.try_agent
```

Hace siete preguntas sueltas (si *Anathema* le pega a alguien a quien le gusta el romance, si es largo, sus tropes, qué dicen los lectores, otros libros de Keri Lake, un libro inexistente y una recomendación general) y una conversación de dos mensajes en la misma sesión. Imprime la respuesta, las tools en orden con sus argumentos y los tokens. Gasta unos 38.000 tokens por ejecución, así que no conviene ejecutarlo en bucle.

Las pruebas automáticas del agente usan un agente simulado y no gastan tokens (ver [pruebas](pruebas.md)).
