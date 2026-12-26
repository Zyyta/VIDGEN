# PLAN: local AI "game cutscene" videos for VIDGEN (`vidpipe`)

> **For the coding agent.** Read this whole file before writing code, then `README.md`, `CONTRACTS.md` and `lecons.md` in the repo.
> Work phase by phase. **Do not start a phase until the previous gate is passed.**
> Phases 0 to 3 are tests. Phase 4 onwards is the real build, and it may never happen if the tests fail.

---

## 0. Rules for the agent

1. **Work on a branch** `cutscene-ia`. Never break the existing `2d` and `3d` styles: `uv run pytest` must stay green after every task.
2. **Stop at every `HUMAN GATE`.** Show the files, ask for the scores, and wait. You cannot judge visual or voice quality for the user.
3. **Never invent a node name, model filename or flag.** ComfyUI changes often. Get node names from `GET /object_info`, and filenames from the model page. If something here no longer exists, say so and propose the nearest equivalent.
4. **Ask before each large download.** State the file, source and size. Check free disk space first.
5. **Measure, don't assume.** Every timing in this file comes from someone else's machine. Record ours in `out/_ia_bench/bench.jsonl`.
6. **One GPU job at a time.** Never run ComfyUI sampling, Qwen TTS or Blender together.
7. **Never auto-delete generated takes.** They cost hours. See trap T1 in section 9.
8. **Follow the repo style:** French comments and messages, `pathlib`, stdlib where possible, paths relative to the root.
9. **Original content only:** no real people, existing game characters, logos, or voices cloned without permission.
10. **Report at the end of each phase:** what works, measured numbers, what failed, and the decision needed.

---

## 1. Goal

Produce ~60 s comedy videos that look like **early-2000s console game cutscenes**: several characters talking to each other, fast cuts, yellow subtitles. Everything runs locally and free. Long render times are acceptable.

### Measured on the reference video

| Property | Reference | Our target |
|---|---|---|
| Length | 61 s + TikTok outro | 61 to 70 s |
| Picture | square, 576×576 file, 24 fps | square 1080×1080 upscaled from 480×480, 24 fps |
| Shots | about 44, average 1.4 s, longest about 4 s | 30 to 45 shots, 1 to 4 s |
| Cast | 3 characters, 1 main set | same |
| Dialogue | 1 to 8 words per line, English | same |
| Subtitles | whole line, yellow, black outline, bottom | same |
| Look | low-poly faces, flat painted textures, polygon hair, sunset light | same family, **original designs** |
| Loudness | about -13 LUFS | existing mixer (-14 LUFS) |

The audio of the reference has **not** been analysed. The user must describe the voices they want (HUMAN GATE 2).

### Why this can work on a small GPU
Shots are very short, the resolution is low, and stiff acting is part of the style.

### Known hard parts
Hands holding objects, three characters in one frame, lip-sync, and keeping faces identical.

---

## 2. Decisions

| # | Topic | Default | Who decides |
|---|---|---|---|
| D1 | Spoken language | English, like the reference. The repo is French-only today | User, before Phase 2 |
| D2 | Format | Square 1:1. Vertical 9:16 needs about 1.7× more pixels per shot | User, at GATE 3 |
| D3 | Where to render | Local PC. Use a remote GPU only if Phase 1 fails | User, at GATE 1 |
| D4 | Lip-sync method | Decided by test 2.5 | User, at GATE 3 |
| D5 | Monetisation | Assume yes, so **commercial-friendly licences only** | User |

---

## 3. Hardware: check this first

**There is a conflict.** The user says RTX **5050**. `rapport.md` and `README.md` record a measured **RTX 4050 Laptop, 6 GB**, with 16 GB of RAM. Task 0.1 settles it. Do not trust either.

| Profile | VRAM | Wan I2V weights (each of 2 files) | Size | Resolution |
|---|---|---|---|---|
| `p8` | 8 GB | `Q4_K_M` | 9.65 GB | 480×480 |
| `p8_light` | 8 GB, 16 GB RAM | `Q3_K_S` | 6.52 GB | 480×480 |
| `p6` | 6 GB | `Q3_K_S`, then `Q2_K` | 6.52 / 5.3 GB | 480×480, then 416×416 |

