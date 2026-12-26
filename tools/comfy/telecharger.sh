#!/usr/bin/env bash
# Télécharge les modèles IA dans ComfyUI/models : reprenable, sans cache Hugging Face, taille et SHA256 vérifiés.
#   bash tools/comfy/telecharger.sh klein | wan | parole | tout        (parole = essai Wan S2V, pas dans « tout »)
# Licences lues sur les pages le 26 décembre 2026 : Apache 2.0 pour tous les dépôts.
set -u
M="$(cd "$(dirname "$0")" && pwd)/ComfyUI/models"
HF=https://huggingface.co
LIBRE=14                                      # Gio à laisser libres sur le disque, contrôlés toutes les deux minutes

prendre() {                                   # dossier  dépôt  chemin dans le dépôt  octets  sha256
    local f="$M/$1/$(basename "$3")" taille i
    mkdir -p "$M/$1"
    if [ -f "$f" ]; then echo "déjà là : $f"; return 0; fi
    for i in $(seq 1 200); do
        if [ "$(df -B1G --output=avail "$M" | tail -1)" -lt "$LIBRE" ]; then echo "ARRÊT : moins de $LIBRE Go libres, $f.part gardé"; return 1; fi
        taille=$(stat -c %s "$f.part" 2>/dev/null || echo 0)
        [ "$taille" -ge "$4" ] && break
        curl -sL --fail -C - --speed-limit 10000 --speed-time 60 --max-time 120 -o "$f.part" "$HF/$2/resolve/main/$3" || sleep 3
    done
    taille=$(stat -c %s "$f.part" 2>/dev/null || echo 0)
    [ "$taille" = "$4" ] || { echo "ÉCHEC taille $taille au lieu de $4 : $f.part"; return 1; }
    [ "$(sha256sum "$f.part" | cut -d' ' -f1 | tr -d '\\')" = "$5" ] || { echo "ÉCHEC sha256 : $f.part"; return 1; }
    mv "$f.part" "$f" && echo "OK $f ($4 octets, sha256 vérifié)"
}

klein() {
    prendre vae Comfy-Org/Flux-2-Klein-4B split_files/vae/flux2-vae.safetensors 336211292 868fe7b343cc8f3a19dbcfcafbc3d5f888802be3f89bd81b65b3621a066ce8f3 &
    prendre unet unsloth/FLUX.2-klein-4B-GGUF flux-2-klein-4b-Q5_K_M.gguf 3073368640 58c01c75fee2272eadb127f53e26dd05a5a8e7f812e37c36fa44603301f91e54 &
    prendre text_encoders Comfy-Org/Flux-2-Klein-4B split_files/text_encoders/qwen_3_4b_fp4_flux2.safetensors 3848213998 3eab03a77adb0ee5304a4e677d5c10ac22f9049c1d7c894adca4f8bb39206ca8 &
    wait
}
wan() {
    (prendre vae Comfy-Org/Wan-2.2 split_files/vae/wan_2.1_vae.safetensors 253815318 2fc39d31359a4b0a64f55876d8ff7fa8d780956ae2cb13463b0223e15148976b
     prendre loras lightx2v/Wan2.2-Distill-Loras wan2.2_i2v_A14b_high_noise_lora_rank64_lightx2v_4step_1022.safetensors 634645944 887c3bdeb74e83859c920438e16ca31f39ab18ce189abc5f0e36f8348c5bbb19
     prendre loras lightx2v/Wan2.2-Distill-Loras wan2.2_i2v_A14b_low_noise_lora_rank64_lightx2v_4step_1022.safetensors 739472104 8833bd4fd7c8eabebf0bc8ee5cfaf47f4f310ce116928a02c1adf8941dd4b0f1
     prendre text_encoders city96/umt5-xxl-encoder-gguf umt5-xxl-encoder-Q5_K_M.gguf 4145878880 eaea358bb438c5d211721a4feecc162000e3636e9cb96f51e216f1f44ebd12ce) &
    prendre unet QuantStack/Wan2.2-I2V-A14B-GGUF HighNoise/Wan2.2-I2V-A14B-HighNoise-Q3_K_S.gguf 6515012096 2708962c357537c9f517fa49edd8397f3024057b059c3e8df827c774271e1161 &
    prendre unet QuantStack/Wan2.2-I2V-A14B-GGUF LowNoise/Wan2.2-I2V-A14B-LowNoise-Q3_K_S.gguf 6515012096 3352289be6021c783df4716686fb3bb8ec09bf8e1230350145294c78d1ce55b0 &
    wait
}
parole() {
    prendre audio_encoders Comfy-Org/Wan-2.2 split_files/audio_encoders/wav2vec2_large_english_fp16.safetensors 630997322 f0017a43ea57ef6b3d4866be607844bbd8cada6d30966f7d70044ed0d63d3f9e
    prendre loras Comfy-Org/Wan-2.2 split_files/loras/wan2.2_t2v_lightx2v_4steps_lora_v1.1_high_noise.safetensors 1226977424 698321cb86bd30c4af06c9b84e656a1048c8cb54e06d50694536fb5de37fde41
    prendre unet QuantStack/Wan2.2-S2V-14B-GGUF Wan2.2-S2V-14B-Q2_K.gguf 9510925920 e9082bf672e73ceba7cadb4a206018e57dc6281b85f157a784583af02007f5ca
}
case "${1:-tout}" in klein) klein ;; wan) wan ;; parole) parole ;; tout) klein; wan ;; *) echo "klein | wan | parole | tout"; exit 2 ;; esac
