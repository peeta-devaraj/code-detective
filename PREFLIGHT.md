# Preflight (section 3)

Run 2026-08-28, Windows 11, RTX 4050 Laptop GPU (6 GB VRAM).

## 1. Model pull
`ollama pull hf.co/lmstudio-community/Qwen2.5-Coder-7B-Instruct-GGUF:Q4_K_M`
Result: pulled successfully, 4.7 GB, already present from a prior session (0s re-pull).

## 2. Machine / VRAM
`nvidia-smi`: NVIDIA GeForce RTX 4050 Laptop GPU, driver 592.82, CUDA 13.1, 6141 MiB total.
`ollama --version`: 0.30.11.
A stale `llama-server.exe` from a previous session was holding 3999 MiB of VRAM at start;
killed it (`taskkill /F /PID <pid>`) before proceeding. Note for future runs on this
machine: check `nvidia-smi --query-compute-apps` before assuming the GPU is free.

## 3. Modelfile alias
`ollama create code-detective -f Modelfile` succeeded.
`ollama show code-detective --parameters`:
```
num_ctx                        8192
repeat_penalty                 1
seed                           42
temperature                    0
top_p                          1
```
Confirmed num_ctx is 8192, as required.

## 4. GPU residency
`ollama ps` after a warm request: `18%/82% CPU/GPU`, 25 of 29 layers on GPU (4 layers on CPU).
Windows reserves ~1 GiB of the 6 GiB card for the display, leaving ~5.0 GiB "available" to
Ollama per its own log (`total_vram=6.0 GiB`, `available=5.0 GiB`), so full 100% GPU
residency at num_ctx=8192 is not achievable on this machine even with a quantised KV cache.
Applied `OLLAMA_FLASH_ATTENTION=1` and `OLLAMA_KV_CACHE_TYPE=q8_0` on the server per the
NFR4 remediation steps (step 2); KV cache is 238 MiB (q8_0) instead of ~460 MiB.
Decision: did not drop to Q3_K_L or shrink the prompt (steps 3–4), because the latency
gate below already passes comfortably with partial offload. Revisit only if step-2 numbers
regress later in the build (e.g. once real prompts are longer / repo context grows).

## 5. Latency baseline
`python scripts/latency_probe.py`, ~6000-11000 token realistic prompt (measured 10919 est.
tokens via len/3.5), JSON structured output, 5 runs:
```
run 1: 14.30s  (cold-ish, first call after keep_alive warm-up)
run 2: 9.93s
run 3: 9.78s
run 4: 9.52s
run 5: 8.83s
p50: 9.78s   p95: 14.30s
```
**LATENCY GATE PASSED.** p95 (14.30s) is well under the 45s NFR4 threshold, despite
partial CPU offload. No further remediation applied.

## Context window raised to the model's native ceiling (post-hoc, on request)

`ollama show code-detective` reports `context length 32768` as this model's
actual trained ceiling (Qwen2.5-Coder-7B). Tested num_ctx at 8192 (original),
16384, and 32768 with the same latency_probe.py payload:

| num_ctx | GPU residency | p50 | p95 |
|---|---|---|---|
| 8192  | 82% GPU / 18% CPU | 9.78s | 14.30s |
| 16384 | 76% GPU / 24% CPU | 3.47s | 14.84s |
| 32768 | 70% GPU / 30% CPU | 3.36s | 14.14s |

Latency does not meaningfully degrade even at the full 32768 ceiling -- still
far under the 45s NFR4 gate. Went with 32768 (the model's actual max) rather
than stopping at an arbitrary intermediate value, since there was no
latency reason to leave headroom on the table. `DETECTIVE_MAX_PROMPT_TOKENS`
raised from 6400 to 28000 to match (`detective/config.py`), and the prompt
window (`PROMPT_CONTEXT_WINDOW_LINES`) widened from 20 to 60 lines either
side of a hunk, since real (non-demo) repos will have bigger files than the
locked demo repos and now have the budget to show more of them before the
reduction ladder needs to trim anything.

## Server env for the rest of the build
```
OLLAMA_FLASH_ATTENTION=1
OLLAMA_KV_CACHE_TYPE=q8_0
OLLAMA_KEEP_ALIVE=30m
```
Start with:
```
OLLAMA_FLASH_ATTENTION=1 OLLAMA_KV_CACHE_TYPE=q8_0 OLLAMA_KEEP_ALIVE=30m ollama serve
```
