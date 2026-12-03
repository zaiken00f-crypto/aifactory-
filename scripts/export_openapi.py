"""Write the API's OpenAPI document to stdout or a file. Used to generate TypeScript types."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from clipforge_api.main import app


def main() -> None:
    document = json.dumps(app.openapi(), indent=2, sort_keys=True) + "\n"
    if len(sys.argv) > 1:
        Path(sys.argv[1]).write_text(document)
    else:
        sys.stdout.write(document)


if __name__ == "__main__":
    main()
