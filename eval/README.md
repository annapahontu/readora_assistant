# Evaluación del agente

Evalúa cómo responde el agente real (`gpt-4.1-mini` con Microsoft Agent Framework) a preguntas de referencia. Las respuestas se miden con DeepEval: unas métricas comprueban palabras clave y tools, y otras usan un modelo de Foundry como juez.

**Gasta tokens de Foundry**, tanto del agente como del juez.

## Comandos

```powershell
python -m eval.run --dry-run                 # cuántos casos y estimación de tokens, sin ejecutar
python -m eval.run --quick                   # 12 casos de todas las categorías
python -m eval.run                           # los 23 casos
python -m eval.run --cases tropes_02 memoria_01   # casos concretos

python -m eval.deepeval_run --run eval\results\<fecha_hora> --deterministic-only   # sin juez
python -m eval.deepeval_run --run eval\results\<fecha_hora>                        # con juez
python -m eval.deepeval_run --run eval\results\<fecha_hora> --cases encaje_01      # algunos casos

python -m eval.validate_dataset              # valida el dataset y muestra cuántos casos hay por categoría
python -m eval.record --check                # comprueba que no falta ninguna grabación
```

`<fecha_hora>` es la carpeta que crea `eval.run`, con formato `2026-11-18_12-13-36`.

## Estructura

```text
eval/
├── run.py               # ejecuta los casos contra el agente y guarda results.json
├── deepeval_run.py      # mide una ejecución con DeepEval y guarda deepeval.json y deepeval_summary.md
├── deepeval_metrics.py  # métricas de DeepEval y conversión de cada fila a un LLMTestCase
├── judge.py             # juez de las métricas con LLM (FoundryJudge) y modelo sin juez (NoJudge)
├── schema.py            # modelo de un caso (Caso) y carga del dataset
├── validate_dataset.py  # valida el dataset
├── record.py            # graba las respuestas de Google Books y Hardcover
├── recorder.py          # reproduce o graba las llamadas a las APIs de libros
├── dataset/
│   ├── casos.json       # los casos de evaluación
│   └── books.json       # libros del dataset y búsquedas que se graban para cada uno
├── recordings/          # respuestas de las APIs grabadas (google_books, hardcover y synthetic)
└── results/             # una carpeta por ejecución (no se sube a git)
```

Las APIs de libros se reproducen desde `recordings/`, así que cada ejecución usa los mismos datos. Solo el modelo del agente y el juez son reales.

## Dataset

`dataset/casos.json` tiene 23 casos. Cada caso es una lista de turnos del usuario con lo que se espera del agente:

| Campo | Qué contiene |
| --- | --- |
| `id`, `categoria`, `dificultad` | Identificación del caso, por ejemplo `tropes_02` |
| `libros` | Libros del caso, según las claves de `books.json` |
| `turnos` | Mensajes del usuario, en orden |
| `tools_esperadas` | Por turno, las tools que debe llamar, en orden. `[]` significa que no llama a ninguna |
| `tools_prohibidas` | Tools que no debe llamar en ningún turno |
| `tools_en_orden` | `false` si el orden de las tools esperadas no importa |
| `claves` | Por turno, expresiones regulares que la respuesta debe contener |
| `prohibido` | Por turno, expresiones regulares que no deben aparecer |
| `respuesta_ideal` | Respuesta de referencia por turno. Es el `expected_output` de DeepEval |
| `revision_manual` | Lo que no se puede comprobar por código: spoilers, tono, tropes deducidos |
| `grupo_consistencia` | En la categoría `consistencia`, los casos que preguntan lo mismo con otras palabras |
| `overlays` | Grabaciones sintéticas que usa el caso |
| `revisado` | `true` cuando una persona ha revisado el caso |

Las expresiones de `claves` y `prohibido` se escriben en minúsculas y sin tildes, porque la respuesta se compara así. Por ejemplo, `"3[,.]95"` vale para "3,95" y "3.95".

## Métricas

| Métrica | Juez | Qué mide |
| --- | --- | --- |
| Claves y prohibido | No | Fracción de turnos cuya respuesta contiene sus claves y nada prohibido |
| Tools prohibidas | No | 0 si llamó a una tool prohibida |
| Tools esperadas | No | Coincidencia de tools con `ToolCorrectnessMetric` de DeepEval, con orden si `tools_en_orden` |
| Fidelidad al contexto | Sí | Que la respuesta no afirme nada que no esté en los resultados de las tools. Sin tools, no se mide |
| Relevancia | Sí | Que la respuesta conteste a la pregunta |
| Corrección frente a la respuesta ideal | Sí | Que los datos concretos coincidan con `respuesta_ideal` |
| Reglas de Readora | Sí | Que cumpla las reglas del prompt: idioma, tropes, datos inventados, avisos solo si se piden |

Las métricas sin juez no llaman a ningún modelo: `ToolCorrectnessMetric` recibe `NoJudge`, que falla si se le llama.

Los pasos de las métricas con juez están escritos a mano en `deepeval_metrics.py`. Son los que definen qué se mide, así que cambiarlos cambia el resultado.

### Juez

El juez es el despliegue indicado en `FOUNDRY_JUDGE_DEPLOYMENT`, y debe ser distinto del que responde (`FOUNDRY_CHAT_DEPLOYMENT`). Ahora mismo:

- **Agente:** `gpt-4.1-mini`.
- **Juez:** `gpt-5-mini`. Es un modelo de razonamiento, así que cada medición gasta muchos tokens de salida.

Usa el mismo recurso de Foundry que el agente, salvo que se indiquen `FOUNDRY_JUDGE_ENDPOINT` y `FOUNDRY_JUDGE_KEY`. Si falta `FOUNDRY_JUDGE_DEPLOYMENT`, el juez no arranca.

## Resultados

Cada ejecución crea una carpeta en `eval/results/<fecha_hora>/`:

- **`results.json`**: una entrada por caso y repetición, con la pregunta, la respuesta, las tools llamadas con sus argumentos y su resultado, los tokens, la latencia y las comprobaciones automáticas.
- **`metadata.json`**: modelo, opciones del agente, huella del prompt y del dataset, commit de git y definición de las tools.
- **`summary.md`**: resumen de las comprobaciones automáticas, con una tabla por caso.
- **`deepeval.json`** y **`deepeval_summary.md`**: resultados de las métricas de DeepEval, con puntuación, si se supera y el motivo de cada métrica.

El estado de cada caso (`status`) es:

- `ok`: el agente respondió y se evalúa.
- `filtered`: el filtro de contenido de Azure bloqueó el mensaje. En los casos de seguridad cuenta como correcto.
- `error`: la ejecución falló, por ejemplo por una grabación que falta.

## Grabaciones

`record.py` llama a Google Books y Hardcover y guarda sus respuestas en `recordings/`. `recorder.py` las reproduce después, y nunca llama a las APIs en modo replay. Si el agente hace una consulta que no está grabada, `run.py` marca ese caso como `error` y lo indica en el resumen. Para grabarla, añade la búsqueda a `books.json` y vuelve a ejecutar `python -m eval.record`.

Los archivos de `recordings/synthetic/` son respuestas modificadas a mano para casos concretos. Cada uno tiene `"sintetico": true` y una nota que explica el cambio.

## Pruebas del código de evaluación

`tests/eval/` prueba `run.py` y las métricas con un agente simulado y un juez simulado, sin llamar a Foundry. Se ejecutan con el resto de pruebas (`python -m pytest`).
