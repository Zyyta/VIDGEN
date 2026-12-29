#!/usr/bin/env bash
# Jumeau Linux de start.ps1 : lance ComfyUI en arrière-plan, sur 127.0.0.1 seulement, et attend qu'il réponde.
#   bash tools/comfy/start.sh        (VIDPIPE_COMFY_OPTIONS : options de plus pour main.py)
ici="$(cd "$(dirname "$0")" && pwd)"
port=8188
url="http://127.0.0.1:$port/api/system_stats"
python="$ici/.venv/bin/python"
[ -x "$python" ] || { echo "ComfyUI n'est pas installé : voir tools/comfy/VERSIONS.md"; exit 1; }
if curl -s -m 3 -o /dev/null "http://127.0.0.1:$port/"; then echo "Le port $port est déjà utilisé. Arrêter avec tools/comfy/stop.sh"; exit 1; fi
cd "$ici/ComfyUI" || exit 1
# setsid : ComfyUI survit au programme qui le lance, comme sous Windows ; vidpipe.gpu arrête ensuite un orphelin.
setsid "$python" -u main.py --listen 127.0.0.1 --port "$port" --disable-auto-launch --offline ${VIDPIPE_COMFY_OPTIONS:-} \
    >"$ici/comfy.out.log" 2>"$ici/comfy.err.log" </dev/null &
pid=$!
echo "$pid" >"$ici/comfy.pid"
for _ in $(seq 1 240); do
    if ! kill -0 "$pid" 2>/dev/null; then
        rm -f "$ici/comfy.pid"
        echo "ComfyUI s'est arrêté au démarrage. Fin du journal :"; tail -n 25 "$ici/comfy.err.log"
        exit 1
    fi
    if curl -sf -m 3 -o /dev/null "$url"; then echo "ComfyUI prêt sur http://127.0.0.1:$port (PID $pid)"; exit 0; fi
    sleep 1
done
echo "ComfyUI ne répond pas après 240 s (PID $pid). Journal : tools/comfy/comfy.err.log"
exit 1
