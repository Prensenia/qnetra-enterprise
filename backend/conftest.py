import sys
from pathlib import Path

# Tests import `app.*` from the backend directory, without installing a package.
BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
