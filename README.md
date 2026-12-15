# A7 IV Video Extensions

简体中文 | [English](README_EN.md)

> [!WARNING]
> **禁止在工作机上刷入本固件。** 凡承担商业拍摄、客户交付、直播或任何不可中断任务的机身，请勿安装。仅在能够接受永久损坏的备用测试机上使用。刷写实验性固件存在循环重启、无法开机（变砖）、录像中断或素材丢失风险，详读文末[安全须知与免责声明](#安全须知与免责声明)。

面向 **Sony α7 IV（ILCE-7M4，基于官方固件 Ver. 6.02）** 的视频功能扩展项目，现已**完成 5.8K 超采样 4K/HD 50p 核心代码开发并合入主分支**，完整支持五档扩展录制格式（**`5.8K>4K 1.2x` / `5.8K>HD 1.2x` / `3.5K>4K FF` / `3.5K OG` / `3.5K>HD FF`**）、Main1 扩展格式瓷贴与主标签快速选档、扩展格式坏点校正及原生自定义 3D-LUT。

**本仓库不分发任何预构建的 `BODYDATA.DAT` 固件包，仅公开全分类 JSON 差分、完整主分支源码与技术文档。** 用户需自备 Sony 官方 Ver. 6.02 固件原件，通过零依赖的 [patch/apply.py](patch/apply.py) 在本地离线重建补丁组件，并借助 AI 智能体按 [AGENTS.md](AGENTS.md) 辅助完成备份、本地全量 SD 封装与安全刷入。

---

## 核心功能一览

| 功能 | 拍摄体验与成片变化 | 摄影上手与补丁细节 |
| --- | --- | --- |
| **扩展格式菜单与 Main1 集成** | 电影模式新增独立「扩展格式」菜单（共 5 档）、Main1 主界面扩展格式瓷贴及主标签文件格式列表自动合并；支持冷开机恢复，切回原厂格式自动退出，照片 / 直接录像 / S&Q / 延时摄影严格隔离 | [选档、切换与开机恢复](features/extended-format.md) |
| **XAVC 5.8K 超采样** | **全新完成**：经独立 `0x0882` 管线以 `5760×3240`（约 **`1.22×` 裁切**，显著宽于原厂 S35 `1.5×`）超采样录制 **3840×2160 HEVC（`XAVC HS 5.8K>4K 1.2x`）** 与 **1920×1080 H.264（`XAVC S 5.8K>HD 1.2x`）** PAL 50p，支持全屏对焦、原生 4K 焦点图、**1:1 SplitEE 动态坏点补偿**、跨模式缓存键防碰撞与长录异常防护 | [5.8K 超采样录制指南](features/5k8-oversampled.md) |
| **XAVC HS 4K Full** | 经 `0x5002` 路径录制 **3840×2160（16:9，HEVC）**，支持 PAL 50p / NTSC 59.94p，支持呼吸效应补偿与自定义 LUT | [4K 录制与实测边界](features/4k-full.md) |
| **XAVC HS 3.5K OG** | **3456×2304（3:2，HEVC）** Open Gate 主录，支持 3:2 后屏/目镜取景、机内 3:2 满屏回放、XML 同步、65×31 全高焦点图与后屏触摸跟踪框 | [Open Gate 拍摄、构图与回放](features/open-gate.md) |
| **XAVC S 3.5K HD** | 由 3.5K 路径缩放输出 **1920×1080（16:9，H.264）** 50p / 59.94p，三档记录设置开箱即用 | [HD 直出录制](features/3k5-hd.md) |
| **扩展格式坏点校正** | 覆盖全部 5 档扩展格式（`0x0882` 5.8K 1:1 裁剪 + `0x5002` 2×2 保相位投影），自动映射本机出厂与用户校准表消除暗部固定亮点 | [暗场实测与坏点映射](features/bad-pixels.md) |
| **原生自定义 3D-LUT** | 支持导入 `.cube`（User1–User16）与内置 s709 / 709(800%)，涵盖 Log 监看分流、MP4 内嵌 LUT、PPLUT 烘焙直出、Base ISO 800 对齐、S-Log3 尾帧排空保护与开机自动恢复 | [LUT 导入、监看与直出指南](features/custom-lut.md) |

> 想深入了解 AP/CP 协议、零 UXC 菜单注入、5.8K / `0x5002` SplitEE 管线、3:2 Open Gate 六环全链路、坏点重投影、硬件 17³ VFX MLUT、ISP 多路输出与离线仿真验证，请阅读 **[核心代码实现原理与管线手册（docs/technical/）](docs/technical/README.md)**（共 10 篇专题，均含 Mermaid 过程架构图）或直接查阅 **[主分支完整源码（src/）](src/README.md)**。

### 理论传感器读出时间对照

下图按传感器有效行数和行时计算各录制模式的理论读出时间（尚未经独立实测）。以 59.94p 为例，原生 S35 4K 约为 12.99 ms，本项目的 4K Full、3.5K OG 和 3.5K HD 均约为 11.55 ms。图中下半部分 4K / 5.7K Open Gate 数据来自 ArcaneLantern 项目供对照。

![Sony α7 IV 原生与扩展录制模式的理论读出时间对照表](./assets/a7iv-recording-mode-readout-times.jpg)

### 实拍画质对比：3.5K 全幅（1.00×）vs. 5.8K 超采（1.22×）

同机位 4K 50p HEVC 4:2:2 10-bit 无损原帧按相同主体大小对齐（200% 点对点放大），小字与正文边缘强度提升 **+15.0% ～ +25.7%**（完整裁切比例对照与视场对比图见 [5.8K 超采样指南](features/5k8-oversampled.md)）：

![3.5K 全幅与 5.8K 超采 200% 无损细节对比](./assets/3k5-vs-5k8-detail-comparison.png)

### 仓库目录结构

```text
a7iv-video-extensions/
├── README.md / README_EN.md       # 项目首页、智能体构建流程与离线重建指南
├── AGENTS.md / AGENTS_EN.md       # AI 智能体辅助构建与安全上机规程
├── CHANGELOG.md / CHANGELOG_EN.md # 版本演进、组件哈希与验证状态
├── assets/                        # 图表与静态资源
├── features/                      # 面向摄影师的功能上手指南（含 en/ 英文版）
├── docs/technical/                # 面向开发者的核心代码实现原理与过程架构图（含 en/ 英文版）
├── src/                           # 稳定主分支核心源码（AP/CP 含 5.8K、构建脚本、离线回归测试）
├── tools/                         # 可选开放 SSH 注入工具、SSH 一键维护脚本与 Android USB-C OTG 工具箱（a7iv_android_tool/）
└── patch/                         # 零依赖重建脚本 apply.py、主线全分类 JSON 差分及 optional-ssh/ 可选 SSH 补丁 JSON
```

---

## 使用智能体辅助本地构建与部署（唯一推荐方式）

本仓库不提供任何预打包的 `BODYDATA.DAT`。推荐使用 **Codex、WorkBuddy 或 Antigravity** 打开本仓库，直接将以下提示发给智能体，由智能体严格按 [AGENTS.md](AGENTS.md) 逐步核验并协助您基于官方 6.02 自行构建并部署。**所有机身实操与设备写入均由使用者本人确认并手动执行。**

> 请先完整阅读 `README.md`、`AGENTS.md`、`CHANGELOG.md` 以及 Erlla 固定版本的备份、全量固件构建与校验器 patch 文档。先向我说明风险、确认这是备用测试机，并询问我是否具备 Multi 刷机硬件（若无硬件，请明确说明风险并征得我同意后再继续）。然后协助我完成本机分区备份与双份哈希核验；再协助我从官方 6.02 提取原件、运行 `python patch/apply.py` 重建三份核心组件并逐项核对 SHA-256，由我选择构建「常规 6.03」或「回官方 6.01」全量 SD 包，并主动询问我是否选择通过本仓库内置的 `tools/build_optional_ssh.py` 加入开放 SSH 功能（说明开启后可用 `tools/ssh_maintain_version_sig.py` 一键修改签名与版本号）；说明公版证书与私有签名证书的区别并由我选定，最后指导完成本地封包（含 `dev/nflasha15` 的 `data/lut -> /cert/lut` 软链创建与校验）、校验器 patch、验签核对与一步 SD 刷入和冷启动测试。任何写入操作前都必须先列出改动范围等我确认。

### 智能体辅助构建四步总览

1. **先备份再动机身**：优先使用 Multi 接口刷机线 + RP2040-Zero 启动桥 + Fastboot 备份完整 eMMC、`boot0`、`boot1`、分区表及物理 CP NOR，并做离线副本哈希对照；无 Multi 硬件时，经风险告知与明确同意后按 Erlla 文档完成当前条件下可获取的分区备份。[Agent 操作规程](AGENTS.md)
2. **基于官方 6.02 本地离线重建组件**：按下方步骤从用户自备的 Sony 官方 6.02 提取三个原件并运行 `python patch/apply.py` 生成目标 `appFw.so`、`libmpr.so` 与 `CPAPP-B.BIN`（或由 `src/` 自行交叉编译），逐字节核对输出 SHA-256。
3. **本地封装全量 `BODYDATA.DAT`（含 `nflasha15` LUT 软链与可选开放 SSH）并完成校验器 patch**：参照 [Erlla 固定版本](https://github.com/Erlla/sony-a7m4-custom-firmware/tree/79c3663b1ac4fda98047c2c4f5769b9d60d25920) 文档封装完整 SD 包（常规 `6.03` 或便于退回官方 6.02 的 `6.01`），强制在 `dev/nflasha15` 创建并校验 `data/lut -> /cert/lut` 软链（严禁改动 `dev/nflasha12`）；默认不含 SSH，若用户在智能体提醒后选择加入开放 SSH，则直接使用本仓库内置的 [tools/build_optional_ssh.py](tools/build_optional_ssh.py) 注入并校验；最后由用户选定公版/私有签名证书完成签名与校验器 patch。
4. **一步刷入并冷启动验收**：将校验无误的本地 `BODYDATA.DAT` 拷入备用 SD 卡根目录，通过相机菜单「设置 → 设置选项 → 版本 → 软件更新」一步刷入。更新结束后**正常关机、断开所有外接供电、拆装电池冷重启**，再用备用卡验证各项功能。

---

## 在电脑上离线核验与重建组件（无需连接相机）

任何读者都可以仅凭 Python 3（零第三方依赖）与官方 **Ver. 6.02** 原件在电脑上独立复现本次发布的三个核心组件（完整包含 5.8K 超采样、4K Full、3.5K OG、3.5K HD、坏点校正与自定义 3D-LUT）：

1. 从 [Sony 官方支持页](https://www.sony.com/electronics/support/e-mount-body-ilce-7-series/ilce-7m4/software/00280505) 下载 ILCE-7M4 **Ver. 6.02** `BODYDATA.DAT`（官方大小 `757,480,856` 字节）。
2. 参照 [Erlla 6.02 原件提取说明](https://github.com/Erlla/sony-a7m4-custom-firmware/blob/79c3663b1ac4fda98047c2c4f5769b9d60d25920/methods/03-fl2-fl3/README.md) 中的 `decode` 与 `extract-target` 离线提取 `appFw.so` 和 `CPAPP-B.BIN`。
3. 从同一明文镜像的 `0700_part_image/dev/nflasha15` 分区以只读方式提取 `lib/libmpr.so`（可用 7-Zip、Linux `debugfs` 或 Python `dissect.extfs`）。将三个原件放入同一目录（或保留下表子路径）并核对输入 SHA-256：

| 官方 6.02 提取路径 | 输入 SHA-256 |
| --- | --- |
| `nflasha15/lib/appFw.so` | `1e1b9202eaa69198f20df03dbfdab2f103b206cc4ebcd2e7bd817e6a710018a2` |
| `nflasha15/lib/libmpr.so` | `1a7a8007828810f948eb4fb95b9a269176355553a69977f6d8f2ae59516f5532` |
| `nflasha8/CPAPP-B.BIN` | `7b9b137d696e5972d20db7f9119076172ed8e0730805d7f0b4c31b87689e2c2b` |

在仓库根目录执行（`--out` 须为不存在的新目录）：

```sh
python patch/apply.py --base "official-6.02" --out "xavc-patched-components"
```

脚本会校验输入原件、按偏移应用差分并校验全部输出哈希。通过后输出如下三份文件（当前主线 **5.8K 完整版**，亦可通过 [src/](src/README.md) 自行交叉编译复现）：

| 差分清单 | 输出组件 | 输出 SHA-256 | 差分项数 |
| --- | --- | --- | ---: |
| [patch/appFw.so.json](patch/appFw.so.json) | `appFw.so` | `09a408a997a4efec9bc4c86010a5e3bed580f217de4cad785d43d19852333342` | `870` |
| [patch/libmpr.so.json](patch/libmpr.so.json) | `libmpr.so` | `9d59305aaae7dfb3b741f12abf562890e9081c82f5cbd938318110fdf6fa2dc3` | `161` |
| [patch/CPAPP-B.BIN.json](patch/CPAPP-B.BIN.json) | `CPAPP-B.BIN` | `48387d8668b4ba840e2190721df3382150f0fb04c8e2c5e2f3fabc70952e29f2` | `1255` |

### 如何审阅 JSON 补丁位置

三份 JSON 差分中的每一项均记录一段连续字节替换（`offset` 为相对原文件起始的十六进制偏移，`hex` 为新字节，`feature` 为功能分类），**已全部分类，无未归类项**：

- `hs58k`：5.8K 超采样（`0x0882`，`5760×3240` → 4K/HD 50p）独立目录挂载、全屏相位对焦与离中心坐标映射（`0x91238A`）、原生 4K 焦点图留白与长录链路防护。
- `recording-profiles`：五档扩展格式菜单、帧率/画质配置、照片/直接录像隔离、AP→CP 标记传递与 CP 管线选档。
- `open-gate`：3.5K OG 3:2 几何、MP4/XML 封装、机内回放、全高焦点图、目镜比例与后屏触摸跟踪框。
- `bad-pixels`：`0x5002`（2×2 保相位）与 `0x0882` 5.8K（1:1 裁剪）SplitEE 左右窗口静态坏点映射与校准缓存失效。
- `lut`：原生自定义 3D-LUT 菜单、HAITA、自定键「显示LUT开关 / 选择LUT」解锁、保留原厂 `/usr/data/lut` 与共享 `AAA` 图层 ID（经 `nflasha15` 软链至 `/cert/lut`）、S-Log3 Base ISO 800 同步、CP 硬件驱动、124 B 采样网格配置与尾帧排空保护。
- `shared-runtime`：扩展代码/数据段、CP 启动搬运装载与公用运行态框架。

各功能页中的补丁表均以 **VA（虚拟地址）** 标出关键位置：`CPAPP-B.BIN` 按 `文件偏移 = VA - 0x108000` 换算，`appFw.so` / `libmpr.so` 按各自 ELF `PT_LOAD` 段换算。

---

## 可选：加入开放 SSH 补丁与一键修改签名/版本号

默认构建为**无 SSH 纯净版**；若目标机身是备用测试机，用户可在本地封装时按需选择加入本仓库内置的开放 SSH 补丁（复用官方 6.02 内置 `/usr/sbin/sshd`，通过 [patch/optional-ssh/](patch/optional-ssh/) 与 [tools/ssh_boot_hook.S](tools/ssh_boot_hook.S) 补丁 `bin/bootin.elf` 与 `lib/libnss_ssh.so.2`，零硬编码密码/密钥）：

| 可选 SSH 差分清单 | 原厂 6.02 输入路径 | 目标输出 SHA-256 | 差分项数 |
| --- | --- | --- | ---: |
| [patch/optional-ssh/bootin.elf.json](patch/optional-ssh/bootin.elf.json) | `nflasha15/bin/bootin.elf` | `68a6a1c4555a50b3878ca5be85c7ddc02569fa3556ae271d15771ad177ddba0e` | `43` |
| [patch/optional-ssh/libnss_ssh.so.2.json](patch/optional-ssh/libnss_ssh.so.2.json) | `nflasha15/lib/libnss_ssh.so.2` | `0a6c8be0e1e01298a2ce174e828e70022a5d437b2c0276ed15301c3ce64d68c2` | `11` |

```sh
# 1. 本地生成补丁组件、自定密码 SHA-256 哈希与独立 ECDSA 主机密钥（交互输入密码，不落盘明文）
python tools/build_optional_ssh.py prepare --base "official-6.02" --out "xavc-optional-ssh"

# 2. 注入本地 dev/nflasha15 镜像，并自动跑 e2fsck -fn 与 5 文件全量 SHA-256 回读校验
python tools/build_optional_ssh.py inject --nflasha15 "<path/to/nflasha15>" --ssh-dir "xavc-optional-ssh"
```

**开启开放 SSH 后的一键维护能力**：刷入并冷启动连网后，无需再拆机接线，可直接运行 [tools/ssh_maintain_version_sig.py](tools/ssh_maintain_version_sig.py) **一键修改固件签名校验器公钥（`/dev/nflasha1`）与机身显示版本号（`/setting/updater/dat4`）**（完整命令与安全检查见 [AGENTS.md 第五节](AGENTS.md#五可选开放-ssh-后一键修改固件签名与版本号)）：

```sh
# 只读检查当前版本号与校验器状态
python tools/ssh_maintain_version_sig.py --host <CAMERA_IP> --user service inspect

# 预演并一键修改版本号与签名公钥（自动备份 + SquashFS 往返校验 + SFTP 回读校验）
python tools/ssh_maintain_version_sig.py --host <CAMERA_IP> --user service apply --version 6.01 --public-key <YOUR_PUBLIC_PEM> --dry-run
python tools/ssh_maintain_version_sig.py --host <CAMERA_IP> --user service apply --version 6.01 --public-key <YOUR_PUBLIC_PEM>
```

---

## Android USB-C OTG 工具箱（免电脑 / 免 Root 修改签名、校验器与版本号）

源码位于 **[tools/a7iv_android_tool/](tools/a7iv_android_tool/README.md)**，预编译测试版 APK（`A7IV-USB-Tool-v0.1-release.apk`）发布于本仓库 [GitHub Releases (`v0.1-release` 预发布)](https://github.com/xcsilent/a7iv-video-extensions/releases/tag/v0.1-release)：

- **核心能力**：无需手机 Root、无需相机进 Fastboot，通过 USB-C OTG 直连机身完成 **分区读回备份（高速直写相机 SD 卡 / USB 流式读回手机）**、**固件版本号修改（`/setting/updater/dat4` 原子写入）** 以及 **更新器校验器与 RSA-2048 签名公钥修改/还原（`/dev/cnflasha1` 原地 FAT12 差异窗口提交 + 失败自动回滚）**。
- **参考与致谢**：本工具箱的 USB 通信、Senser/Jiritsu 握手及更新器校验器补丁逻辑参考了 [Erlla/sony-a7m4-custom-firmware](https://github.com/Erlla/sony-a7m4-custom-firmware) 与 [ArcaneLantern/a7iv-open-gate-test](https://github.com/ArcaneLantern/a7iv-open-gate-test) 仓库构建。

---

## 常见使用问题（FAQ）

- **为什么不再直接提供 `BODYDATA.DAT` 固件包下载？**
  为确保透明合规与降低传播风险，本仓库仅公开纯补丁差分（`patch/*.json`）、开源代码（`src/`）与构建文档，不分发任何含官方固件二进制的 `BODYDATA.DAT`。读者可在智能体辅助下，基于自己下载的 Sony 官方 6.02 完整离线复现并签名封装。
- **「扩展格式」菜单在哪里？怎么开启 5.8K 超采样？怎么退回原厂格式？**
  将模式拨盘拨到「电影（Movie）」，在拍摄菜单的「图像质量 → 文件格式」同级即可看到「扩展格式」，也可以直接在「主（Main1）」界面点击文件格式瓷贴快速切换。其中 **`5.8K>4K 1.2x` / `5.8K>HD 1.2x`** 需先将机身切换为 **PAL 制式（50p）**。任选原厂「文件格式」（如 XAVC S 4K / XAVC HS 4K）即可退出扩展格式；切到照片、直接录像或 S&Q 模式时扩展格式与 Log 拍摄会自动隔离关闭，切回电影模式自动恢复。
- **自定义 `.cube` 文件要放在 SD 卡哪里？支持什么尺寸？**
  放在 SD 卡的 `/PRIVATE/SONY/PRO/LUT/` 目录，通过机身菜单「管理用户 LUT」导入至 `User1–User16`（导入后经 `/usr/data/lut -> /cert/lut` 持久化保存于机身 `/cert/lut`，换卡或关机重启不会丢失；本地封包时须按 [AGENTS.md](AGENTS.md) 在 `dev/nflasha15` 中创建并校验该符号链接）。支持标准 17³ / 33³ `.cube` 文件，机身会自动转为内部 17³ 硬件表。
- **自己构建的全量包如何便于后续升级或退回 Sony 官方 6.02？（含可选 SSH 一键维护）**
  - **方式一（无 SSH 纯净版）**：在自行打包全量 `BODYDATA.DAT` 时，将包头版本设为 **`6.01`** 并保留原厂更新校验器（回官方变体）；因机身显示版本低于官方 6.02，后续可直接通过相机菜单安装未修改的 Sony 官方 6.02。
  - **方式二（可选加入开放 SSH，推荐备用测试机）**：按 [AGENTS.md](AGENTS.md) 本地构建时，智能体会主动询问是否选择加入开放 SSH 功能。开启后，无需再次拆机接线，即可直接运行本仓库内置的 [tools/ssh_maintain_version_sig.py](tools/ssh_maintain_version_sig.py) **一键修改固件签名校验器公钥（`/dev/nflasha1`）与机身显示版本号（`/setting/updater/dat4`）**（支持 `inspect`、`set-version`、`set-sig`、`apply` 与 `--dry-run` 预演，写前自动本地备份，写后全量 SFTP 回读校验）。
- **3.5K Open Gate 的 3456×2304 素材剪辑软件能直接打开吗？**
  主文件为标准 10-bit HEVC（H.265）MP4，附带原厂 `M01.XML`（`<VideoLayout>` 已同步为 `3456×2304 3:2`），DaVinci Resolve、Premiere Pro、Final Cut Pro 等均按 3:2 画幅直接识别，可在时间线中自由裁切为 16:9 横屏或 9:16 竖屏。

---

## 安全须知与免责声明

1. **禁止工作机使用**：本项目为非营利独立研究项目，按现状提供。刷写第三方固件可能导致循环重启、永久无法开机（变砖）、校准数据丢失、拍摄中断或素材损坏；即使持有备份亦不能保证救回。在适用法律允许的范围内，刷写和使用产生的一切设备损坏、维修费用、素材丢失与误工后果由使用者自行承担。
2. **先确认恢复能力再刷机**：仅在自有设备或经所有者明确同意的备用机上操作。不同机身校准数据互不通用，切勿混用他人备份。写入全量包涉及多个分区及 CP NOR / eMMC 同步，**全程务必保证原厂满电电池供电稳定**；若进度停滞或异常，先保留屏幕提示与日志，切勿反复强刷或贸然拔电拔卡。[Sony 官方 6.02 更新注意事项](https://www.sony.com/electronics/support/e-mount-body-ilce-7-series/ilce-7m4/software/00280505)
3. **第三方与防冒名声明**：A7 IV Video Extensions 是独立的社区研究项目；Sony、α、XAVC 等名称仅用于说明适配机型与录制规格。本项目公开补丁、源码与文档，**不授权也不为任何收费代刷、远程恢复或第三方保修承诺提供担保**；付款或交付设备前请务必核实对方身份。

---

## 鸣谢

感谢以下项目的作者与贡献者公开研究成果，为本项目提供重要参考：

| 项目 | 参考内容 |
| --- | --- |
| [Erlla/sony-a7m4-custom-firmware](https://github.com/Erlla/sony-a7m4-custom-firmware/tree/79c3663b1ac4fda98047c2c4f5769b9d60d25920) | 固件解包、FAT 处理、全量/自定义更新包封装工具、校验器 patch 与官方 6.02 校验资料。[上游许可](https://github.com/Erlla/sony-a7m4-custom-firmware/blob/79c3663b1ac4fda98047c2c4f5769b9d60d25920/LICENSE) |
| [ArcaneLantern/a7iv-open-gate-test](https://github.com/ArcaneLantern/a7iv-open-gate-test/tree/2f2a02190808797a01b31a27d5eb17cfea3d4820) | α7 IV 23.98p / 25p Open Gate 实验，非标准画幅缓冲与封装参考，以及理论读出时间对照数据。[上游许可](https://github.com/ArcaneLantern/a7iv-open-gate-test/blob/2f2a02190808797a01b31a27d5eb17cfea3d4820/LICENSE) |
| [YuuLuo/a7c2-camera-tools](https://github.com/YuuLuo/a7c2-camera-tools) | 免 Fastboot 安装方案的研究与实现思路。 |
| [DavidBuchanan314/ILCE-7M4-RE](https://github.com/DavidBuchanan314/ILCE-7M4-RE) | 串行启动、RP2040 桥、Fastboot payload 与 eMMC 访问。 |
| [DavidBuchanan314/fwtool.py](https://github.com/DavidBuchanan314/fwtool.py) 与 [ma1co/fwtool.py](https://github.com/ma1co/fwtool.py) | 固件容器格式与解包方法。 |
| [ma1co/Sony-PMCA-RE](https://github.com/ma1co/Sony-PMCA-RE) | 索尼相机协议与固件研究。 |
| [q19032/Sony-firmware-unpacker](https://github.com/q19032/Sony-firmware-unpacker) | 固件解密与密钥推导研究。 |
| [DavidBuchanan314/Sony-ILCE-7M4-Linux](https://github.com/DavidBuchanan314/Sony-ILCE-7M4-Linux) | 平台 Linux 参考源码。 |
| [Sony ILCE-7M4 开源代码与 Linux 内核贡献者](https://oss.sony.net/Products/Linux/DI/ILCE-7M4_Ver600.html) | Sony 发布的 ILCE-7M4 Ver.6.00 内核源码（处理器通信、DMA 与内存映射参考）。 |

---

## 开源协议

本仓库中的源代码、重建脚本、JSON 补丁清单与文档采用 **[Apache License 2.0](LICENSE)** 开源发布。本协议不授予使用项目或贡献者名义进行商业背书的权利，亦不涵盖 Sony 官方固件原件（相关版权归原权利人所有）。

---

## 赞助开发 / 请我喝杯咖啡

本项目的所有逆向成果、补丁清单、源码与构建文档均**完全免费开源**。如果你喜欢 **A7 IV Video Extensions**，或者这些扩展功能（全画幅 4K60、5.8K 超采样、3.5K Open Gate、原生自定义 3D-LUT 与安卓 USB 工具箱等）在你的创作或折腾中帮到了你，欢迎请作者喝杯咖啡，支持后续的真机测试、固件逆向与持续维护。

> 赞助完全自愿，不影响本仓库任何开源内容的使用，亦不构成任何形式的付费服务、代刷或商业担保。感谢每一份认可与鼓励！

<table>
  <tr>
    <td align="center">
      <img src="assets/sponsor-wechat.jpg" alt="微信赞赏收款码" width="220" /><br />
      <b>微信支付（WeChat Pay）</b>
    </td>
    <td align="center">
      <img src="assets/sponsor-alipay.jpg" alt="支付宝收款码" width="220" /><br />
      <b>支付宝（Alipay）</b>
    </td>
  </tr>
</table>
