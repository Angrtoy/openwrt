# Air6 Windows 线刷

## Windows 自动线刷助手

[首次安装下载完整包](https://github.com/Angrtoy/openwrt/releases/download/v26.12.07-r4-spft-rc4/Air6-RC4-Auto-Full.zip) · [已有 RC4 只下载启动器](https://github.com/Angrtoy/openwrt/releases/download/v26.12.07-r4-spft-rc4/Air6-RC4-Auto-Launcher.zip) · [Windows 验证](https://github.com/Angrtoy/openwrt/actions/runs/49126768057)

**会清空系统设置和整个 user_data。** 请先备份并确认现有布局。自动版固定保留 qraw、原机 NV、protect1/2、raw1/2、GPT 和 preloader。双系统写 32 项，已合并单系统写 30 项。仍会更新基带、DSP、LK、TEE 等。原手动版 Start.cmd 的默认写入列表仍包括 qraw。

1. 将完整包解压到短英文目录。已有 RC4 时，将启动器解压到原来的 files 和 SPFlashTool 两个目录旁边。关闭未在刷写的工具，断开 Air6 电源和 USB，拔掉其他待刷设备。
2. 双击 **Air6-Auto.exe**。首次使用按需安装 USB 驱动，按设备当前分区布局选择。原厂未改布局选 **1 Factory**。未接入设备时不能自动核实布局。点“仅准备 / 备份”可进入工具手动回读。
3. 点“自动刷机”。助手完成校验和工具载入后，在 SP Flash Tool 的 Warning 风险确认框点 **Continue** 继续，或点 **Cancel** 取消。工具显示下载按钮变灰、停止按钮可用后，再接目标 Air6 的 USB 数据线，最后通电。设备一旦连接即可开始写入。不要重复点击或在写入中断电。绿色成功提示出现后再拔 USB 并重启。
4. 进度与成败以 SP Flash Tool 提示为准。若未进入等待状态，查看前台提示。若一直是 0 Bytes，检查数据线和驱动。不要格式化。

Windows 测试涵盖程序启动、五种布局、损坏文件拦截和无设备时进入下载等待。驱动安装、设备授权、USB 实际写入和冷启动联网仍需实机验收。此启动器未附数字签名。

## 手动版 RC4

[下载 Air6-r4-SPFT-RC4.zip](https://github.com/Angrtoy/openwrt/releases/download/v26.12.07-r4-spft-rc4/Air6-r4-SPFT-RC4.zip) · [发布记录](https://github.com/Angrtoy/openwrt/releases/tag/v26.12.07-r4-spft-rc4) · [Windows 测试](https://github.com/Angrtoy/openwrt/actions/runs/49117448614)

RC4 已将 SP Flash Tool V6.2124、MediaTek Windows USB 驱动、微软 VC++ 运行库和三套下载代理放入同一份 ZIP。电脑可以离线准备刷机文件，无需 Python、ADB 或手填校验值。

**Windows 启动脚本补丁**　如出现 `download_agent is not a regular file`，点“确定”，在 Download-XML 一栏点“选择”，进入所选布局的 `download_agent` 文件夹，双击 **flash.xml**。原厂布局示例为 `Air6-Factory\download_agent\flash.xml`。看到正确的分区与文件列表后，本次无需重启工具。也可下载 [RC4 启动补丁](https://github.com/Angrtoy/openwrt/releases/download/v26.12.07-r4-spft-rc4/Air6-RC4-Start-Fix.zip)，在工具未刷写且已关闭时解压，将 Start.cmd 替换到原 RC4 目录，与 files、SPFlashTool 两个文件夹同级。补丁只修改路径处理，不改固件或勾选项。

**原厂机备份提示**　RC4 默认写入 qraw 并清空 user_data。首次线刷前，先在回读页保存本机 nvcfg、nvdata、nvram、qraw、raw1、raw2 并确认备份成功。保留原机 qraw 时，请在下载前取消勾选 qraw。仍用 Download Only，勿格式化。

## 从解压到打开工具

1. 将 ZIP **完整解压**到短英文路径，例如 `C:\Air6`，建议预留 7 GB。在文件夹内双击 **Start.cmd**。
2. 电脑尚未安装联发科 USB 驱动时按 **D**，按 Windows 向导完成安装。如提示重启，重启后再打开菜单。已装好驱动可以跳过这一步。
3. 按下表选择**现有布局**，或把上次实际使用的 scatter XML 拖到 Start.cmd 上。菜单会自动准备镜像和下载代理，更新本次配置路径并打开 SP Flash Tool。拖放使用 Windows PowerShell，数字菜单仅使用 CMD。
4. 确认工具显示 **Download Only**，核对目录和写入项。若未自动载入，请打开生成目录的 `download_agent\flash.xml`。例如选 1 后打开 `Air6-Factory\download_agent\flash.xml`。启动器不会自动写入设备。切换布局前请关闭上一次的工具窗口。

| 选项 | 当前布局 | 特征 | 输出目录 |
| --- | --- | --- | --- |
| 1 | Factory · 512 MiB | 有 fh_data 和两套系统，user_data 从 0x66B08000 开始 | Air6-Factory |
| 2 | 39Wrt · 512 MiB | 有 39wrt_info，user_data 从 0x5D308000 开始 | Air6-39Wrt |
| 3 | OpenWrt · 128 MiB | user_data 大小为 128 MiB | Air6-OpenWrt |
| 4 | AirOS · 128 MiB | user_data 大小为 32 MiB | Air6-AirOS |
| 5 | Single · 512 MiB | 有 air6_b_data 和 air6_b_meta | Air6-Single |

同名系统可以装在不同分区表上。例如在原厂 512 MiB 布局上安装 OpenWrt 后，如果没有重新分区，下次仍选 1。拖入文件时使用原来的 scatter，不要用 flash.xml。菜单不读取硬件，选择错误会写到其他分区。如不清楚布局，先查同机的分区资料。

## 写入范围

**请先把备份保存到电脑。RC4 会清除系统设置、插件和整个 `user_data`（`/data`）。** 选项 1 至 4 写入 33 项，其中包括两套 boot 和 rootfs。选项 5 写入 31 项，只有一套 boot 和 rootfs，保留 air6_b_data 和 air6_b_meta。

- 写入 misc（默认从 B 启动）、两组 md1img、md1dsp、MCF、connsys_gnss、spmfw、pi_img、dpm、medmcu、sspm、mcupm、LK、TEE、qraw 和对应容量的空白 ext4 数据卷。
- 保留 GPT、preloader、nvcfg、nvdata、nvram、protect1/2、seccfg 等，不合并分区。不要使用其他设备的 NV 或校准备份。
- B 启动使用原型机对应的 V86.P56 基带和 DSP，A 侧固件对应 V109.P23。两组基带及 DSP 均已按完整分区逐项比对 SHA-256。旧 AirOS 样包的 B 基带版本字符串也为 V86.P56，但内容不同。仅凭版本号或灯态无法确定故障原因。

**针对旧包刷后 Wi-Fi 红灯、SIM 灯不亮的反馈**，RC4 将本机 Wi-Fi 校准加载提前，首次开机重试无线配置。若 user_data 无法挂载，会尝试临时内存卷，重启后该卷内容会丢失。必要的 NV 或 MCF 挂载失败时不会标记蜂窝存储就绪。通过有线在路由器终端运行 `air6-health` 可查看挂载、EEPROM、MD1、SIM、MLO 和 WAN 状态。旧包可将 ZIP 内的 `air6-health.sh` 复制到路由器 /tmp 后运行 `sh /tmp/air6-health.sh`。

| 布局 | boot_a | rootfs_a | boot_b | rootfs_b |
| --- | --- | --- | --- | --- |
| 512 MiB 双系统 | 0x11A08000 | 0x13A08000 | 0x3A408000 | 0x3C408000 |
| 128 MiB 双系统 | 0x11A08000 | 0x13A08000 | 0x22408000 | 0x24408000 |
| 512 MiB 单系统 | 保留数据 | 保留布局信息 | 0x3A408000 | 0x3C408000 |

boot 镜像均为 32 MiB。两个启动镜像分别指向 p26 和 p39。双系统使用同一份 rootfs 文件。每份 rootfs 均含 84 MiB 只读系统，其余空间为重建的 ext4 可写层。单系统保留 [签名差分更新](air6-profile.md)，双系统使用对应布局的完整线刷包更新。请勿清空可写层。

## 常见问题

- **无法开机**　可直接准备文件。如果 GPT、preloader、NV、校准或硬件已经损坏，此系统包无法修复这些故障。
- **工具提示缺少 DLL**　按 **R** 安装随包附带的 x86 VC++ 运行库。刷机程序本身是 32 位，即使在 64 位 Windows 上也需要 x86 版。
- **菜单未能打开驱动安装程序**　可直接打开 `SPFlashTool\Driver.exe`。Windows 拒绝加载时，请记录错误码，不要关闭系统保护。
- **找不到下载代理**　重新完整解压并按数字生成。DA_BR.bin 和 flash.xml 应当在同一个 download_agent 文件夹。随包代理对应项目名 fiberhome、softbank 和 evb6990_cpe_mt7990_emmc。项目匹配不能替代设备授权。
- **分区表或授权报错**　停止并记录错误码、工具版本和原有布局。请勿格式化、增加其他写入项或切换到 Firmware Upgrade。
- **刷后找不到无线密码**　首次连接使用独立的有线网络，打开 [LuCI](http://192.168.1.1/)，设置管理员密码并查看本机随机生成的无线密码。无线初始配置面向中国大陆相应监管区域。5 GHz 启动需等待雷达侦听。

## 构建和测试

完整源码下运行 `python unpack_sp_flash.py`，Windows 也可双击根目录的构建批处理。Python 3.10+ 会把成品输出到 release_out。使用 POSIX 环境和 e2fsprogs、xmllint 可运行 `python3 scripts/build_air6_spft.py /tmp/air6` 从源码重建三个可写层。

工具、驱动及依赖的二进制文件与项目 v26.12.06 的 Windows 发行包逐项比对。SPFlashToolV6.exe 与 Driver.exe 文件本身未附 Authenticode 嵌入式签名。组件来源见 [Components.txt](../tools/air6-spft/Components.txt)。[固件摘要](../tools/air6-spft/firmware.json) 覆盖补齐后的 DSP 和三种容量的空白数据卷。运行 `python3 tests/test_air6_storage.py` 可模拟数据卷挂载失败、校准缺失与槽位冲突。

Windows 自动测试覆盖五种手动选择与五次 XML 匹配，检查 DA 摘要、历史路径、镜像长度和写入列表。Windows 测试机实际启动了 SP Flash Tool V6.2124，确认主窗口、flash.dll 与 Qt 插件加载成功。实体 Windows 驱动安装、设备授权、实际 USB 下载及刷后冷启动仍需对应设备验收。

[启动补丁 Windows 复测](https://github.com/Angrtoy/openwrt/actions/runs/49123286668) 使用含空格及括号的解压目录，在 Factory 布局检查主窗口是否被 XML 错误对话框阻塞。
