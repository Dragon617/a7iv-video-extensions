# Release Notes

[简体中文](CHANGELOG.md) | English

> **Distribution Policy**: This repository **does NOT distribute prebuilt `BODYDATA.DAT` firmware packages**. Only classified JSON patch manifests ([patch/](patch/)), open `main`-branch source code ([src/](src/README_EN.md)), and technical documentation ([docs/technical/en/](docs/technical/en/README.md)) are published. Use an AI agent following [AGENTS_EN.md](AGENTS_EN.md) to rebuild the three components offline from your own official Sony Ver. 6.02 download and package a full SD update locally.

---

## 5.8K Oversampled 4K/HD 50p Completed (2026-12-13)

Targets **Sony α7 IV (ILCE-7M4) official firmware Ver. 6.02**. **Core 5.8K/50p oversampled (`0x0882`, `5760×3240` → 4K/HD) development is complete and merged into `main`**, accompanied by open source code, classified JSON diffs, 5.8K feature documentation, and complete removal of prebuilt `BODYDATA.DAT` distribution in favor of the AI-agent-assisted local build workflow.

### Key Updates

1. **Added 5.8K Oversampled Extended Profiles (PAL 50p)**:
   - **`XAVC HS 5.8Kto4K`** (HUD `4K 5.8K`, 10-bit HEVC `3840×2160` oversampled from `5760×3240`);
   - **`XAVC HS 5.8KtoHD`** (HUD `HD 5.8K`, XAVC S-I HD All-Intra `1920×1080` oversampled from `5760×3240`);
   - Independent row-30 `0x0882` catalog attachment (preserving stock entries 0..29), full-screen phase-detect AF, native 4K Focus Map margins (`0x9452C4`), and `0x0882`-scoped long-recording link exception guard (`0x3459BC`); CP section budgets balanced to `.text = 6240/7712 (80.9%)`, `.stream = 13036/15344 (85.0%)` with strict budget audit passing.
2. **Published Complete 5.8K Source & Offline Regression Tests**:
   - Added `hs58k_catalog.c/.h`, `hs58k_hooks.S`, and `hs58k50_geometry.py` under [src/cp/](src/cp/) plus targeted 5.8K offline regression suites under [src/tests/](src/tests/).
3. **Removed Prebuilt DAT Packages & Unified AI-Assisted Local Build**:
   - Removed all prebuilt `BODYDATA.DAT` release tables and instructions; standardized on local `patch/apply.py` rebuild + [AGENTS_EN.md](AGENTS_EN.md) AI-agent-assisted packaging.

### Core Component Checksums (Fully Classified, 0 Unclassified, Verified via `patch/apply.py`)

| Diff Manifest | Output Component | Output SHA-256 | Diff Runs |
| --- | --- | --- | ---: |
| [patch/CPAPP-B.BIN.json](patch/CPAPP-B.BIN.json) | `CPAPP-B.BIN` | `6590543d3d89cab35728827f303e340c64a381521d967e7ac19dedb258bb2e03` | `1177` |
| [patch/appFw.so.json](patch/appFw.so.json) | `appFw.so` | `400462a62c65bb85d18a02230a801acf4d786748dae6e4e607eeef7a2300b5d8` | `841` |
| [patch/libmpr.so.json](patch/libmpr.so.json) | `libmpr.so` | `9d59305aaae7dfb3b741f12abf562890e9081c82f5cbd938318110fdf6fa2dc3` | `161` |

---

## XAVC 6.03-beta2 (2026-12-08)

Merged two stability fix sets on top of the initial release, published bilingual technical manuals, and open-sourced the `main` branch:

1. **Breathing Compensation / Zoom Rect Reconfiguration Fix (CP `SplitEE`)**: Populated SplitEE L2 main descriptors during runtime geometry reconfiguration.
2. **Photo Mode / Direct-Rec Isolation & S-Log3 Tail-Frame Drain Fix (AP + CP)**:
   - Disabled Extended Format and Log Shooting in Photo mode and Direct Rec;
   - Preserved the `0x4000` tag across the Movie-to-Still `pre-0x3003` transition with lazy restore before `0x4063/0x40A2` & `0x40A3`;
   - Held VFX MLUT routing via per-frame `a9` across draining S-Log3 tail frames.

