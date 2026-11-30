import os

# DeepEval sends anonymous telemetry by default. This is an internal project: we disable it before importing it.
os.environ.setdefault("DEEPEVAL_TELEMETRY_OPT_OUT", "1")
