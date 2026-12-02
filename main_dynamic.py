"""
Backward-compatible entry shim for Ha-Gemi Unified Edition.
Launching main_dynamic.py delegates directly to main.py (unified entrypoint).
"""

import sys
from main import main

if __name__ == "__main__":
    if "--mode" not in sys.argv:
        sys.argv.extend(["--mode", "dynamic"])
    main()
