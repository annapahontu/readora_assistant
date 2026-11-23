import os

# DeepEval envía telemetría anónima por defecto. Es un proyecto interno: la desactivamos antes de importarlo.
os.environ.setdefault("DEEPEVAL_TELEMETRY_OPT_OUT", "1")
