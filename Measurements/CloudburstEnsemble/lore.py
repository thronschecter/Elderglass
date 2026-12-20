"""Laedt Werkzeuge aus ../LoreP2, die hier unveraendert gebraucht werden.

Deren `import stimulus` findet dabei das Testsignal dieses Ordners, weil er
vorne im Suchpfad steht.
"""
import importlib.util
import sys
from pathlib import Path

HERE = Path(__file__).parent
LORE = HERE.parent / "LoreP2"
sys.path.insert(0, str(HERE))
sys.path.append(str(LORE))  # fuer `from analyze import ...` in record.py


def load(name):
    spec = importlib.util.spec_from_file_location(f"lore_{name}", LORE / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
