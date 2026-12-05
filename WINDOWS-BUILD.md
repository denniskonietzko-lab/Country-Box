# Country-Box 1.0.10 – Windows x64 preview

Unofficial build based on [Country-Box v1.0.10](https://github.com/zWalt01/Country-Box/releases/tag/v1.0.10) (`482a1700d44dbc2bb9224ac590e2212c6604c959`), including upstream Windows work by [testsenvergonha-sys in PR #39](https://github.com/zWalt01/Country-Box/pull/39). This fork keeps local build, portability and online packaging adjustments. The upstream Windows release workflow is not part of this fork's build process. Existing source and dependency licenses apply.

## Public ZIP

See [the Windows preview](https://github.com/denniskonietzko-lab/Country-Box/releases/tag/v1.0.10-windows-preview.1). It ships the launcher, Prepare source payload and shader translator with notices, but does not mirror the compiler, SDL, Python, Python wheels, VC runtime, or Cisco codec. `windows-port/windows-dependencies.json` pins the direct-download prerequisites. The instructions below describe the separate, full local test build, not the public download.

## Status

- The earlier 1.0.9 test ran both games on one Windows PC. Hardware gameplay for this 1.0.10 preview is not verified. The Wine checks do not replace native Windows testing.
- No game contents, generated game executable, logs, save data, or Windows ZIP are stored in Git. Users prepare their own extracted Switch copy locally (`exefs/` and `romfs/`). Tropical Freeze 1.0.2 is an experimental upstream option. See `windows-port/START-WINDOWS.txt` for the public ZIP instructions.

## Build on Linux, target Windows x64

Run from the repository root. Keep working paths without spaces for the launcher cross-build. The generated **game** build has been tested with spaces. Use a new directory for the bundle, not a player's existing installation.

1. Install Git, Python 3, Ninja and .NET SDK 10. The tested .NET SDK is 10.0.404. Obtain LLVM-MinGW **20251104 UCRT Ubuntu 22.04 x86_64** and SDL3 **3.2.28 MinGW development** from their official releases. Set `LLVM_HOST` to the unpacked compiler directory and `SDL_WIN` to the SDL directory ending in `x86_64-w64-mingw32` (contains `bin`, `include` and `lib`).

   ```sh
   python3 launcher/build.py --cross-windows --toolchain "$LLVM_HOST" --deps "$SDL_WIN" \
     --ninja "$(command -v ninja)" --out build/launcher-win
   python3 core/tools/build_xlate.py --windows-managed --out build/xlate-win
   python3 launcher/make_prep_payload.py build/win-stage/Country-Box/prep --xlate build/xlate-win
   ```

2. Stage `build/win-stage/Country-Box/` with:
   - `build/launcher-win/country-box-launcher.exe`, `$SDL_WIN/bin/SDL3.dll`, `START-HIER.txt`, `1-Codec-von-Cisco.cmd`, `Codec-von-Cisco.py` and `portable.flag` at the top level.
   - `toolchain/llvm/`: the Windows **x86_64 UCRT** archive of LLVM-MinGW **20251104**, not the Linux compiler. Its `bin/clang.exe` and `bin/ld.lld.exe` must exist.
   - `toolchain/deps-mingw/`: MSYS2 **UCRT64** development files (`include`, `lib`) for Vulkan headers/loader, Opus, libvpx, zlib, winpthreads and OpenH264 **headers only**. Add SDL3 headers/libraries from `$SDL_WIN`, then put `SDL3.dll`, `libopus-0.dll`, `libunwind.dll` (LLVM-MinGW's `x86_64-w64-mingw32/bin`), and Windows Ninja **1.13.1** in `toolchain/deps-mingw/bin/`. Do not stage the Vulkan loader DLL (use the target GPU driver's loader) or the Cisco codec DLL. The optional initial codec download goes directly to the user from Cisco, with a pinned digest, when the user runs the provided script.
   - `toolchain/python/`: Astral `cpython-3.12.12+20251120-x86_64-pc-windows-msvc-install_only_stripped`. Extract the Windows wheels into its `Lib/site-packages` with their `.dist-info` and licenses: `capstone==5.0.9` (`py3-none-win_amd64`), `numpy==2.5.4` (`cp312-cp312-win_amd64`), and `unicorn==2.1.4` (`cp37-abi3-win_amd64`). Verify release hashes against the original publishers before staging.
   - Preserve the upstream MIT and third-party notices, toolchain and runtime license files (including `.NET` license and third-party notices), SDL3 and Ninja licenses and libvpx LICENSE/PATENTS. Bundling prerequisites for a local test is not a review of all obligations for redistribution.
3. Generate a **local** test archive and verify its extracted payload. Use fresh output paths:

   ```sh
   python3 windows-port/package-test.py --stage build/win-stage \
     --out build/Country-Box-Windows-x64-test.zip --verify-dir build/win-verify
   ```

4. Run the unpacked launcher on Windows and test each title independently. A successful source build or verified ZIP does not establish gameplay. Keep any generated game objects, player data, and actual copies outside this repository.
