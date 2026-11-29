"""Write the OpenAPI schema to a file without running the server.

Usage (from backend/): uv run python -m scripts.export_openapi ../frontend/openapi.json
The frontend generates its typed API client from this file (`npm run gen:api`).
"""

import json
import sys
from pathlib import Path

from app.main import app


def main() -> None:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "openapi.json")
    out.write_text(json.dumps(app.openapi(), indent=2) + "\n")
    print(f"Wrote {out}")


if __name__ == "__main__":
    main()
