"""Valheim (Unity 6, Mono) as the source game for the Valheim imports: the owner's Steam install, read at build
time only (never copied into the mod or committed). Outputs go to extracted/valheim/ (gitignored).

    from vh_env import VH, OUT, ROOT
    VH.bundles   - StreamingAssets/SoftRef/Bundles (the asset bundles the game loads by asset path)
    VH.managed   - valheim_Data/Managed (assembly_valheim.dll: the game code - MonsterAI, Humanoid, Attack ...)
    VH.index()   - {asset path: bundle file} (tools/valheim/vh_index.py builds extracted/valheim/bundle_index.json)
"""
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "extracted/valheim"


class Valheim:
    def __init__(self):
        steam = Path(os.environ.get("VALHEIM_DIR", r"C:\Program Files (x86)\Steam\steamapps\common\Valheim"))
        self.root = steam
        self.data = steam / "valheim_Data"
        self.bundles = self.data / "StreamingAssets/SoftRef/Bundles"
        self.managed = self.data / "Managed"
        self._index = None

    def index(self):
        if self._index is None:
            path = OUT / "bundle_index.json"
            if not path.exists():
                raise SystemExit("run tools/valheim/vh_index.py first")
            self._index = json.loads(path.read_text())
        return self._index

    def bundle_of(self, asset_path):
        return self.bundles / self.index()[asset_path]


VH = Valheim()
