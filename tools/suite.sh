#!/bin/bash
# Attend la fin de nuit.sh puis enchaîne : bash tools/suite.sh cerveau
cd "$(dirname "$0")/.."; until grep -q "fin banane" out/nuit.log; do sleep 20; done; exec bash tools/nuit.sh "$@"
