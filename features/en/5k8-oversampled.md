# XAVC HS 5.8K Oversampled (5.8Kto4K / 5.8KtoHD, PAL 50p)

[简体中文](../5k8-oversampled.md) | English | [Back to README](../../README_EN.md)

The **5.8K Oversampled** modes use an independent `0x0882` (`5760×3240`, 16:9) high-resolution pipeline in **PAL 50p** to oversample into **3840×2160 (UHD HEVC)** and **1920×1080 (XAVC S-I HD All-Intra)**, delivering wider field of view, sharper oversampled detail, and native 4K-aligned AF / Focus Map behavior.

## Extended Profiles Overview

| Menu Name | HUD Label | Base Codec | Target Output | Standard & Frame Rate |
| --- | --- | --- | --- | --- |
| **`XAVC HS 5.8Kto4K`** | `4K 5.8K` | XAVC HS 4K (10-bit HEVC) | `3840×2160` (16:9, oversampled from `5760×3240`) | PAL 50p |
| **`XAVC HS 5.8KtoHD`** | `HD 5.8K` | XAVC S-I HD (H.264 All-Intra) | `1920×1080` (16:9, oversampled from `5760×3240`) | PAL 50p |

## Shooter Guide & Practical Notes

- **PAL 50p Requirement**: Both 5.8K profiles are active in **PAL (50p)** mode. Set the camera's **NTSC/PAL Selector** to PAL, switch the mode dial to **Movie**, and choose `XAVC HS 5.8Kto4K` or `XAVC HS 5.8KtoHD` under `Menu → Shooting → Image Quality → Extended Format`.
- **AF, Focus Map & LUTs**: Supports full-frame phase-detect AF and native 4K Focus Map margins, and works concurrently with S-Log3 and native custom 3D-LUT monitoring or PPLUT direct output.
- **Media Recommendation**: Use a V60/V90 SD card or CFexpress Type A card for `5.8Kto4K`, and a V90 or CFexpress Type A card for high-bitrate All-Intra `5.8KtoHD`.

## Patch Locations & Implementation Summary

| Component & Location | Role & Details |
| --- | --- |
| `appFw.so` · `ap_ext_menu.c` (`ITEM_58K_4K = 5597`, `ITEM_58K_HD = 5598`) | Extends the Zero-UXC Extended Format submenu with both 5.8K entries (5 extended profiles total), signaling `0xA9` (5.8Kto4K) and `0xAA` (5.8KtoHD) via `0x4000` while retaining Photo / Direct-Rec isolation. |
| `CPAPP-B.BIN` · `hs58k_catalog.c`, `hs58k_hooks.S` (VA `0x255988`, `0x255FE4`, `0x2562E4`, `0x89B9EA`, `0xA24E68`, `0xC98314`) | Dynamically attaches an independent row-30 `0x0882` (`5760×3240`) catalog entry without altering stock entries 0..29 or the `0x5002` profiles. |
| `CPAPP-B.BIN` · VA `0x457C9C`, `0x93D37A`, `0x9452C4` | Configures dedicated `0x0882` AF timing, full-screen phase-detect AF coverage, and native 4K Focus Map margins (`[3, 2, 74, 41]`). |
| `CPAPP-B.BIN` · VA `0x3459BC` | `0x0882`-scoped long-recording link exception guard preventing stalls or unexpected resets during extended recording. |

**Validation Scope**: Development hardware tests verified zero-defect 648-frame `5760×3240 → 3840×2160` 50p recording, full-screen phase-detect AF, native 4K Focus Map alignment, and concurrent custom 3D-LUTs; full offline Unicorn regressions and strict section budgets passed. Extended multi-minute thermal stability should still be verified on your spare test body.
