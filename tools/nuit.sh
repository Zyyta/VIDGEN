#!/bin/bash
# File d'attente de la nuit : bash tools/nuit.sh video1 video2 ...   (une panne n'arrête pas la suite ; un 2e essai reprend le rendu)
cd "$(dirname "$0")/.."
run(){ uv run python -X utf8 -m vidpipe.film "scripts/$1.yaml" "${@:2}" >> "out/$1.log" 2>&1; }
first=$1; run "$first" || run "$first"; echo "$(date +%H:%M) fin $first"
for v in "${@:2}"; do run "$v" --audio || run "$v" --audio; done; echo "$(date +%H:%M) voix prêtes"
for v in "${@:2}"; do run "$v" || run "$v"; echo "$(date +%H:%M) fin $v"; done
