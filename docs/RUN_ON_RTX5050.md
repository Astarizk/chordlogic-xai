# Running FretBot on the RTX 5050 laptop (the defense laptop)

The RTX 5050 is a new NVIDIA card (the "Blackwell" generation, compute capability 12.0). It needs a PyTorch built
for CUDA 12.8 or newer. The project's GPU packages already fit it:

- `torch==2.14.1` from the **CUDA 13.0** index (`cu130`), which supports Blackwell cards;
- `bitsandbytes==0.50.2` (4-bit), recent enough for Blackwell.

So no package versions change. Only the NVIDIA driver must be new enough.

## 1. What you need

- **NVIDIA driver 580 or newer.** CUDA 13.0 needs it. Open PowerShell and run `nvidia-smi`. The top line shows the
  driver version. If it is older, update it with the NVIDIA App.
- **Windows must use the NVIDIA card for Python.** Open Settings > System > Display > Graphics, add
  `chordlogic-xai\server\.venv\Scripts\python.exe` and set it to "High performance".
- **Python 3.12 or 3.13** and **Node.js 20 or newer**.
- **The Run 3 adapter folder** `chordlogic_final_lora_best`, next to the project, as in HOW_TO_RUN.md.
- **About 12 GB free disk** and internet, for the first setup only.

## 2. One-time setup

Run these in PowerShell, in the project's `server` folder:

```powershell
cd "C:\path\to\chordlogic-xai\server"
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install torch==2.14.1 --index-url https://download.pytorch.org/whl/cu130
.venv\Scripts\python -m pip install -r requirements-gpu.txt
```

If the folder came from another computer, delete `server\.venv` first. A Python environment works only on the
computer that made it.

## 3. Check the GPU

```powershell
.venv\Scripts\python -c "import torch, bitsandbytes; print(torch.cuda.is_available(), torch.cuda.get_device_name(0), torch.cuda.get_device_capability(0), torch.version.cuda, bitsandbytes.__version__)"
```

It must print something like:

```
True NVIDIA GeForce RTX 5050 Laptop GPU (12, 0) 13.0 0.50.2
```

- `False`: update the NVIDIA driver and check the Windows graphics setting in step 1.
- A warning that the card's capability (sm_120) is not supported: torch came from the wrong index. Run the
  `torch==2.14.1 ... cu130` line again.

## 4. Start FretBot

There are two start files in the project folder:

| File | What it starts |
|---|---|
| `start_fretbot.cmd` | **Version 2** (the default): the changes of 2026-12-05. Follow-ups, more ways of asking, every chord question answered by the model with the guardrail, only the study's 60 chords, the professional teacher tone. |
| `start_fretbot_evaluated.cmd` | **The evaluated version**: exactly the rules of the paper's tests (`CHORDLOGIC_V2=0`). |

On an NVIDIA laptop both files use **real mode** (PyTorch, 4-bit, the paper's setup) once steps 2 and 3 are done.
Without them they use llama.cpp.

When FretBot is ready, the window shows:

```
  fine_tuned      = True
  adapter_is_run3 = True
  device          = NVIDIA GeForce RTX 5050 Laptop GPU ...
  version         = v2          (or "evaluated")
```

You can also open http://localhost:8000/api/health. It shows the same fields, including `"version"`.

The first start downloads the base model (about 6.4 GB), which can take a while. After that it loads in under a
minute. Plug the laptop in: on battery the GPU slows down.

## 5. Switching versions by hand

Instead of the second start file, you can set the switch in PowerShell before starting:

```powershell
$env:CHORDLOGIC_V2 = "0"   # the evaluated version; "1" or nothing = version 2
.\start_fretbot.cmd
```