**System RAM is the second bottleneck.** Published 8 GB tests used 32 GB of RAM. With 16 GB:
- start with `p8_light` or `p6`, not `Q4_K_M`;
- set a Windows page file of about 48 GB on an SSD (the user does this);
- close the browser and games during renders;
- recommend a 32 GB upgrade if GATE 1 shows heavy swapping.

**Free disk:** 80 GB minimum on an SSD.

---

## 4. Technical choices

| Job | Choice | Licence | Notes |
|---|---|---|---|
| Engine | ComfyUI, driven through its HTTP API | GPL-3.0 | Separate process, never imported in `vidpipe` |
| Still images | FLUX.2 Klein **4B** distilled, 4 steps, GGUF | Apache 2.0 | Accepts several reference images |
| Silent motion | Wan 2.2 **I2V A14B** GGUF + LightX2V 4-step LoRAs | Apache 2.0 | Outputs 16 fps |
| Talking shots | Test 3 methods (task 2.5) | check each | Biggest unknown |
| Voices | **Qwen3-TTS, already in the repo** | Apache 2.0 | Needs a language parameter |
| Subtitles, mixing, encoding | existing `subs_ass.py`, `mix.py`, `assemble.py` | – | New subtitle style only |
| Upscale and 24 fps | Lanczos + `minterpolate` first, then compare RIFE / an upscaler | check | Only if clearly better |

### Do not use
- **Wan 2.2 5B as the main model.** It is the usual advice for 8 GB, but a published RTX 4060 8 GB test got distorted shapes and little motion in three attempts, while the 14B 4-step model worked. Keep 5B as a last resort.
- **FLUX.2 Klein 9B.** Its licence is non-commercial.
- **Any LoRA or checkpoint without a clear licence**, or trained on a named game or artist.

### Files to download (verify names and sizes first)

| File | Folder in ComfyUI | Source |
|---|---|---|
| `flux-2-klein-4b-Q8_0.gguf` (4.3 GB) or `Q5_K_M` (3.07 GB) | `models/unet` | `unsloth/FLUX.2-klein-4B-GGUF` |
| `qwen_3_4b.safetensors` (look for a quantised version if RAM is short) | `models/text_encoders` | `Comfy-Org/flux2-klein-4B` |
| `flux2-vae.safetensors` | `models/vae` | `Comfy-Org/flux2-dev` |
| `Wan2.2-I2V-A14B-HighNoise-<Q>.gguf` | `models/unet` | `QuantStack/Wan2.2-I2V-A14B-GGUF` |
| `Wan2.2-I2V-A14B-LowNoise-<Q>.gguf`, **same `<Q>`** | `models/unet` | same |
| `wan2.2_i2v_A14b_high_noise_lora_rank64_lightx2v_4step_*.safetensors` | `models/loras` | `lightx2v/Wan2.2-Distill-Loras` |
| `wan2.2_i2v_A14b_low_noise_lora_rank64_lightx2v_4step_*.safetensors` | `models/loras` | same |
| `umt5_xxl_fp8_e4m3fn_scaled.safetensors` (6.3 GB) | `models/text_encoders` | `Comfy-Org/Wan_2.1_ComfyUI_repackaged` |
| `wan_2.1_vae.safetensors` (**not** the 2.2 VAE, which is for 5B) | `models/vae` | `Comfy-Org/Wan_2.2_ComfyUI_Repackaged` |
| *Task 2.5 only:* `Wan2.2-S2V-14B-Q3_K_S.gguf` (10.7 GB) or `Q2_K` (9.51 GB) | `models/unet` | `QuantStack/Wan2.2-S2V-14B-GGUF` |
| *Task 2.5 only:* `wav2vec2_large_english_fp16.safetensors` | `models/audio_encoders` | `Comfy-Org/Wan_2.2_ComfyUI_Repackaged` |

GGUF files need a GGUF loader node (for example the `ComfyUI-GGUF` extension). Pin the commit of ComfyUI and of every extension in `tools/comfy/VERSIONS.md`.

