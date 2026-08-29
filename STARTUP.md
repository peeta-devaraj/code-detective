# Startup Guide

How to reliably start Code Detective from a cold machine, and how to fix it
when the model "doesn't load properly." That symptom almost always traces
back to one root cause: **Windows' Ollama tray app auto-starts its own
`ollama serve` in the background**, without the flags this project needs.
When you then start Ollama yourself, you end up with two servers fighting
over the same port and the same limited GPU memory, and requests randomly
hit the wrong (slow, cold, unflagged) one. This guide walks through a clean
start every time, then covers exactly that failure mode and how to clear it.

## 1. Clean start, every time

Open PowerShell (or Git Bash) and run these in order.

### Step 1 -- make sure nothing stale is already running

```powershell
Get-Process ollama, "ollama app", llama-server -ErrorAction SilentlyContinue
```

If this returns anything, kill it all before continuing (see section 3 for
why leftover processes are the actual problem):

```powershell
Get-Process ollama, "ollama app", llama-server -ErrorAction SilentlyContinue | Stop-Process -Force
```

Also check nothing is already listening on the ports this app uses:

```powershell
netstat -ano | findstr ":11434"
netstat -ano | findstr ":8000"
```

If either shows a `LISTENING` line, note the PID in the last column and
`Stop-Process -Id <pid> -Force` it too.

### Step 2 -- start Ollama with the required flags

**Do not** just run `ollama serve`, and don't rely on Ollama's tray icon /
auto-start. Start it explicitly, in its own terminal window you leave open:

```powershell
$env:OLLAMA_FLASH_ATTENTION="1"
$env:OLLAMA_KV_CACHE_TYPE="q8_0"
$env:OLLAMA_KEEP_ALIVE="30m"
ollama serve
```

Leave this window running. Closing it stops the model server.

### Step 3 -- warm the model once (optional but recommended)

The first call after `ollama serve` starts has to load the model into
memory, which takes 10-30+ seconds depending on your GPU. Doing this once
up front means the *first real review you run* is fast, instead of the
health badge flashing red while you wait.

In a second terminal (this uses `Invoke-RestMethod`, not `curl.exe` --
PowerShell mangles a JSON body passed to `curl.exe` because backslash isn't
an escape character inside its double-quoted strings the way it is in bash,
so the request body arrives corrupted):

```powershell
$body = @{ model = "code-detective"; prompt = "hi"; stream = $false; options = @{ num_ctx = 32768 }; keep_alive = "30m" } | ConvertTo-Json
Invoke-RestMethod -Uri "http://localhost:11434/api/generate" -Method Post -Body $body -ContentType "application/json"
```

This should return a response after a short pause. If it errors with
"model not found," you haven't built the model alias yet -- run this once
(see `PREFLIGHT.md` for the full one-time setup):

```powershell
ollama create code-detective -f Modelfile
```

### Step 4 -- start the app server

In a third terminal, from the `code-detective` directory:

```powershell
.venv\Scripts\python -m uvicorn detective.api:app --port 8000
```

Leave this window running too.

### Step 5 -- verify, then open the site

```powershell
Invoke-RestMethod -Uri "http://localhost:8000/api/health"
```

You want to see `model_ready` as `True`:

```
backend model          model_ready version
------- -----          ----------- -------
local   code-detective        True 0.1.0
```

If `model_ready` is `false`, wait a few seconds (the model may still be
loading) and check again. Once it's `true`, open **http://localhost:8000**
in your browser. The badge in the top-left of the sidebar should read
**"LOCAL, OFFLINE"** in green.

## 2. What the health badge colors mean

| Badge | Meaning | What to do |
|---|---|---|
| **Local, offline** (green) | Everything is up and the model responded | Nothing -- you're good |
| **Local model not ready** (red) | The app server is up but Ollama didn't answer the health ping in time | Usually just means the model is mid-load. Wait 10-20s and refresh. If it never clears, go to section 3. |
| **Backend unreachable** (red) | The app server itself (`uvicorn`, port 8000) isn't running | Go back to Step 4 |
| **Hosted API in use** (amber) | You've set `DETECTIVE_BACKEND=hosted` and it's actively using the fallback | Expected only if you deliberately configured hosted mode |

