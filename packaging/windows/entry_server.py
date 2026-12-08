"""PyInstaller entry point for signmaster.exe (the server and its command-line tools)."""
import multiprocessing
import sys

from signmaster.cli import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(main())
