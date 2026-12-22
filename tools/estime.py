"""Estime la durée d'un scénario avant synthèse (calé sur foret.yaml : 60,3 s)."""
import sys, yaml
from pathlib import Path
for p in sys.argv[1:]:
    s = yaml.safe_load(Path(p).read_text(encoding="utf-8")); n = k = 0; pad = 0
    for h in s["shots"]:
        pad += h.get("pad_before", .15) + h.get("pad_after", .25)
        for l in h["lines"]: n += len(l["text"]); k += 1
    print(f"{p:28s} {len(s['shots'])} plans {k} répliques {n} caractères  ~{n * .0625 + k * .15 + pad:.0f} s")
