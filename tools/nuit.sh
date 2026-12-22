#!/bin/bash
# File d'attente de la nuit : bash tools/nuit.sh [--refaire] video1 video2 ...
# Une panne n'arrête pas la suite ; un 2e essai reprend le rendu (sauf code 2 : une décision est à prendre).
# Renvoie 1 si au moins une vidéo a échoué. Détails : out/<video>.log
cd "$(dirname "$0")/.."
opts=(); videos=(); for a in "$@"; do case "$a" in --*) opts+=("$a");; *) videos+=("$a");; esac; done
[ ${#videos[@]} -gt 0 ] || { echo "usage : bash tools/nuit.sh [--refaire] video1 video2 ..."; exit 2; }
run(){ uv run python -X utf8 -m vidpipe.film "scripts/$1.yaml" "${@:2}" >> "out/$1.log" 2>&1; }
# le 2e essai se fait sans les options : --refaire recommencerait tout au lieu de reprendre
twice(){ local v=$1 rc; shift; run "$v" "$@"; rc=$?; if [ $rc -eq 1 ]; then local again=(); for a in "$@"; do [ "$a" = --refaire ] || again+=("$a"); done; run "$v" "${again[@]}"; rc=$?; fi; return $rc; }
say(){ local rc=$1; shift; if [ $rc -eq 0 ]; then echo "$(date +%H:%M) OK     $*"; else bad=1; echo "$(date +%H:%M) ECHEC  $* (code $rc, voir out/$1.log)"; fi; }
bad=0
render(){ twice "$1" "${opts[@]}"; say $? "$1"; }
render "${videos[0]}"
for v in "${videos[@]:1}"; do twice "$v" --audio; rc=$?; [ $rc -eq 0 ] || say $rc "$v" voix; done; [ ${#videos[@]} -eq 1 ] || echo "$(date +%H:%M) voix préparées"
for v in "${videos[@]:1}"; do render "$v"; done
exit $bad
