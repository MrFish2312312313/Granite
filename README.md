![Granite](assets/github-social.png)

# Granite

Run large Qwen models on one GeForce RTX 40 or RTX 50 card, in under 12 GB of VRAM, without starving the programs you
already have open.

Granite is free and MIT licensed. It is not an AI model. It is a desktop app and a tuned setup around the
[Basalt](https://github.com/jesdga95/basalt) engine, which runs mixture-of-experts models with the busiest parts in
graphics memory and the rest in ordinary RAM.


## Generative AI Notice

**Granite's app, interface and installers were created using generative Artificial Intelligence (Claude Opus 5.6), and that code was generated without human input. The engine underneath was written by the authors of [Basalt](https://github.com/jesdga95/basalt) and [Basalt-Ada](https://github.com/KurrynDev13/Basalt-Ada). Please run this program with caution.**


## What it does

- **Fits a 35B model in under 12 GB.** The default limit is 11 GiB, everything included. You can change it in Settings.
- **Uses your RAM.** Parts that do not fit on the card stay in RAM, and the engine keeps moving the busiest ones onto the card.
- **Protects your other programs.** Before loading, Granite works out how much VRAM, RAM and Windows commit memory is
  really free and keeps a reserve (an eighth of your RAM, at least 6 GiB, and 1 GiB of VRAM). If a load would not fit, it
  refuses and says why. While a model is loaded, a guard hands VRAM back when another program needs it, and unloads the
  model before the PC runs out of memory.
- **Shows you what is happening.** A live map of every expert block and where it sits, memory bars and reply speed.
- **Works with other apps.** OpenAI- and Anthropic-compatible API at `http://127.0.0.1:7717/v1`, open to this PC only.

## Install

Get the installer for your system from the
[latest release](https://github.com/MrFish2312312313/Granite/releases/latest). It is small, and downloads the rest (about
450 MB) for the card in your PC.

**Windows 10 or 11:** run `Granite-Setup.exe` and follow the wizard. It needs no administrator rights.
The installer is not code-signed, so SmartScreen may ask you to confirm.

**Linux (x86-64):** `bash granite-linux.sh`. It needs Python 3.12 to 3.14 with `venv`, which Ubuntu 24.04 and
Debian 13 have. Remove Granite with `bash granite-linux.sh --uninstall`.

Both need an NVIDIA driver of the 580 series or newer. Then open Granite, go to **Models** and download one (32 GiB).

## Measured

On an RTX 4060 Ti 16 GB (PCIe 4.0 x8), Core i7-12700K, 64 GB DDR5 and Windows 11, with Qwen4-35B-A3B NVFP4, a 32K
context, int8 KV and Granite's default settings:

| | |
| --- | --- |
| Reply speed, explanations and stories | 92 to 119 tokens/s |
| Reply speed, code | 188 to 207 tokens/s |
| Reading a 20,000-token prompt | 3 seconds |
| Loading the model | 16 seconds |
| Peak VRAM, everything included | 11,063 MiB (12 GB is 11,444 MiB) |
| RAM used by the engine | about 18 GiB |

Speeds are single replies of 330 to 600 tokens, one at a time, with nothing else heavy running. Yours will vary with the
text, the card and what else is open.

## Models

| Model | Status |
| --- | --- |
| Qwen4-35B-A3B, NVFP4 (32.0 GiB) | Tested. The one the app offers to download. |
| Other `.basalt` files for Qwen4, Qwen3.8-27B, Mistral 5 Nano, Muse Glimmer 1.5 | The engine includes them, but they have **not** been tested on Granite. |

Put `.basalt` files in the models folder and they show up in the app. GGUF files do not work directly.

## Limits worth knowing

- **RTX 50 has not been run here.** The RTX 50 engine is the original Basalt at the same version,
  which is made for these cards, but it was built on a PC with an RTX 40 card. This build has not been started on a real
  RTX 50 yet.
- **"32B+ in 12 GB" means mixture-of-experts models.** A dense 32B model uses every weight for every token, so it does not
  fit this way unless it is compressed much harder.
- **Linux was tested in Ubuntu 22.04 under WSL2 only** (RTX 4060 Ti, Python 3.13): install, a loaded model, a reply and
  uninstall. A PC running Linux directly has not been tried.
- The guard lowers the risk of running out of memory. It cannot promise that no program will ever fail.
- One card, one conversation at a time. Other requests wait their turn.

## Command line

```
granite            open the app
granite doctor     check the card, driver, memory and engine
granite plan FILE  show how a model would be placed, without loading it
```

On Windows run these as `runtime\python.exe -m granite ...` from the install folder.

## Building and credits

[docs/building.md](docs/building.md) has the steps. The RTX 50 engine is
[Basalt](https://github.com/jesdga95/basalt) by Jesús Gulfo and contributors. The RTX 40 engine is
[Basalt-Ada](https://github.com/KurrynDev13/Basalt-Ada) by KurrynDev13 and contributors. Both are MIT.
[NOTICE](NOTICE) and [engine/THIRD_PARTY_LICENSES](engine/THIRD_PARTY_LICENSES) list everything Granite builds on.
