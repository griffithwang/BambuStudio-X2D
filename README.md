# BambuStudio X2D Mixed Layer Heights

本项目基于 Bambu Studio 2.9.2.62，在官方更新前为 X2D 实现了混合喷嘴口径切片，并增加了可选的辅助喷嘴层高倍率。比如用 0.2 mm 主喷嘴以 0.08 mm 层高打印 PLA 模型，同时让 0.4 mm 辅助喷嘴以 3 倍层高（0.24 mm）打印 PETG 支撑主体。这样可以保留模型细节，同时减少支撑需要打印的层数。

拓竹预计于 **2027 年 2 月**为未配备 Filament Track Switch 的 X2D 推出官方混合喷嘴口径支持，配备该切换器的 X2D 预计为 **2027 年 3 月**。本仓库的 Windows 版本已可下载，2、3、4 倍辅助层高选择是本分支的改进。[拓竹官方公告](https://forum.bambulab.com/t/mixed-nozzle-size-printing-is-coming-to-h2d-h2c-and-x2d/261957)

## 两个 Windows x64 版本怎么选

| | R2 多倍层高版（日常使用） | R1 官方程序版（备用） |
| --- | --- | --- |
| 实现 | 从源码编译，修改了切片引擎和界面 | 保留拓竹签名的程序，通过外部规则启用 X2D 混合口径 |
| 主 0.2、辅 0.4 | 工艺直接显示主喷嘴实际层高，辅助可选 2、3、4 倍 | 使用原有自动合层，常规辅助层高通常为主喷嘴的 2 倍 |
| 远程视频 | 测试中遇到云端摄像头返回 403；原因尚未确认 | 沿用官方程序的摄像头连接方式，需要远程预览时可优先试用 |
| 下载 | [下载 R2 ZIP](https://github.com/griffithwang/BambuStudio-X2D-Mixed-Layer-Heights/releases/download/x2d-v2.9.2.62-r2/BambuStudio-X2D-2.9.2.62-301942d-Windows-x64-portable.zip) · [版本目录](versions/r2/) | [下载 R1 ZIP](https://github.com/griffithwang/BambuStudio-X2D-Mixed-Layer-Heights/releases/download/x2d-v2.9.2.62-r1/BambuStudio-X2D-2.9.2.62-Windows-x64.zip) · [版本目录](versions/r1/) |

**为什么给辅助喷嘴单独设置倍率？** X2D 的主喷嘴采用近端挤出，适合用薄层保留模型细节。辅助喷嘴采用远端挤出，长送料路径使它对短距离、小流量挤出的控制精度相对较低。R2 允许辅助喷嘴用较厚的层打印 PETG 支撑主体，减少细薄层的挤出次数，同时保留 PLA 模型的主喷嘴层高。首层、支撑接触面和过渡区域由切片器分别处理。

两个 ZIP 请分别解压。用 R1 重新切片会按 R1 的自动合层规则生成路径；需要 3 倍或 4 倍时请用 R2 切片。

## R2 使用方法

下载并解压 Windows x64 便携包，运行其中的 `install-dir/bambu-studio.exe`，在「准备」页选择 Bambu Lab X2D。同一发布页附有可编辑的 PLA 模型与 PETG 支撑测试工程。[下载 Windows 版和测试工程](https://github.com/griffithwang/BambuStudio-X2D-Mixed-Layer-Heights/releases/latest)

1. 点击喷嘴卡片上方的「单口径模式」，切换到「多口径模式」。
2. 点击主、辅助喷嘴卡片各自的编辑图标，设置实际安装的直径。对于主 0.2 mm、辅 0.4 mm 的组合，在项目耗材列表中将 PLA 右侧的口径设为 0.2，将 PETG 设为 0.4。
3. 将模型分配给 PLA。在工艺的「支撑」页启用支撑，将支撑主体和支撑接触面都指定为 PETG。切片后在预览的「耗材分组」中核对主、辅分配。
4. 保存为可编辑的 3MF 工程可保留喷嘴和耗材设置。调换喷嘴后，同时更新喷嘴卡片和两种耗材的口径，再重新切片。

在 X2D 多口径模式中，工艺列表中的系统预设和「质量 → 层高」的输入值均以主喷嘴的常规层高为准。主喷嘴使用 0.2 mm、辅助喷嘴使用 0.4 mm 时，可在全局工艺中选择辅助喷嘴层高倍率。默认 2 倍沿用原有合层逻辑。首层单独设置，支撑接触面和几何过渡处的层厚可以不同。

| 界面工艺层高（主喷嘴） | 辅助 2 倍 | 辅助 3 倍 | 辅助 4 倍 |
| --- | --- | --- | --- |
| 0.06 mm | 0.12 mm | 0.18 mm | 0.24 mm |
| 0.07 mm | 0.14 mm | 0.21 mm | 0.28 mm |
| 0.08 mm | 0.16 mm | 0.24 mm | 超出 0.28 mm 上限 |

例如，原来显示为 `Multi-diameter 0.16mm High Quality` 的系统预设，在主 0.2、辅 0.4 时显示为 `Multi-diameter 0.08mm High Quality`。如果需要 4 倍 PETG 支撑，可选 0.06 mm 工艺或手动输入 0.07 mm。倍率随工艺和工程保存。底层工艺 JSON、3MF 和命令行继续使用上游的参考口径数值，因此旧工程可直接重开。

打印前在设备端确认实际喷嘴和供料路径。此分支复用 Studio 原有的设备匹配和发送流程，固件对混合口径任务的接受情况还需实机确认。

Bambu Studio is a cutting-edge, feature-rich slicing software.  
It contains project-based workflows, systematically optimized slicing algorithms, and an easy-to-use graphic interface, bringing users an incredibly smooth printing experience.

Prebuilt Windows, macOS 64-bit and Linux releases are available through the [github releases page](https://github.com/bambulab/BambuStudio/releases/).

Bambu Studio is based on [PrusaSlicer](https://github.com/prusa3d/PrusaSlicer) by Prusa Research, which is from [Slic3r](https://github.com/Slic3r/Slic3r) by Alessandro Ranellucci and the RepRap community.

See the [wiki](https://github.com/bambulab/BambuStudio/wiki) and the [documentation directory](https://github.com/bambulab/BambuStudio/tree/master/doc) for more information.

# What are Bambu Studio's main features?
Key features are:
- Basic slicing features & GCode viewer
- Multiple plates management
- Remote control & monitoring
- Auto-arrange objects
- Auto-orient objects
- Hybrid/Tree/Normal support types, Customized support
- multi-material printing and rich painting tools
- multi-platform (Win/Mac/Linux) support
- Global/Object/Part level slicing parameters

Other major features are:
- Advanced cooling logic controlling fan speed and dynamic print speed
- Auto brim according to mechanical analysis
- Support arc path(G2/G3)
- Support STEP format
- Assembly & explosion view
- Flushing transition-filament into infill/object during filament change

# How to compile
Following platforms are currently supported to compile:
- Windows 64-bit, [Compile Guide](https://github.com/bambulab/BambuStudio/wiki/Windows-Compile-Guide)
- Mac 64-bit, [Compile Guide](https://github.com/bambulab/BambuStudio/wiki/Mac-Compile-Guide)
- Linux, [Compile Guide](https://github.com/bambulab/BambuStudio/wiki/Linux-Compile-Guide)
  - currently we only provide linux appimages on [github releases](https://github.com/bambulab/BambuStudio/releases) for Ubuntu/Fedora, and a [flathub version](https://flathub.org/apps/com.bambulab.BambuStudio) can be used for all the linux platforms

# Report issue
You can add an issue to the [github tracker](https://github.com/bambulab/BambuStudio/issues) if **it isn't already present.**

# License
Bambu Studio is licensed under the GNU Affero General Public License, version 3. Bambu Studio is based on PrusaSlicer by PrusaResearch.

PrusaSlicer is licensed under the GNU Affero General Public License, version 3. PrusaSlicer is owned by Prusa Research. PrusaSlicer is originally based on Slic3r by Alessandro Ranellucci.

Slic3r is licensed under the GNU Affero General Public License, version 3. Slic3r was created by Alessandro Ranellucci with the help of many other contributors.

The GNU Affero General Public License, version 3 ensures that if you use any part of this software in any way (even behind a web server), your software must be released under the same license.

The bambu networking plugin is based on non-free libraries. It is optional to the Bambu Studio and provides extended networking functionalities for users.
By default, after installing Bambu Studio without the networking plugin, you can initiate printing through the SD card after slicing is completed.