- **Historical Component SHA-256**:
  - `CPAPP-B.BIN`: `a9431ae69b98137afbb41ef093c16783433edaba8b0b884ca3c1a9c74a75c437`
  - `appFw.so`: `e7565081344ea1dfe4928bbda8d13f26114363b99c68e54a54fa3a50ca87dca2`
  - `libmpr.so`: `9d59305aaae7dfb3b741f12abf562890e9081c82f5cbd938318110fdf6fa2dc3`

---

## XAVC 6.03 (2026-12-05, Initial Public Release)

Targets **Sony α7 IV (ILCE-7M4) official firmware Ver. 6.02**. Included the three extended recording formats (XAVC HS 4K Full / XAVC HS 3.5K OG / XAVC S 3.5K HD), extended-format bad-pixel mapping, and native custom 3D-LUT support.

- **Historical Component SHA-256**:
  - `CPAPP-B.BIN`: `10bdecdd989b7ff0aa0f8f43c538ac2b23d73668f9742257814fe25e94c63476`
  - `appFw.so`: `7c7a85ba94e6a59ffd7f72c09dcab0bff8b1625a525e21040e78cb0dabb5e6cc`
  - `libmpr.so`: `9d59305aaae7dfb3b741f12abf562890e9081c82f5cbd938318110fdf6fa2dc3`

### Current Verification Status

| Area | Verified (Dev Hardware / Offline) | Ongoing Verification |
| --- | --- | --- |
| **Offline Rebuild & Budget Gates** | Byte-exact `patch/apply.py` rebuild from official 6.02 (`0` unclassified); CP/AP Unicorn, dual-ASLR QEMU, and `--strict-budget` all pass | User self-built full SD installs & `6.01 → official 6.02` return path |
| **XAVC HS 5.8K Oversampled** | Zero-defect 648-frame `5760×3240 → 3840×2160` PAL 50p recording, full-screen phase-detect AF, native 4K Focus Map margins, long-rec link guard, and concurrent custom LUTs | Multi-minute thermal endurance & full mode-switch stress checks |
| **XAVC HS 4K Full** | Decodable UHD HEVC clips (incl. 270-frame dark sample); dual-screen live view, half-press AF, Breathing Compensation, S-Log3 dual-gamut, and LUT monitoring | Independent 59.94p/50p exposure cadence, quantified horizontal FOV vs. stock FF 4K30, long-recording stability |
| **XAVC HS 3.5K OG** | `3456×2304` recording, native 3:2 in-camera playback, `<VideoLayout>` XML sync, 65×31 full-height Focus Map, 3:2 EVF framing, and rear LCD touch-tracking frame | Updated proxy aspect ratio check, auto-return to rear LCD after stop, long-recording stability |
| **XAVC S 3.5K HD** | All three recording settings (50M 4:2:2 10-bit / 50M 4:2:0 8-bit / 25M 4:2:0 8-bit) recording & playback | Long-recording stability |
| **Extended Bad-Pixel Mapping** | Zero over-threshold fixed hot pixels across 270 dark frames at ISO 3200 in 4K Full and 3.5K HD | Dedicated 3.5K OG dark-frame stats; live refresh after in-camera Pixel Mapping |
| **Native Custom 3D-LUT** | `.cube` import, S-Log3 Base ISO 800, recording/monitoring split, MP4 `SONYBCUB` embedding, direct-output user LUT luminance (identity slope `0.996`, ASTIA MAE `0.43%`), S-Log3 tail-frame drain hold, and cold-boot auto-restore | Live color-chart comparison for the PPLUT `S-Gamut3` user slot |

See feature guides for shooting instructions and patch locations: [Extended Format](features/en/extended-format.md) · [5.8K Oversampled](features/en/5k8-oversampled.md) · [4K Full](features/en/4k-full.md) · [Open Gate](features/en/open-gate.md) · [3.5K HD](features/en/3k5-hd.md) · [Bad Pixels](features/en/bad-pixels.md) · [Custom LUT](features/en/custom-lut.md).
