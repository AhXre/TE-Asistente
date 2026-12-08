"""Copia shared/design-tokens/tokens.json a la app Flutter (assets/).

Uso:  python tools/sync_tokens.py          # copia
      python tools/sync_tokens.py --check  # falla si estan desincronizados (CI)
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "shared" / "design-tokens" / "tokens.json"
DST = ROOT / "apps" / "assistant_app" / "assets" / "tokens.json"

if __name__ == "__main__":
    if "--check" in sys.argv:
        if SRC.read_bytes() != DST.read_bytes():
            sys.exit("tokens.json desincronizado: ejecuta python tools/sync_tokens.py")
        print("tokens sincronizados")
    else:
        DST.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(SRC, DST)
        print(f"copiado a {DST}")