## 3. The actual bug: duplicate Ollama processes

This is the root cause behind "the model doesn't load properly" almost
every time. It happened repeatedly during development of this project.

**What happens:** Windows installs Ollama with a background tray app
(`ollama app.exe`) that auto-starts at login and keeps its own `ollama
serve` child process running, *without* the `OLLAMA_FLASH_ATTENTION` /
`OLLAMA_KV_CACHE_TYPE` flags this project needs. When you then start Ollama
yourself (Step 2 above), you can end up with **two separate `ollama.exe
serve` processes**, sometimes both claiming to listen on port 11434. Worse,
if you restart Ollama a few times in one session (e.g. while debugging),
each restart can leave an **orphaned `llama-server.exe`** behind holding
onto GPU memory, since killing the parent `ollama.exe` process doesn't
always cleanly stop its model-runner child.

**Symptom:** reviews that normally take ~10-16 seconds suddenly take
30-45+ seconds, or the health badge won't turn green no matter how long you
wait. Real numbers hit during development: five stray `llama-server.exe`
processes running at once dropped GPU residency from ~82% to ~4% (i.e. the
model was running almost entirely on CPU instead of GPU), which alone
explains a 3-4x slowdown.

**How to check:**

```powershell
Get-Process ollama, "ollama app", llama-server -ErrorAction SilentlyContinue |
  Select-Object Id, ProcessName, StartTime

nvidia-smi --query-gpu=memory.used,memory.free --format=csv
```

If you see more than one `ollama` process, more than one `llama-server`
process, or GPU memory that's nearly full despite nothing else using your
GPU, that's this bug.

Also useful -- ask Ollama itself how it's currently splitting the model
between CPU and GPU:

```powershell
ollama ps
```

Look at the `PROCESSOR` column. `100% GPU` is ideal. Anything with a large
`% CPU` component means something is starving it of VRAM (usually the
duplicate-process bug above).

**How to fix it right now:**

```powershell
Get-Process ollama, "ollama app", llama-server -ErrorAction SilentlyContinue | Stop-Process -Force
```

Then repeat Steps 2-5 from section 1 to bring up a single, clean instance.

**How to stop it happening every time you reboot:** the tray app is what
keeps recreating this. Open the Ollama icon in your Windows system tray,
open its settings, and turn off "Start Ollama on startup" (wording may vary
by version). If you can't find that option, check Windows' own Startup Apps
list (Settings -> Apps -> Startup) and disable Ollama there. After that,
Ollama only runs when *you* start it via Step 2, which is what this guide
assumes.

## 4. Quick reference

```powershell
# Run this from inside the code-detective directory. Copy-paste all of it:
Get-Process ollama, "ollama app", llama-server -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Sleep -Seconds 2
$env:OLLAMA_FLASH_ATTENTION="1"; $env:OLLAMA_KV_CACHE_TYPE="q8_0"; $env:OLLAMA_KEEP_ALIVE="30m"
Start-Process powershell -ArgumentList "ollama serve"
Start-Sleep -Seconds 3
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$PWD'; .venv\Scripts\python -m uvicorn detective.api:app --port 8000"
```

Then check health and open the site as in Step 5.

## 5. Still stuck?

- `(Invoke-RestMethod -Uri "http://localhost:11434/api/tags").models.name`
  should list `code-detective:latest`. If it errors entirely, Ollama isn't
  running -- redo Step 2.
- `Invoke-RestMethod -Uri "http://localhost:8000/api/health"` should return
  a response, not a connection error. If it errors entirely, the app server
  isn't running -- redo Step 4.
- If both respond but `model_ready` stays `false` for more than a minute,
  something is likely wrong with the model alias itself. Try
  `ollama create code-detective -f Modelfile` again from the
  `code-detective` directory.
- See `PREFLIGHT.md` for the original one-time environment setup and
  measured latency baselines, and `DECISIONS.md` for the full history of
  every performance issue found and fixed during development (search for
  "duplicate" and "orphaned" to see this exact bug's earlier occurrences).