### Starting settings for Wan I2V
480×480, 33 frames for tests, 4 steps total (2 high-noise + 2 low-noise), CFG 1.0, Euler, `simple` scheduler, LoRA strength 1.0 on both models. Frame count must be `4k + 1`. Never exceed 81 frames.

---

## 5. Original cast, set and prompts for the tests

Do not copy the reference characters. Use these.

**STYLE** (append to every image prompt):
> in-engine cutscene from an early-2000s console action game, real-time 3D render, low-poly sculpted faces with visible facets, hand-painted diffuse textures, hair made of flat polygon strips, stiff cloth, simple baked shadows, soft bloom, warm evening light, slightly low-resolution textures, no text, no logo

| ID | Description to paste in prompts | Voice direction (Qwen VoiceDesign) |
|---|---|---|
| `marlo` | huge broad-shouldered man, 45, shaved head, thick grey beard, burgundy velvet tracksuit, large gold ring with a green stone | very deep, slow, overconfident, gravelly |
| `iris` | tall woman, 35, sharp black bob haircut, silver trench coat, red gloves, small round earrings | cool, dry, amused, precise |
| `quill` | thin elderly waiter, 70, pointed white moustache, midnight-blue waistcoat, white shirt, silver tray | old, polite, very calm, slightly nasal |

**Set `restaurant`:** luxury rooftop restaurant at sunset, round tables with white tablecloths, tall glass walls, city skyline, brass lamps, two small olive trees.

**Motion prompt pattern:** one action, one camera instruction, one constraint. Keep it short, because 4-step models ignore long motion prompts.
> `The man slowly pulls the ring off his finger. Static camera. Stiff video game animation.`

---

## 6. Phase 0: environment (no image generation yet)

| Task | Do | Done when |
|---|---|---|
| **0.1** | Print GPU name, total VRAM, driver, RAM, page file, free disk (`nvidia-smi`, PowerShell). Choose the profile | The real GPU is written in `out/_ia_bench/machine.json` |
| **0.2** | Install ComfyUI **outside** the `uv` environment, in `tools/comfy/`. Add this folder to `.gitignore` | `GET http://127.0.0.1:8188/system_stats` sees the NVIDIA card |
| **0.3** | Write `tools/comfy/start.ps1` and `stop.ps1`. Begin with `--lowvram`, bound to `127.0.0.1` only | The server starts and stops cleanly |
| **0.4** | Download the Phase 1 models only (Klein, Wan I2V, LoRAs, encoders, VAEs) after approval | Sizes match the model pages |
| **0.5** | Write a minimal client `vidpipe/comfy.py` (section 8.2) | It runs a trivial workflow and gets the image back |

---

## 7. The tests (do these before building anything)

Put everything in `out/_ia_bench/<test>/`. For each generation, log: model, quant, resolution, frames, steps, seed, cold or warm, seconds, peak VRAM, peak RAM, and prompt.

### Phase 1: can this machine do it?

**Test 1.1, smoke test.** Generate one Klein image at 1024×1024, then animate it with Wan at 480×480, 33 frames. Run it twice, to get cold and warm times.

**Test 1.2, look.** Generate 12 stills with the STYLE text: 3 per character, plus 3 of the empty set. Make one contact sheet (`film.contact_sheet` already exists).

**Test 1.3, endurance.** Queue 6 clips of 33 frames in a row. Watch for memory growth, crashes and overheating (laptop: plugged in).

**Published timings for comparison only:** 480×480, 81 frames, 6 steps took about 181 s warm on an 8 GB laptop GPU. A different distilled 14B model took 111 s for 33 frames on an RTX 4060 with 32 GB of RAM.

> ### HUMAN GATE 1
> **Pass if all are true:**
> - 6 clips out of 6 finish without a crash;
> - one warm 33-frame clip takes **10 minutes or less**;
> - the user scores the look **4/5 or more**.
>
> **If it fails:**
> - memory crash: lower quant (`Q3_K_S`, then `Q2_K`), then 416×416, then try the remote option (section 11);
> - too slow: check swapping first, more RAM may fix it;
> - wrong look: rewrite STYLE (up to 5 versions), then consider a style LoRA (section 12).

### Phase 2: can it do the three hard shots?

