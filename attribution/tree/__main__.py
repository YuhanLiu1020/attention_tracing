"""V4 defaults to JSON-only cleaning. No implicit historical inference."""
from .increment import main

main(require_batch=False)
