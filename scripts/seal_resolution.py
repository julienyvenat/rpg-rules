"""Scelle un nouveau paquet de résolution : calcule son sha256. Un paquet publié n'est jamais réécrit."""
import json
import sys
from pathlib import Path

from rpg_rules.engine.package import content_hash

path = Path(sys.argv[1])
package = json.loads(path.read_text(encoding="utf-8"))
if package.get("sha256"):
    sys.exit("Paquet déjà scellé : publier une nouvelle version au lieu de le modifier")
package["sha256"] = content_hash(package)
path.write_text(json.dumps(package, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
print(package["version"], package["sha256"])
