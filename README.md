<p align="center"><img src="assets/github-social.png" alt="Granite" width="420"></p>

Granite lets you chat with a 35B AI model on your own gaming PC. A model that size normally needs a graphics card with far
more memory. Granite keeps the parts it uses most on your card and the rest in your normal RAM.

It's free, it runs offline once the model is downloaded, and nothing you type leaves your PC.

![The memory page, showing which parts of the model are in VRAM and which are in RAM](assets/screens/memory.png)

## Generative AI Notice

**Granite's app, interface and installers were created using generative Artificial Intelligence (Claude Opus 5.6), and that code was generated without human input. The engine underneath was written by the authors of [Basalt](https://github.com/jesdga95/basalt) and [Basalt-Ada](https://github.com/KurrynDev13/Basalt-Ada). Please run this program with caution.**

## What you need

- A GeForce RTX 40 or RTX 50 card with 8 GB of VRAM or more
- NVIDIA driver 580 or newer
- About 20 GB of free RAM
- About 36 GB of free disk space, on an SSD
- Windows 10 or 11, or 64-bit Linux

## Install

1. Download the installer from the [latest release](https://github.com/MrFish2312312313/Granite/releases/latest).
   - **Windows:** `Granite-Setup.exe`. Windows may warn you because the installer isn't signed. Click **More info**, then **Run anyway**.
   - **Linux:** `granite-linux.sh`. Run it with `bash granite-linux.sh`. You need Python 3.12, 3.13 or 3.14.
2. Open Granite and click the cube icon (**Models**).
3. Download Qwen4-35B-A3B. It's 34 GB, so it takes a while.
4. Press play next to the model, then start chatting.

To uninstall, use Windows Settings, or `bash granite-linux.sh --uninstall` on Linux. Your downloaded models stay until you delete them.

## Playing games at the same time

Open **Settings** and pick how much VRAM Granite may use:

| Mode | VRAM limit | Most it used | Writing text | Writing code |
| --- | --- | --- | --- | --- |
| Gaming | 4 GB | 3.9 GB | 55 tokens/s | 55 tokens/s |
| Balanced | 6 GB | 5.5 GB | 101 tokens/s | 143 tokens/s |
| Fastest | 11 GB | 10.8 GB | 92 to 119 tokens/s | 188 to 207 tokens/s |

(100 tokens is around 75 words.) I measured these on an RTX 4060 Ti 16 GB with a Core i7-12700K and 64 GB of DDR5, with
no game running. A game will slow it down. Gaming mode also limits a conversation to 16K tokens.

If another program needs more VRAM while a model is loaded, Granite gives some back. If your PC is about to run out of
RAM, it unloads the model so your other programs don't crash.

## Good to know

- **RTX 50 cards are untested.** The RTX 50 version is built and included, but I only have an RTX 40 card. If you try it, please open an issue and say how it went.
- **8 GB cards are untested too.** The numbers above come from a 16 GB card with Granite held to those limits.
- **Linux was only tested inside Windows** (WSL2, Ubuntu 22.04).
- **Qwen4-35B-A3B is the only tested model.** Other `.basalt` files may work if you put them in the models folder. GGUF files don't.
- It answers one message at a time.

## Use it from other apps

Granite works with apps that support the OpenAI or Anthropic API. Point them at `http://127.0.0.1:7717/v1`. Only your own
PC can reach it.

## For developers

`granite doctor` checks your card, driver and memory. `granite plan FILE` shows how a model would fit without loading it.
On Windows, run them from the install folder as `runtime\python.exe -m granite doctor`. To build Granite yourself, see
[docs/building.md](docs/building.md).

## Credits

Granite is MIT licensed. The RTX 50 engine is [Basalt](https://github.com/jesdga95/basalt) by Jesús Gulfo and contributors.
The RTX 40 engine is [Basalt-Ada](https://github.com/KurrynDev13/Basalt-Ada) by KurrynDev13 and contributors. The full
list is in [NOTICE](NOTICE) and [engine/THIRD_PARTY_LICENSES](engine/THIRD_PARTY_LICENSES).