**Task 2.1, character sheets.** For each character: one neutral front view on a grey background, then 3/4 left, 3/4 right, full body and two expressions, made with Klein editing **from the approved front view**. The user approves each front view first. Save in `assets/ia/cast/<id>/`.

**Task 2.2, set plates.** Make 4 empty camera angles of `restaurant` (wide, table, window side, reverse). Save in `assets/ia/sets/restaurant/`.

**Task 2.3, consistency test.** Make 12 new stills with references: 3 characters × 4 framings. The user counts how many are recognisably the same person. **Target: 10 of 12.**

**Task 2.4, the three test shots.** Three takes each (different seeds), 480×480.

| Shot | Still image | Motion | Frames | What it tests |
|---|---|---|---|---|
| **A. Talking close-up** | `marlo` close-up at the table, mouth closed | speaks the line "Bring me the most expensive thing." | 49 | mouth, face stability |
| **B. Hands and object** | `marlo` medium shot, both hands visible | pulls the ring off his finger and holds it up | 65 | fingers, object permanence |
| **C. Three characters** | `marlo` and `iris` seated, `quill` standing with a tray | `quill` leans in, the two others look at him | 49 | identity with 3 people |

For shot C, don't ask for three people at once. Start from the set plate, add one character per edit, and approve each step. If the workflow accepts only two images, use the current picture plus one character sheet.

**Task 2.5, lip-sync comparison.** Use shot A and one voice line from task 2.6. Same image, same audio, three methods:

| Method | How | Expected |
|---|---|---|
| **M1 "game talk"** | Wan I2V with the prompt "he is speaking", no audio input, audio added on top | Cheapest. Mouth not in sync, but may be enough for 1 to 2 s lines |
| **M2 Wan 2.2 S2V** | image + audio, native ComfyUI nodes, chunk length 77 (4.8 s at 16 fps) | Real sync, slow, may not fit in memory |
| **M3 mouth-only pass** | M1 clip, then a separate lip-sync model on the face. Propose one whose code **and** weights allow commercial use and that fits in memory | Middle ground. May blur the face |

Also try M1 on **shot C size** faces: sync barely matters when faces are small.

**Task 2.6, voices.** Create 3 candidates per character with the existing VoiceDesign worker (`tools/qwen/worker.py design`), using a short line, a long line and an angry line. The user picks one each. Then clone the chosen voice for all other lines.

> ### HUMAN GATE 2: voices
> The user listens and picks. **Pass:** each chosen voice scores 4/5 or more. The user should compare with the reference video, since nobody has analysed its audio.
> **If it fails:** new voice descriptions, then test Chatterbox (MIT; its output carries an inaudible watermark). Use reference recordings only with the speaker's permission.

> ### HUMAN GATE 3: the three shots
> The user scores the **best take** of each shot from 1 to 5 on: style, same character, natural motion, no visible defects, mouth (A only).
>
> | Result | Decision |
> |---|---|
> | A, B and C average 3.5 or more, nothing below 3 | Go to Phase 3 |
> | Only **B** fails | Continue, but ban complex hand actions: cut to an object close-up instead |
> | Only **C** fails | Continue, but limit shots to 2 visible faces. Show the third from behind |
> | Only **A** fails | Continue with M1 plus wider framings, reaction shots and speaker-off-screen lines |
> | Two or more fail | **Stop.** Try the remote option once (bigger quant, 20 steps). If still bad, go to plan B (section 13) |

### Phase 3: a 15-second mini-film

This is the real test. Edit it **by hand with a throwaway script** in `tools/essai_ia.py`. Don't touch `film.py` yet.

- 10 shots, 14 to 18 s, using the first 10 shots in section 10.
- Real voices, music, sound effects, yellow subtitles, 24 fps, 1080×1080.
- Three takes per shot maximum. The user picks one take per shot.
- Log total GPU time, takes per accepted shot, and human time.

**Then compute the cost of a full video from real numbers:**

```
hours = (silent_shots × takes × t_silent + talking_shots × takes × t_talk + stills × t_still) / 3600
```

Planning example, not a promise: 22 silent shots at 4 min and 22 talking shots at 10 min, with 3 takes each, is about 15 h.

