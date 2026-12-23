import os

from assistant.cli import main

# os._exit: see `_close` in cli.py
raise SystemExit(main(exit_now=os._exit))
