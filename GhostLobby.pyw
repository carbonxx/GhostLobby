"""Start GhostLobby. Double-click this file (Python 3.10+ for Windows is necessary)."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from ghostlobby.app import main  # noqa: E402

if __name__ == "__main__":
    main()
