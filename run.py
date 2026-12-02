"""PyInstaller 入口（避免包内 __main__ 的相对导入问题）。"""

import sys

from sounddeck.app import main

if __name__ == "__main__":
    sys.exit(main())
