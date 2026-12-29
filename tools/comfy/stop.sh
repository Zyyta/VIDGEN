#!/usr/bin/env bash
# Jumeau Linux de stop.ps1 : arrête le ComfyUI lancé par start.sh, et lui seul (la commande du PID est vérifiée avant).
ici="$(cd "$(dirname "$0")" && pwd)"
f="$ici/comfy.pid"
[ -f "$f" ] || { echo "Aucun ComfyUI lancé par start.sh"; exit 0; }
pid="$(head -n 1 "$f" | tr -dc 0-9)"
vivant() { [ -n "$pid" ] && [ -r "/proc/$pid/cmdline" ] && tr '\0' ' ' <"/proc/$pid/cmdline" | grep -qF "$ici/.venv/bin/python -u main.py"; }
if vivant; then                     # un numéro peut être réattribué à un autre programme ; un zombie a une ligne vide
    kill "$pid"
    for _ in $(seq 1 40); do vivant || break; sleep .25; done
    if vivant; then kill -9 "$pid"; sleep 1; fi
    if vivant; then echo "ComfyUI (PID $pid) refuse de s'arrêter"; exit 1; fi
    echo "ComfyUI arrêté (PID $pid)"
else
    echo "ComfyUI ne tournait plus (PID $pid)"
fi
rm -f "$f"
exit 0
