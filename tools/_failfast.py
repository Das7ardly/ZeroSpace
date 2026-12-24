"""For the UI tests: an error inside a Qt callback, or two minutes without
an end, stops the test with a failure instead of leaving the window open."""
import faulthandler
import os
import sys
import traceback


def _stop(kind, value, tb):
    traceback.print_exception(kind, value, tb)
    sys.stderr.flush()
    os._exit(1)


def install():
    sys.excepthook = _stop
    faulthandler.dump_traceback_later(120, exit=True)