> ### HUMAN GATE 4: go or no-go
> **Go if all are true:**
> - the user would publish these 15 seconds;
> - 60% or more of shots have an acceptable take within 3 tries;
> - the computed cost of a full video is acceptable (suggested limit: 24 h of GPU);
> - picking and fixing takes less than 2 h per full video.
>
> Write the result in `lecons.md`. **If no-go, stop and go to section 13.**

---

## 8. Phase 4: build the real pipeline (only after GATE 4)

### 8.1 Flow

```
scripts/x.yaml ──► voices (Qwen) ──► timeline.json          existing: audio sets the timing
                                        │
                                        ▼
                         still per shot (Klein) ──► HUMAN picks
                                        │
                                        ▼
                         takes per shot (Wan / lip-sync) ──► HUMAN picks
                                        │
                                        ▼
        cut, 24 fps, upscale ──► frames_ia/%05d.jpg ──► assemble.py ──► final_ia.mp4
```

Because `assemble.py` already turns numbered images + `mix.wav` + `subs.ass` into the MP4, the new engine only has to fill `frames_ia/` with exactly `total_frames` images.

### 8.2 New files

| File | Role |
|---|---|
| `vidpipe/comfy.py` | HTTP client, standard library only: `upload_image`, `queue(workflow)`, `wait(id, timeout)`, `fetch(outputs, dest)`, `free()`, `node_types()`. Clear errors for out-of-memory, missing node, missing model, server down. Address from `VIDPIPE_COMFY_URL`, default `http://127.0.0.1:8188` |
| `vidpipe/ia.py` | Engine: plan the jobs, build prompts, run stills, run takes, fill `frames_ia/` |
| `vidpipe/ia_choix.py` | Take picker: a local page (`127.0.0.1`) showing takes side by side with sound. Keys 1/2/3 choose, R rejects and queues a new seed. Writes `choix.json` |
| `assets/ia/workflows/*.json` | ComfyUI workflows in **API format**: `still.json`, `edit.json`, `i2v.json`, `talk.json`. Inputs found by node **title**, never by hard-coded node number |
| `assets/ia/profils.yaml` | `p6`, `p8_light`, `p8`, `remote`: files, resolution, steps, max frames |
| `tests/test_ia.py`, `tests/test_comfy.py` | Unit tests against a **fake ComfyUI server**. No GPU in tests |

### 8.3 Changes to existing files

| File | Change |
|---|---|
| `schema.py` | `meta.style` accepts `"ia"`. `meta.language` accepts `"en"`. New optional `gen` block on `Shot` (8.4). `validate_against_catalog`: accept characters and sets of kind `ia`, refuse mixing universes |
| `words.py` | `language="fr"` is hard-coded in `transcribe_words`: make it a parameter |
| `normalize.py` | `num2words(..., lang="fr")` and French rules: choose by language |
| `tools/qwen/worker.py` | `language="French"` appears twice: read it from each request, default French |
| `tts.py` | `_qwen_request`: add the language to the request, and to the cache key **only when it is not French**, so existing cached voices stay valid |
| `timeline.py` | Pass the language through and include `gen` in each shot. Same cache rule |
| `subs_ass.py` | New style `cutscene`: whole line at once, no word animation, yellow `#FFF200`, black outline, centred, baseline at about 94% of the height. Wrap at 38 characters |
| `film.py` | `--style ia` calls `_main_ia`. `--stills` stops after stills, `--takes N`, `--choisir` opens the picker |
| `menage.py`, `publier.py`, `tools/miniature.py` | Know the `_ia` suffix (trap T1) |
| `assets/catalog.yaml` | Characters, voices and set of kind `ia` |
| `check_env.py` | ComfyUI reachable, model files present, free disk |

### 8.4 Scenario format

```yaml
gen:                          # optional, only read by the "ia" engine
  mode: silent                # silent | talk | hold   (hold = still image with a slow zoom)
  image: "text describing the still"
  motion: "one short action. Static camera."
  refs: [marlo]               # characters whose sheet is sent as reference, 2 at most per edit
  plate: table                # camera angle of the set
  from: s03                   # optional: start from the last frame of another shot
  seed: 0                     # optional: fixed seed
```

Suggested model:

