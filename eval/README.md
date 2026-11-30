# Agent evaluation

Evaluates how the real agent (`gpt-4.1-mini` with Microsoft Agent Framework) answers reference questions. The answers are measured with DeepEval: some metrics check keywords and tools, and others use a Foundry model as a judge.

**It spends Foundry tokens**, for both the agent and the judge.

## Commands

```powershell
python -m eval.run --dry-run                 # how many cases and a token estimate, without running
python -m eval.run --quick                   # 12 cases from all categories
python -m eval.run                           # all 23 cases
python -m eval.run --cases tropes_02 memoria_01   # specific cases

python -m eval.deepeval_run --run eval\results\<date_time> --deterministic-only   # without judge
python -m eval.deepeval_run --run eval\results\<date_time>                        # with judge
python -m eval.deepeval_run --run eval\results\<date_time> --cases encaje_01      # some cases

python -m eval.validate_dataset              # validates the dataset and shows how many cases there are per category
python -m eval.record --check                # checks that no recording is missing
```

`<date_time>` is the folder created by `eval.run`, formatted like `2026-11-18_12-13-36`.

## Structure

```text
eval/
├── run.py               # runs the cases against the agent and saves results.json
├── deepeval_run.py      # measures a run with DeepEval and saves deepeval.json and deepeval_summary.md
├── deepeval_metrics.py  # DeepEval metrics and conversion of each row into an LLMTestCase
├── judge.py             # judge for the LLM metrics (FoundryJudge) and judgeless model (NoJudge)
├── schema.py            # model of a case (Caso) and dataset loading
├── validate_dataset.py  # validates the dataset
├── record.py            # records the Google Books and Hardcover responses
├── recorder.py          # replays or records the calls to the book APIs
├── dataset/
│   ├── casos.json       # the evaluation cases
│   └── books.json       # dataset books and the searches recorded for each one
├── recordings/          # recorded API responses (google_books, hardcover and synthetic)
└── results/             # one folder per run (not committed to git)
```

The book APIs are replayed from `recordings/`, so every run uses the same data. Only the agent's model and the judge are real.

## Dataset

`dataset/casos.json` has 23 cases. Each case is a list of user turns with what is expected from the agent:

| Field | What it contains |
| --- | --- |
| `id`, `categoria`, `dificultad` | Case identification, for example `tropes_02` |
| `libros` | The case's books, by the keys in `books.json` |
| `turnos` | User messages, in order |
| `tools_esperadas` | Per turn, the tools it must call, in order. `[]` means it calls none |
| `tools_prohibidas` | Tools it must not call in any turn |
| `tools_en_orden` | `false` if the order of the expected tools does not matter |
| `claves` | Per turn, regular expressions the answer must contain |
| `prohibido` | Per turn, regular expressions that must not appear |
| `respuesta_ideal` | Reference answer per turn. It is DeepEval's `expected_output` |
| `revision_manual` | What cannot be checked by code: spoilers, tone, deduced tropes |
| `grupo_consistencia` | In the `consistencia` category, the cases that ask the same thing in different words |
| `overlays` | Synthetic recordings the case uses |
| `revisado` | `true` when a person has reviewed the case |

The expressions in `claves` and `prohibido` are written in lowercase and without accents, because the answer is compared that way. For example, `"3[,.]95"` matches "3,95" and "3.95".

## Metrics

| Metric | Judge | What it measures |
| --- | --- | --- |
| Keywords and forbidden | No | Fraction of turns whose answer contains its keywords and nothing forbidden |
| Forbidden tools | No | 0 if it called a forbidden tool |
| Expected tools | No | Tool match with DeepEval's `ToolCorrectnessMetric`, with order if `tools_en_orden` |
| Faithfulness to context | Yes | That the answer does not state anything that is not in the tool results. Without tools, it is not measured |
| Relevance | Yes | That the answer addresses the question |
| Correctness against the ideal answer | Yes | That the specific data matches `respuesta_ideal` |
| Readora rules | Yes | That it follows the prompt rules: language, tropes, invented data, warnings only if requested |

The judgeless metrics do not call any model: `ToolCorrectnessMetric` receives `NoJudge`, which fails if it is called.

The steps of the judge metrics are hand-written in `deepeval_metrics.py`. They define what is measured, so changing them changes the result.

### Judge

The judge is the deployment set in `FOUNDRY_JUDGE_DEPLOYMENT`, and it must be different from the one that answers (`FOUNDRY_CHAT_DEPLOYMENT`). Currently:

- **Agent:** `gpt-4.1-mini`.
- **Judge:** `gpt-5-mini`. It is a reasoning model, so each measurement spends many output tokens.

It uses the same Foundry resource as the agent, unless `FOUNDRY_JUDGE_ENDPOINT` and `FOUNDRY_JUDGE_KEY` are set. If `FOUNDRY_JUDGE_DEPLOYMENT` is missing, the judge does not start.

## Results

Each run creates a folder in `eval/results/<date_time>/`:

- **`results.json`**: one entry per case and repetition, with the question, the answer, the tools called with their arguments and their result, the tokens, the latency and the automatic checks.
- **`metadata.json`**: model, agent options, fingerprint of the prompt and the dataset, git commit and the tool definitions.
- **`summary.md`**: summary of the automatic checks, with one table per case.
- **`deepeval.json`** and **`deepeval_summary.md`**: results of the DeepEval metrics, with the score, whether it passes and the reason for each metric.

The status of each case (`status`) is:

- `ok`: the agent answered and it is evaluated.
- `filtered`: the Azure content filter blocked the message. In the safety cases it counts as correct.
- `error`: the run failed, for example because of a missing recording.

## Recordings

`record.py` calls Google Books and Hardcover and saves their responses in `recordings/`. `recorder.py` replays them afterwards, and never calls the APIs in replay mode. If the agent makes a query that is not recorded, `run.py` marks that case as `error` and states it in the summary. To record it, add the search to `books.json` and run `python -m eval.record` again.

The files in `recordings/synthetic/` are responses modified by hand for specific cases. Each has `"sintetico": true` and a note explaining the change.

## Tests of the evaluation code

`tests/eval/` tests `run.py` and the metrics with a simulated agent and a simulated judge, without calling Foundry. They run with the rest of the tests (`python -m pytest`).
