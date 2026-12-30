# Building Granite

The app itself (`granite/`, `ui/`) is plain Python and JavaScript and needs no build. The engine is compiled once per GPU
generation, because its kernels target one compute capability: **89** for RTX 40 (Ada) and **120** for RTX 50 (Blackwell).

The two come from different branches of Basalt: `engine/` is Basalt-Ada, for RTX 40, and `engine-rtx50/` is the original
Basalt, for RTX 50. Basalt-Ada 0.12.0 does not compile for 120. The build scripts pick the right folder.

## Tools

Both platforms use a tools folder outside the repository (`C:\GraniteBuild`, `~/granite-build`, or `GRANITE_TOOLS`):

- `venv/`: a Python environment with
  `pip install nvidia-cuda-nvcc==13.5.79.post1 nvidia-cuda-crt==13.5.79 nvidia-nvvm==13.5.79 nvidia-cuda-runtime==13.5.76 nvidia-cuda-cccl==13.3.5.0.6 nvidia-cuda-nvrtc==13.5.79 nvidia-cublas==13.11.0.59 cmake==4.5.2 ninja==1.13.2`
- Windows: Visual Studio 2022 or newer with the C++ workload. Without an installed Windows SDK, unpack the NuGet packages
  `Microsoft.Windows.SDK.CPP`, `.CPP.x64` and `.BuildTools` into `sdk/<lowercase package name>/`.
- Windows packaging: `runtime/`, the embeddable Python 3.13 with the packages of `engine/requirements.txt` unpacked into
  `Lib/site-packages`, and a `python313._pth` that lists `python313.zip`, `.`, `Lib\site-packages`, `..` and `..\engine`.
  [Inno Setup 7](https://jrsoftware.org/isinfo.php) makes the wizard.
- Linux: `gcc/`, a GCC 13 toolchain, for example `micromamba create -p gcc -c conda-forge gxx_linux-64=13`.

The scripts build the Qwen4, Qwen3.8-27B, Mistral 5 Nano and Muse Glimmer 1.5 families (`-Models` on Windows, `MODELS` on
Linux, to choose others from `engine/cmake/models.cmake`).

## Windows

```powershell
scripts\build-engine.ps1 -Arch 89  -OutDir C:\GraniteBuild\out
scripts\build-engine.ps1 -Arch 120 -OutDir C:\GraniteBuild\out
scripts\build-launcher.ps1
scripts\package.ps1          # dist\Granite-Setup.exe and dist\parts
```

## Linux

```bash
OUT_DIR=~/granite-build/out scripts/build-engine.sh 89
OUT_DIR=~/granite-build/out scripts/build-engine.sh 120
scripts/package.sh ~/granite-build/out dist     # dist/granite-linux.sh and dist/parts
```

## Releasing

The two installers are small and download their parts from the GitHub release `vVERSION`, so the repository must be public.

1. Raise `__version__` in `granite/__init__.py` and run both package scripts.
2. Make a release with the tag `vVERSION` and attach `Granite-Setup.exe`, `granite-linux.sh` and every file in `parts`.

Each installer holds the checksums of the parts made in the same run and refuses any others, so always attach them together.

If only `granite/` and `ui/` changed, the Windows wizard can carry those itself and take the big parts from an older release:
`scripts\package.ps1 -PartsVersion 0.1.0 -PartsDir <folder with the 0.1.0 parts>`. Then only `Granite-Setup.exe` is new for
Windows, and the older release has to stay online. 0.1.1 is made this way.

The wizard's pictures are made by `scripts\wizard_art.py` (needs Pillow) from the logo and the screenshots in `assets/screens`.

`scripts\package.ps1 -Offline` makes one large wizard that downloads nothing.

## Tests

`python -m unittest discover tests` from the repository root (needs `psutil`). They use no GPU and no model.