```python
class Gen(_Strict):
    mode: Literal["silent", "talk", "hold"] = "silent"
    image: str = Field(min_length=1, max_length=600)
    motion: str = Field(default="", max_length=200)
    refs: list[str] = []
    plate: str | None = None
    from_: str | None = Field(default=None, alias="from")
    seed: int | None = None
```

Validation: `refs` must be in the cast, `plate` must exist, `from` must name an **earlier** shot, `mode: talk` requires exactly one line, and every shot needs `gen` when `meta.style` is `ia`.

### 8.5 Timing rules

- Audio comes first. A shot lasts `(end_frame - start_frame + 1) / 24` seconds.
- Frames to generate at 16 fps: `n = ceil(duration × 16) + 4`, rounded up to `4k + 1`, minimum 33, maximum 81.
- A shot longer than 4.8 s is a scenario error: split it.
- **Choosing the part of the clip to keep:** default to the start. The picker lets the user shift it.
- Silent shots may be sped up to 1.5× if the motion looks slow, a common effect of 4-step models. **Never change the speed of a lip-synced shot.**
- Use short pads for fast cutting: `pad_before: 0.05`, `pad_after: 0.1`.

### 8.6 Render order and resuming

1. Voices, then **stop Qwen completely** to free the GPU.
2. All stills.
3. HUMAN picks stills. A bad still never becomes a good video.
4. All silent takes together, then all talking takes together. Loading models is slow, so never alternate.
5. HUMAN picks takes. Rejected shots go back to the queue.
6. Post-processing and assembly.

Each job has a key: hash of workflow + model names + prompts + seed + **content** of the input images and audio. The result goes in `out/<video>/ia/<shot>/<key>.mp4` with a `.json` beside it. If the file exists and is readable, skip it. **Killing the program at any time must lose one job at most.**

### 8.7 Build tasks

| Task | Done when |
|---|---|
| **4.1** Language support | A 2-line English scenario produces correct voices and subtitles. French videos still use their cached voices |
| **4.2** `cutscene` subtitles | Snapshot test, plus one image checked by the user |
| **4.3** `gen` schema and validation | The scenario in section 10 validates. Each rule in 8.4 has a failing test. All existing scenarios still validate |
| **4.4** `comfy.py` | Tests pass against the fake server: success, out-of-memory, timeout, server restart |
| **4.5** Stills | `--stills` gives one image per shot and a contact sheet. A second run does nothing |
| **4.6** Takes | `--takes 3` fills all shots. Interrupting and restarting loses one job at most |
| **4.7** Picker | The user can choose 10 shots in under 5 minutes |
| **4.8** Assembly | `final_ia.mp4` is 24 fps, 1080×1080, with sound. Frame count equals `total_frames` |
| **4.9** Cleanup | Nothing in `out/<video>/ia/` is removed without an explicit command |
| **4.10** Prompt for Claude | `prompts/univers_cutscene.md`, so `generate.py` writes scenarios in this format |

---

## 9. Traps already found in the repo

- **T1, danger.** After a successful render, `film.py` calls `menage.nettoyer`, which deletes everything except the final files. With an unknown style it uses the 3D rules. **For style `ia`, don't call it.** Also protect `out/<video>/ia/` and `choix.json` inside `menage.a_supprimer`, so that finishing a `2d` or `3d` render of the same scenario can't delete them.
- **T2.** `menage.FINAUX`, `publier.py` and `miniature.py` only know the `""` and `"_2d"` suffixes.
- **T3.** `fps` defaults to 30 and the resolution to 1080×1920. Set `fps: 24` and `resolution: [1080, 1080]` in each scenario. Subtitle positions are fractions of the height, so check them in square format.
- **T4.** `tts._qwen_run` uses a Windows path (`.venv/Scripts/python.exe`). Keep this in mind for any Linux or Colab run.
- **T5.** The voice check (Whisper) was tuned for French. One-word lines such as "Fake." may be reported as wrong. Don't loop on them.
- **T6.** `camera` is required on every shot. Keep it, and use it to build the framing part of the image prompt.
- **T7.** Models aren't in git. `git clone` alone is not enough to run anything.

---

## 10. Original test scenario: "The Bill"

