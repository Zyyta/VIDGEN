#!/bin/bash
# Après la vidéo 6 : termine la 3, puis refait la 1 avec toutes les améliorations de la nuit
cd "$(dirname "$0")/.."; until grep -q "fin cerveau" out/nuit2.log; do sleep 20; done; exec bash tools/nuit.sh "$@"
