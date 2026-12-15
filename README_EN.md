# A7 IV Video Extensions

[简体中文](README.md) | English

> [!WARNING]
> **Do NOT flash this firmware onto a production camera.** Never install it on any body used for client shoots, commercial delivery, live streaming, or mission-critical work. Use only on a spare test camera whose permanent loss you can accept. Flashing experimental firmware carries risks of boot loops, permanent bricking, recording failure, or footage loss. Read the full [Safety Notice & Disclaimer](#safety-notice--disclaimer) below.

Video feature extensions for the **Sony α7 IV (ILCE-7M4, based on official firmware Ver. 6.02)**. **5.8K oversampled 4K/HD 50p core development is now complete and merged into `main`**, supporting five extended recording formats (**`5.8K>4K 1.2x` / `5.8K>HD 1.2x` / `3.5K>4K FF` / `3.5K OG` / `3.5K>HD FF`**), Main1 extended-format tile and Main-tab quick selection, extended-format bad-pixel mapping, and native custom 3D-LUT support.

**This repository does NOT redistribute any prebuilt `BODYDATA.DAT` firmware binaries—it publishes only classified JSON diffs, open-source code, and technical documentation.** Users extract their own official Sony Ver. 6.02 firmware, rebuild the patched components locally with zero-dependency [patch/apply.py](patch/apply.py), and follow [AGENTS_EN.md](AGENTS_EN.md) with an AI agent to assist backup, local full SD packaging, and safe flashing.

---

## Feature Overview

| Feature | Shooting Experience & Output | Shooter Guide & Patch Details |
| --- | --- | --- |
| **Extended Format Menu & Main1 UI** | Adds a dedicated **Extended Format** submenu (5 profiles), a live Main1 overview tile, and merged Main-tab File Format selection with cold-boot persistence; strictly isolated in Photo / Direct Rec / S&Q / Timelapse | [Selection, Switching & Boot Restore](features/en/extended-format.md) |
| **XAVC 5.8K Oversampled** | **Completed**: Uses an independent `0x0882` (`5760×3240`, **`~1.22×` crop** vs. stock `1.5×` S35) pipeline to oversample **3840×2160 HEVC (`XAVC HS 5.8K>4K 1.2x`)** and **1920×1080 H.264 (`XAVC S 5.8K>HD 1.2x`)** in PAL 50p with full-screen AF, native 4K Focus Map margins, **1:1 SplitEE bad-pixel mapping**, cross-mode cache-key isolation, and long-rec link guard | [5.8K Oversampled Guide](features/en/5k8-oversampled.md) |
| **XAVC HS 4K Full** | Records **3840×2160 (16:9, HEVC)** via `0x5002` in PAL 50p / NTSC 59.94p; supports Breathing Compensation and custom 3D-LUTs | [4K Recording & Validation Scope](features/en/4k-full.md) |
| **XAVC HS 3.5K OG** | **3456×2304 (3:2, HEVC)** Open Gate recording with 3:2 LCD/EVF live view, native 3:2 in-camera playback, synced XML metadata, 65×31 full-height Focus Map, and rear LCD touch-tracking frame | [Open Gate Shooting, Framing & Playback](features/en/open-gate.md) |
| **XAVC S 3.5K HD** | Downscales the 3.5K readout path to **1920×1080 (16:9, H.264)** in 50p / 59.94p with three standard recording settings | [HD Direct Delivery](features/en/3k5-hd.md) |
| **Extended Bad-Pixel Mapping** | Covers all 5 extended formats (`0x0882` 5.8K 1:1 crop + `0x5002` 2×2 phase-preserving projection), automatically mapping per-body factory and user defect tables onto split windows | [Dark-Frame Results & Mapping](features/en/bad-pixels.md) |
| **Native Custom 3D-LUT** | Imports `.cube` files (`User1–User16`) plus built-in `s709` / `709(800%)`, with S-Log3 monitoring split, MP4 embedded LUTs, baked PPLUT direct output, Base ISO 800 alignment, S-Log3 tail-frame drain hold, and cold-boot auto-restore | [LUT Import, Monitoring & Direct Output](features/en/custom-lut.md) |

> For code-level deep dives into AP/CP protocols, zero-UXC menu injection, the 5.8K / `0x5002` SplitEE pipelines, end-to-end 3:2 Open Gate, hardware 17³ VFX MLUT, ISP multi-output/DMM domains, and offline Unicorn/QEMU testing, see **[Core Code Implementation & Pipeline Manuals (docs/technical/en/)](docs/technical/en/README.md)** (10 guides with Mermaid architecture diagrams) or browse **[Main-Branch Source Code (src/)](src/README_EN.md)**.

### Theoretical Sensor Readout Times

The chart below compares theoretical sensor readout times derived from active row counts and line periods (not independently measured on hardware). At 59.94p, stock S35 4K is ~12.99 ms, while 4K Full, 3.5K OG, and 3.5K HD are each ~11.55 ms. The lower 4K / 5.7K Open Gate figures are referenced from ArcaneLantern's project for comparison.

![Theoretical sensor readout times for native and extended recording modes on Sony α7 IV](./assets/a7iv-recording-mode-readout-times.jpg)

### Live Image Quality Comparison: 3.5K Full (1.00×) vs. 5.8K Oversampled (1.22×)

Matched 4K 50p HEVC 4:2:2 10-bit lossless crops aligned to identical subject size (200% nearest-neighbor), showing **+15.0% to +25.7%** edge-strength gain on fine text and body copy (full crop/oversampling tables & FOV comparison in [5.8K Oversampled Guide](features/en/5k8-oversampled.md)):

![3.5K Full vs. 5.8K Oversampled 200% lossless detail comparison](./assets/3k5-vs-5k8-detail-comparison.png)

### Repository Layout

```text
a7iv-video-extensions/
├── README.md / README_EN.md       # Project overview, AI-assisted build & offline rebuild guide
├── AGENTS.md / AGENTS_EN.md       # AI agent safe local build & deployment runbook
├── CHANGELOG.md / CHANGELOG_EN.md # Release notes, component checksums & verification status
├── assets/                        # Charts and static media assets
├── features/                      # Shooter-facing feature guides (with en/ translations)
├── docs/technical/                # Developer code-level docs & architecture diagrams (with en/)
├── src/                           # Stable main-branch source code (AP/CP incl. 5.8K, builders, tests)
├── tools/                         # Opt-in SSH builder, one-command SSH maintenance tool & native Android USB-C OTG toolbox (a7iv_android_tool/)
└── patch/                         # Zero-dependency apply.py, classified main JSON diffs & optional-ssh/ JSON diffs
```

---

## AI-Agent-Assisted Local Build & Deployment (Only Supported Workflow)

This repository does not host prebuilt `BODYDATA.DAT` packages. Open this repository in **Codex, WorkBuddy, or Antigravity** and send the prompt below to your AI agent. The agent will follow [AGENTS_EN.md](AGENTS_EN.md) step by step to help you back up, rebuild from official Ver. 6.02, package locally, and flash safely. **All physical camera operations and write confirmations must be performed manually by you.**

> Please read `README_EN.md`, `AGENTS_EN.md`, `CHANGELOG_EN.md`, and the pinned Erlla repository docs for backup, full firmware packaging, and verifier patching. First explain the risks, confirm this is a spare test camera, and ask whether I have Multi flashing hardware (if not, explain the permanent-brick risks clearly and wait for my explicit consent before continuing). Guide me through local partition backup and dual-copy SHA-256 verification, then help me extract the three stock Ver. 6.02 binaries, run `python patch/apply.py` to rebuild and verify all output SHA-256 digests, choose between building a Standard `6.03` or Official-Return `6.01` full SD package locally, proactively ask whether I want to opt into SSH access via the repository's built-in `tools/build_optional_ssh.py` (explaining one-command signing/version maintenance via `tools/ssh_maintain_version_sig.py`), explain public vs. private signing certificates so I can choose one, and walk me through local packaging (including creating and verifying the `data/lut -> /cert/lut` symlink in `dev/nflasha15`), verifier patching, final `BODYDATA.DAT` verification, one-step full SD flashing, and cold-boot testing. Before any device write, list the exact scope and wait for my confirmation.

### Four-Step Local Build & Deployment Summary

1. **Back up before touching the camera**: Strongly recommended to use a Multi cable + RP2040-Zero boot bridge + Fastboot to back up full eMMC, `boot0`, `boot1`, partition table, and physical CP NOR with verified offline copies. Without Multi hardware, after explicit risk acknowledgment, follow the Erlla docs to capture the available partitions under your environment. See [AGENTS_EN.md](AGENTS_EN.md).
2. **Rebuild components offline from official Ver. 6.02**: Extract the three stock Ver. 6.02 inputs and run `python patch/apply.py` (or cross-compile from [src/](src/README_EN.md)) to produce `appFw.so`, `libmpr.so`, and `CPAPP-B.BIN`, verifying every output SHA-256.
3. **Package full `BODYDATA.DAT` locally (with `nflasha15` LUT symlink & opt-in SSH) & patch the verifier**: Follow the [pinned Erlla repository](https://github.com/Erlla/sony-a7m4-custom-firmware/tree/79c3663b1ac4fda98047c2c4f5769b9d60d25920) to repack the verified components into a complete SD package (`6.03` standard or `6.01` official-return), creating and verifying `data/lut -> /cert/lut` in `dev/nflasha15` (never modifying `dev/nflasha12`). SSH is off by default; if you opt in after the agent's prompt, inject and verify it directly via [tools/build_optional_ssh.py](tools/build_optional_ssh.py). Then choose public vs. private signing certificate, sign locally, and patch the updater verifier.
4. **One-step SD flash & cold-boot test**: Copy your locally built and verified `BODYDATA.DAT` to the root of a spare SD card and run the camera's software update menu. After completion, **power off normally, disconnect all external power/USB, remove and reinsert the battery for a cold boot**, and verify shooting, playback, and desktop decoding.

---

## Offline Component Verification & Rebuild (No Camera Needed)

Anyone can reproduce the exact three patched components (including 5.8K oversampled 50p, 4K Full, 3.5K OG, 3.5K HD, bad-pixel mapping, and custom 3D-LUT) from official **Ver. 6.02** files using only Python 3 (zero third-party dependencies):

1. Download ILCE-7M4 **Ver. 6.02** `BODYDATA.DAT` (`757,480,856` bytes) from the [Sony official support page](https://www.sony.com/electronics/support/e-mount-body-ilce-7-series/ilce-7m4/software/00280505).
2. Follow the offline `decode` and `extract-target` commands in the [Erlla 6.02 extraction guide](https://github.com/Erlla/sony-a7m4-custom-firmware/blob/79c3663b1ac4fda98047c2c4f5769b9d60d25920/methods/03-fl2-fl3/README.md) to extract `appFw.so` and `CPAPP-B.BIN`.
3. Extract `lib/libmpr.so` read-only from `0700_part_image/dev/nflasha15` in the decoded plaintext image (using 7-Zip, Linux `debugfs`, or Python `dissect.extfs`). Place the three files in one folder (or keep the paths below) and verify their SHA-256 digests:

| Official 6.02 Path | Input SHA-256 |
| --- | --- |
| `nflasha15/lib/appFw.so` | `1e1b9202eaa69198f20df03dbfdab2f103b206cc4ebcd2e7bd817e6a710018a2` |
| `nflasha15/lib/libmpr.so` | `1a7a8007828810f948eb4fb95b9a269176355553a69977f6d8f2ae59516f5532` |
| `nflasha8/CPAPP-B.BIN` | `7b9b137d696e5972d20db7f9119076172ed8e0730805d7f0b4c31b87689e2c2b` |

Run from the repository root (`--out` must be a new directory):

```sh
python patch/apply.py --base "official-6.02" --out "xavc-patched-components"
```

The script verifies all inputs, applies the diffs, and checks every output SHA-256 (current `main` **with 5.8K completed**, also reproducible from source in [src/](src/README_EN.md)):

| Diff File | Output Component | Output SHA-256 | Diff Runs |
| --- | --- | --- | ---: |
| [patch/appFw.so.json](patch/appFw.so.json) | `appFw.so` | `09a408a997a4efec9bc4c86010a5e3bed580f217de4cad785d43d19852333342` | `870` |
| [patch/libmpr.so.json](patch/libmpr.so.json) | `libmpr.so` | `9d59305aaae7dfb3b741f12abf562890e9081c82f5cbd938318110fdf6fa2dc3` | `161` |
| [patch/CPAPP-B.BIN.json](patch/CPAPP-B.BIN.json) | `CPAPP-B.BIN` | `48387d8668b4ba840e2190721df3382150f0fb04c8e2c5e2f3fabc70952e29f2` | `1255` |

### Inspecting Patch Locations

Every entry in the three JSON manifests records a contiguous byte replacement (`offset` in hex from file start, replacement `hex`, and `feature` tag). **All entries are classified (`0` unclassified):**

- `hs58k`: Independent `0x0882` 5.8K oversampled (`5760×3240` → 4K/HD PAL 50p) catalog attachment, full-screen phase-detect AF with off-center coordinate translation (`0x91238A`), native 4K Focus Map margins, and long-recording link guard.
- `recording-profiles`: 5-profile Extended Format menu, frame-rate/quality rules, Photo/Direct-Rec isolation, AP→CP format tags, and CP pipeline selection.
- `open-gate`: 3.5K OG 3:2 geometry, MP4/XML metadata, native 3:2 playback, 65×31 Focus Map, EVF aspect, and rear LCD touch-tracking frame.
- `bad-pixels`: SplitEE left/right window defect-table mapping for both `0x5002` (2×2 phase-preserving) and `0x0882` 5.8K (1:1 local crop) plus calibration cache invalidation.
- `lut`: Native custom 3D-LUT menus, HAITA permissions, Custom Key Set unlocks (`Display LUT Switch` / `Select LUT`), stock `/usr/data/lut` & shared `AAA` UX layer ID preservation (via `nflasha15` symlink to `/cert/lut`), S-Log3 Base ISO 800 alignment, CP VFX MLUT driver, 124-byte non-uniform grid DMA, and S-Log3 tail-frame drain hold.
- `shared-runtime`: Resident code/data regions, CP boot loader copy, and shared runtime framework.

Feature guides reference **VA (virtual addresses)**: for `CPAPP-B.BIN`, `file_offset = VA - 0x108000`; for `appFw.so` and `libmpr.so`, map via each ELF's `PT_LOAD` segments.

---

## Optional: Built-In SSH Patch & One-Command Signing/Version Maintenance

Builds are **SSH-free by default**. On a spare test camera, you may opt into the repository's self-contained SSH patch (reuses stock Ver. 6.02 `/usr/sbin/sshd`, patches `bin/bootin.elf` and `lib/libnss_ssh.so.2` via [patch/optional-ssh/](patch/optional-ssh/) and [tools/ssh_boot_hook.S](tools/ssh_boot_hook.S) with zero hardcoded credentials):

| Optional SSH Diff Manifest | Official 6.02 Source Path | Target Output SHA-256 | Diff Runs |
| --- | --- | --- | ---: |
| [patch/optional-ssh/bootin.elf.json](patch/optional-ssh/bootin.elf.json) | `nflasha15/bin/bootin.elf` | `68a6a1c4555a50b3878ca5be85c7ddc02569fa3556ae271d15771ad177ddba0e` | `43` |
| [patch/optional-ssh/libnss_ssh.so.2.json](patch/optional-ssh/libnss_ssh.so.2.json) | `nflasha15/lib/libnss_ssh.so.2` | `0a6c8be0e1e01298a2ce174e828e70022a5d437b2c0276ed15301c3ce64d68c2` | `11` |

```sh
# 1. Patch bootin.elf + libnss_ssh.so.2 locally and generate user-chosen SHA-256 crypt hash & fresh ECDSA host key
python tools/build_optional_ssh.py prepare --base "official-6.02" --out "xavc-optional-ssh"

# 2. Inject into your local dev/nflasha15 ext2 image and verify via e2fsck -fn + 5-file SHA-256 readback
python tools/build_optional_ssh.py inject --nflasha15 "<path/to/nflasha15>" --ssh-dir "xavc-optional-ssh"
```

**One-Command Maintenance Over SSH**: Once flashed and connected on your local network, you can run [tools/ssh_maintain_version_sig.py](tools/ssh_maintain_version_sig.py) to **modify the updater signing public key (`/dev/nflasha1`) and camera report version (`/setting/updater/dat4`) in one command** without hardware rewiring (see [AGENTS_EN.md Section 5](AGENTS_EN.md#5-optional-one-command-signing-key--version-maintenance-over-ssh)):

```sh
# Read-only check of current report version & updater verifier state
python tools/ssh_maintain_version_sig.py --host <CAMERA_IP> --user service inspect

# Dry-run then apply version + signing key update in one SSH session (auto-backup + SquashFS round-trip + SFTP readback)
python tools/ssh_maintain_version_sig.py --host <CAMERA_IP> --user service apply --version 6.01 --public-key <YOUR_PUBLIC_PEM> --dry-run
python tools/ssh_maintain_version_sig.py --host <CAMERA_IP> --user service apply --version 6.01 --public-key <YOUR_PUBLIC_PEM>
```

---

## Native Android USB-C OTG Toolbox (No PC / No Root Signing, Verifier & Version Tool)

Full source code is located in **[tools/a7iv_android_tool/](tools/a7iv_android_tool/README_EN.md)**, with a precompiled pre-release APK (`A7IV-USB-Tool-v0.1-release.apk`) published under [GitHub Releases (`v0.1-release`)](https://github.com/xcsilent/a7iv-video-extensions/releases/tag/v0.1-release):

- **Core Capabilities**: Requires no Android root and no camera Fastboot mode. Connects directly via USB-C OTG for **partition backup (high-speed direct copy to camera SD card or USB streaming to phone)**, **atomic report version editing (`/setting/updater/dat4`)**, and **updater verifier / custom RSA-2048 signing public key patching & restore (`/dev/cnflasha1` in-place FAT12 diff-window commit with automatic rollback)**.
- **References & Credits**: Built with reference to the USB communication, Senser/Jiritsu handshake, and updater patching code from [Erlla/sony-a7m4-custom-firmware](https://github.com/Erlla/sony-a7m4-custom-firmware) and [ArcaneLantern/a7iv-open-gate-test](https://github.com/ArcaneLantern/a7iv-open-gate-test).

---

## Frequently Asked Questions (FAQ)

- **Why are prebuilt `BODYDATA.DAT` packages no longer hosted here?**
  To keep the repository strictly transparent and binary-free, only JSON diffs (`patch/`), source code (`src/`), and documentation are published. Use an AI agent with [AGENTS_EN.md](AGENTS_EN.md) to rebuild and package locally from your own official Sony Ver. 6.02 download.
- **Where is the Extended Format menu, how do I enable 5.8K, and how do I return to stock formats?**
  Set the mode dial to **Movie**, then go to `Menu → Shooting → Image Quality → Extended Format` or select directly from the **Main1** File Format tile. For **`5.8K>4K 1.2x` / `5.8K>HD 1.2x`**, switch the camera's **NTSC/PAL Selector** to **PAL (50p)** first. Selecting any stock **File Format** exits Extended Format immediately; switching to Photo, Direct Rec, or S&Q automatically isolates Extended Format and Log Shooting and restores them upon returning to Movie mode.
- **Where do I put `.cube` files on the SD card, and what sizes are supported?**
  Place standard **17³ or 33³ `.cube`** files in `/PRIVATE/SONY/PRO/LUT/` on your SD card, then import them via `Shooting → Image Quality → Manage User LUT` into `User1–User16`. Imported LUTs persist inside `/cert/lut` via the `/usr/data/lut -> /cert/lut` symlink across card swaps, reboots, and battery changes (when packaging locally, follow [AGENTS_EN.md](AGENTS_EN.md) to create and verify `data/lut -> /cert/lut` in `dev/nflasha15`).
- **How do I update again or revert to official Sony Ver. 6.02? (Including Optional One-Command SSH Maintenance)**
  - **Option 1 (SSH-free build)**: Set the local package header version to **`6.01`** while retaining the stock verifier so you can later install unmodified official Sony Ver. 6.02 `BODYDATA.DAT` directly via the camera menu.
  - **Option 2 (Opt-in SSH access, spare test cameras only)**: When building locally via [AGENTS_EN.md](AGENTS_EN.md), the AI agent will proactively ask whether you want to opt into SSH access. With SSH enabled, you can run [tools/ssh_maintain_version_sig.py](tools/ssh_maintain_version_sig.py) to **modify the updater signing public key (`/dev/nflasha1`) and camera report version (`/setting/updater/dat4`) in one command** (`inspect`, `set-version`, `set-sig`, `apply`, plus `--dry-run`, automatic local snapshots, and full SFTP readback verification) without hardware rewiring.
- **Do NLEs open 3.5K Open Gate (`3456×2304`) footage natively?**
  Yes. Main clips are standard 10-bit HEVC MP4 files accompanied by `M01.XML` (`<VideoLayout>` synced to `3456×2304 3:2`). DaVinci Resolve, Premiere Pro, and Final Cut Pro recognize the native 3:2 frame for flexible 16:9 horizontal or 9:16 vertical reframing.

---

## Safety Notice & Disclaimer

1. **No production use**: This is a non-profit, independent community research project provided **"AS IS"**. Flashing third-party firmware can cause boot loops, permanent bricking, calibration loss, recording dropouts, or corrupted media—even with backups. To the extent permitted by applicable law, you assume all risks of hardware damage, repair costs, data loss, and downtime.
2. **Verify recovery capability first**: Operate only on your own spare camera or with explicit owner consent. Never share calibration backups between different camera bodies. Full SD flashing updates multiple partitions plus CP NOR/eMMC—**use a fully charged genuine battery and keep power stable**. If progress stalls or errors appear, record the screen state and stop rather than repeatedly forcing flashes or pulling power/cards. [Sony Ver. 6.02 update precautions](https://www.sony.com/electronics/support/e-mount-body-ilce-7-series/ilce-7m4/software/00280505)
3. **No paid services or endorsements**: A7 IV Video Extensions is an independent research project; Sony, α, and XAVC are used solely to identify compatible devices and formats. Publishing patches, source code, and docs does **not** endorse or guarantee any paid flashing, remote recovery, or third-party warranty service. Verify anyone claiming affiliation before paying or handing over hardware.

---

## Credits

Thanks to the authors and contributors of the following open projects whose research made this work possible:

| Project | Reference / Contribution |
| --- | --- |
| [Erlla/sony-a7m4-custom-firmware](https://github.com/Erlla/sony-a7m4-custom-firmware/tree/79c3663b1ac4fda98047c2c4f5769b9d60d25920) | Firmware unpacking, FAT handling, custom update packaging tools, verifier patching, and official 6.02 reference checks. [Upstream License](https://github.com/Erlla/sony-a7m4-custom-firmware/blob/79c3663b1ac4fda98047c2c4f5769b9d60d25920/LICENSE) |
| [ArcaneLantern/a7iv-open-gate-test](https://github.com/ArcaneLantern/a7iv-open-gate-test/tree/2f2a02190808797a01b31a27d5eb17cfea3d4820) | α7 IV 23.98p / 25p Open Gate research, non-standard frame buffer/muxing reference, and readout comparison figures. [Upstream License](https://github.com/ArcaneLantern/a7iv-open-gate-test/blob/2f2a02190808797a01b31a27d5eb17cfea3d4820/LICENSE) |
| [YuuLuo/a7c2-camera-tools](https://github.com/YuuLuo/a7c2-camera-tools) | Research and ideas for Fastboot-free installation workflows. |
| [DavidBuchanan314/ILCE-7M4-RE](https://github.com/DavidBuchanan314/ILCE-7M4-RE) | Serial boot, RP2040 bridge, Fastboot payload, and eMMC access. |
| [DavidBuchanan314/fwtool.py](https://github.com/DavidBuchanan314/fwtool.py) & [ma1co/fwtool.py](https://github.com/ma1co/fwtool.py) | Firmware container format and unpacking techniques. |
| [ma1co/Sony-PMCA-RE](https://github.com/ma1co/Sony-PMCA-RE) | Sony camera protocol and firmware research. |
| [q19032/Sony-firmware-unpacker](https://github.com/q19032/Sony-firmware-unpacker) | Firmware decryption and key derivation research. |
| [DavidBuchanan314/Sony-ILCE-7M4-Linux](https://github.com/DavidBuchanan314/Sony-ILCE-7M4-Linux) | Platform Linux reference source. |
| [Sony ILCE-7M4 OSS & Linux kernel contributors](https://oss.sony.net/Products/Linux/DI/ILCE-7M4_Ver600.html) | Sony ILCE-7M4 Ver. 6.00 open-source kernel release (IPC, DMA, and memory mapping reference). |

---

## License

The source code, rebuild script, JSON patch manifests, and documentation in this repository are licensed under the **[Apache License 2.0](LICENSE)**. This license does not grant permission to use project or contributor names for endorsement, and does not cover original Sony firmware binaries (which remain the property of their respective copyright holders).

---

## Support & Sponsor / Buy Me a Coffee

All reverse-engineering notes, JSON patch manifests, source code, and build documentation in this repository are **completely free and open-source**. If **A7 IV Video Extensions** (Full-Frame 4K60, 5.8K oversampling, 3.5K Open Gate, native custom 3D-LUTs, Android USB toolbox, etc.) has been helpful to your workflow or research, feel free to buy the author a coffee to support ongoing firmware analysis, hardware testing, and maintenance.

> Sponsorship is entirely voluntary, does not gate any open-source feature, and does not constitute paid flashing, remote recovery, or commercial warranty services. Thank you for your support!

<table>
  <tr>
    <td align="center">
      <img src="assets/sponsor-wechat.jpg" alt="WeChat Pay QR Code" width="220" /><br />
      <b>WeChat Pay（微信支付）</b>
    </td>
    <td align="center">
      <img src="assets/sponsor-alipay.jpg" alt="Alipay QR Code" width="220" /><br />
      <b>Alipay（支付宝）</b>
    </td>
  </tr>
</table>