Shots `s01` to `s10` are the Phase 3 mini-film. Save as `scripts/addition.yaml`. It needs tasks 4.1 to 4.3 to load, so in Phase 3 read it directly with PyYAML. Add the remaining ~25 shots only after GATE 4.

```yaml
version: 1
meta:
  title: "The Bill"
  format: story
  language: en
  style: ia
  fps: 24
  resolution: [1080, 1080]
  target_duration: 16
  captions: { style: cutscene }
  music: { id: suspense, volume_db: -24, duck: true }
cast:
  - { id: marlo, character: marlo }
  - { id: iris, character: iris }
  - { id: quill, character: quill }
set: restaurant
shots:
  - id: s01
    camera: { shot_type: two_shot, target: [marlo, iris] }
    pad_before: 0.05
    pad_after: 0.1
    gen: { mode: silent, plate: wide, refs: [marlo, iris], image: "marlo and iris sit at a round table, he leans back proudly", motion: "The man spreads his arms proudly. Slow push in." }
    lines: [ { actor: marlo, emotion: proud, text: "Tonight, I pay for everything." } ]
  - id: s02
    camera: { shot_type: closeup, target: iris }
    pad_before: 0.05
    pad_after: 0.1
    gen: { mode: talk, plate: window, refs: [iris], image: "close-up of iris, one eyebrow raised", motion: "The woman speaks calmly. Static camera." }
    lines: [ { actor: iris, emotion: sly, text: "Everything?" } ]
  - id: s03
    camera: { shot_type: closeup, target: marlo, angle: low }
    pad_before: 0.05
    pad_after: 0.1
    gen: { mode: talk, plate: table, refs: [marlo], image: "close-up of marlo, chin up, very confident", motion: "The man speaks with confidence. Static camera." }
    lines: [ { actor: marlo, emotion: proud, text: "Bring me the most expensive thing." } ]
  - id: s04
    camera: { shot_type: medium, target: quill }
    pad_before: 0.05
    pad_after: 0.1
    gen: { mode: talk, plate: reverse, refs: [quill], image: "quill stands very straight, holding a silver tray", motion: "The old waiter speaks and nods slightly. Static camera." }
    lines: [ { actor: quill, emotion: neutral, text: "That would be the water, sir." } ]
  - id: s05
    camera: { shot_type: extreme_closeup, target: marlo }
    duration: 1.1
    gen: { mode: silent, plate: table, refs: [marlo], image: "extreme close-up of marlo, eyes wide, frozen smile", motion: "The man blinks twice. Static camera." }
    sfx: [ { id: scratch, at: start } ]
  - id: s06
    camera: { shot_type: wide, target: [quill, marlo, iris] }
    duration: 1.8
    gen: { mode: silent, plate: wide, refs: [marlo, iris], image: "quill leans over the table and puts down a very long paper bill, marlo and iris look at it", motion: "The waiter puts the paper down. Static camera." }
    sfx: [ { id: boum, at: end } ]
  - id: s07
    camera: { shot_type: closeup, target: marlo, angle: high }
    pad_before: 0.05
    pad_after: 0.1
    gen: { mode: talk, plate: table, refs: [marlo], image: "close-up of marlo sweating, looking down at a paper", motion: "The man speaks nervously. Static camera." }
    lines: [ { actor: marlo, emotion: scared, text: "Is this... a phone number?" } ]
  - id: s08
    camera: { shot_type: closeup, target: quill }
    pad_before: 0.05
    pad_after: 0.1
    gen: { mode: talk, plate: reverse, refs: [quill], image: "close-up of quill, polite tiny smile", motion: "The old waiter speaks calmly. Static camera." }
    lines: [ { actor: quill, emotion: neutral, text: "That is the tip." } ]
  - id: s09
    camera: { shot_type: medium, target: marlo }
    duration: 2.2
    gen: { mode: silent, plate: table, refs: [marlo], image: "medium shot of marlo, both hands visible, one hand holding the gold ring on his finger", motion: "The man pulls the ring off his finger. Static camera." }
  - id: s10
    camera: { shot_type: closeup, target: iris }
    pad_before: 0.05
    pad_after: 0.3
    gen: { mode: talk, plate: window, refs: [iris], image: "close-up of iris drinking from a glass, unimpressed", motion: "The woman lowers her glass and speaks. Static camera." }
    lines: [ { actor: iris, emotion: sly, text: "Oh, this is going well." } ]
```

