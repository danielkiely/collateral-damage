import os
import sys

# core/ modules use flat imports (they are run as `python core/<module>.py`).
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "core"))
