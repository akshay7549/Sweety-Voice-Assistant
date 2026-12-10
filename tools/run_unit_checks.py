"""Run regression checks with periodic stack diagnostics instead of hanging silently."""
import faulthandler
from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'windows'))
faulthandler.dump_traceback_later(60,repeat=True)
try:
    result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.discover(str(ROOT/'windows/tests')))
finally:faulthandler.cancel_dump_traceback_later()
sys.exit(not result.wasSuccessful())
