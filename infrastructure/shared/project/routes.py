"""Lower OpenAPI-style path parameters to the runtime's colon notation."""
import re


def runtime_route(path: str) -> str:
    return re.sub(r'\{([A-Za-z_][A-Za-z0-9_]*)\}', r':\1', path)