**Rest of the story, to write after GATE 4:** Marlo's card is refused. He offers his ring. Quill bites it: chocolate coin. Marlo blames the restaurant and asks for the owner. Quill looks at Iris. She has owned it for ten years, and this was a job interview for a bodyguard. Last line, Quill: "He still has to wash the dishes."

---

## 11. Remote option (only if GATE 1 or 3 fails because of hardware)

The client uses `VIDPIPE_COMFY_URL`, so the engine can run elsewhere without code changes. Never expose ComfyUI on a public address without protection, because it has no login by default: use an SSH tunnel.

- **Google Colab:** free sessions are limited in time and may stop. Read Colab's current terms on running web interfaces before using it. Prefer a notebook that runs the queue directly and saves each finished clip to Drive.
- **Rented GPU (24 GB):** simplest technically, but not free. The user must agree first.

---

## 12. Optional: style LoRA

Only if prompts alone can't hold the look after GATE 1. Train on FLUX.2 Klein **4B** with 25 to 40 images that the user owns or generated under a suitable licence. **Do not train on frames from the reference channel or on screenshots of commercial games.** Expect several hours. Compare with and without on the same 12 prompts and seeds.

---

## 13. Plan B: real low-poly 3D in Blender

If the AI route fails, this look suits real 3D well: low-poly models, painted textures, no light simulation. The repo already has Blender rendering, Rhubarb mouth shapes, voices and editing.

- **Gains:** identical characters in every shot, exact lip timing, about 0.3 to 0.45 s per frame already measured on this machine.
- **Cost:** 3 rigged characters, one set, and a library of about 25 gestures. Acting will be stiffer.
- **Hybrid worth testing first:** render simple 3D in Blender, then use AI only to improve the still images.

---

## 14. Publishing checklist

- [ ] No brand, logo, real person or existing character visible
- [ ] Turn on TikTok's **AI-generated content** label. It is required for realistic-looking content. This style is stylised, but labelling is the safe choice
- [ ] Longer than 60 s if aiming for TikTok's creator rewards (check the current rules)
- [ ] `credits.txt` lists models, music and licences
- [ ] Watched once in full, on a phone, with sound

---

## 15. Sources (checked December 2026)

- Wan 2.2 in ComfyUI: https://docs.comfy.org/tutorials/video/wan/wan2_2
- Wan 2.2 S2V: https://docs.comfy.org/tutorials/video/wan/wan2-2-s2v
- FLUX.2 Klein in ComfyUI: https://docs.comfy.org/tutorials/flux/flux-2-klein
- Klein 4B licence: https://huggingface.co/black-forest-labs/FLUX.2-klein-4B
- Klein 4B GGUF: https://huggingface.co/unsloth/FLUX.2-klein-4B-GGUF
- Wan I2V GGUF: https://huggingface.co/QuantStack/Wan2.2-I2V-A14B-GGUF
- Wan S2V GGUF: https://huggingface.co/QuantStack/Wan2.2-S2V-14B-GGUF
- LightX2V LoRAs: https://huggingface.co/lightx2v/Wan2.2-Distill-Loras
- RTX 4060 8 GB test, 5B against 14B: https://lilting.ch/en/articles/wan22-comfyui-rtx4060-i2v
- 8 GB laptop timings: https://www.runflow.io/blog/comfyui-wan-2-2-image-to-video
- Chatterbox: https://github.com/resemble-ai/chatterbox
- TikTok AI label: https://support.tiktok.com/en/using-tiktok/creating-videos/ai-generated-content

---

## 16. First message to give the agent

> Read `PLAN_CUTSCENE_AI.md` completely, then `README.md`, `CONTRACTS.md` and `lecons.md`. Create the branch `cutscene-ia`. Do Phase 0 only. Start with task 0.1 and tell me which GPU this machine really has, how much RAM and free disk it has, and which profile you recommend. Ask me before downloading any model. Stop at the end of Phase 0 with a short report.
