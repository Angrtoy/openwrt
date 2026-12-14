# Air6 OpenWrt 26.12.07-r4 · Windows RC5

[RC5 Auto Full](https://github.com/Angrtoy/openwrt/releases/download/v26.12.07-r4-spft-rc5/Air6-RC5-Auto-Full.zip) · [RC5 SPFT](https://github.com/Angrtoy/openwrt/releases/download/v26.12.07-r4-spft-rc5/Air6-r4-SPFT-RC5.zip) · [SHA-256](https://github.com/Angrtoy/openwrt/releases/download/v26.12.07-r4-spft-rc5/SHA256SUMS.txt)

**RC5 未完成实体刷写。设备拒绝下载时停止操作，保留日志。** 旧版曾在第 1 项报告 `Security deny for [misc]`。传输进度 100% 不能证明该项落盘，更不能代表整包成功。本版修正分区适配和两种启动器的差异，不改变设备的下载授权。严禁格式化、跳项重试或改用 Firmware Upgrade。

## 先看布局

请先保存同机完整备份，包括 GPT、NV、原机 qraw 和校准数据。解压后用 Edge 或 Chrome 打开 `Check.html`，选择已有的同机 eMMC 用户区头部原始备份，起点为字节 0，至少 32 KiB。工具离线读取前 1 MiB，校验主 GPT 表头和条目的 CRC，再比对编号、名称、起点和容量。没有匹配项请勿刷入。不要使用别人的分区表或从包内模板反推本机布局。

| 编号 | 名称 | 系统分区 | 区分特征 |
|---|---|---|---|
| 1 | Factory | 双 512 MiB | fh_data，user_data 起点 0x66B08000 |
| 2 | 39Wrt | 双 512 MiB | 39wrt_info，user_data 起点 0x5D308000 |
| 3 | OpenWrt | 双 128 MiB | user_data 为 128 MiB |
| 4 | AirOS | 双 128 MiB | user_data 为 32 MiB |
| 5 | Single | 单 512 MiB | air6_b_data、air6_b_meta |
| 6 | Stock43 | 双 128 MiB | A775 实测 43 项，user_data 从 0x2CB08000 开始，长度 0xBD4F0000 |

原厂 A775 的[脱敏分区表](../tests/air6-stock43.txt)以 512 字节扇区记录，最后一项 6,203,264 个扇区。编号 6 与 3、4 的数据分区起点相同，容量不同。其他批次和 A901 仍需单独核对。

## 准备和使用

1. Auto Full 同时包含手动和自动入口，只需要一个 ZIP。建议使用本地 NTFS 盘，预留 15 GB，解压到短英文目录。先断开路由器的 USB 和电源，拔掉其他待刷设备。不要混用旧版文件。
2. 首次使用可在助手中安装 USB 驱动。缺少运行库时使用包内 VC++ x86 安装程序。若系统阻止，请先核对组件来源和签名，不要关闭系统防护。
3. 双击 `Air6-Auto.exe`，选择当前布局。“仅准备 / 备份”会打开 SP Flash Tool，由用户在回读页保存备份。“自动刷机”会核对文件和工具中的分区列表并请求下载。在工具中选择 Continue 继续或 Cancel 取消。手动版可单独运行 `Start.cmd`，按 D 安装驱动或按 R 安装运行库，选择数字后核对 `Air6-对应布局\download_agent\flash.xml`。不要同时启动两个入口。
4. 仅使用 Download Only。核对清单。进入等待后再接数据线并通电，设备可能立即开始写入。传输中不要断电。确认整包成功后移除 USB 并重新上电。若失败，保存日志并核对同机回读状态。
5. 首次用独立网线访问 [LuCI](http://192.168.1.1/)，设置管理密码并查看无线密码。验证 `air6-health`、Wi-Fi、MLO、SIM、蜂窝注册、WAN、绑定本机的公网请求和冷启动恢复。5 GHz 可能需要等待雷达侦听。

## 写入范围

双系统写 33 项，单系统写 31 项。两种启动器现在使用相同的 scatter，包含公开镜像 qraw。会清空系统配置、插件和整个 user_data。使用空白 ext4 用户卷。不会把原型机的用户文件打包。

- misc 将默认启动设为 B。A 使用 V109.P23，B 使用原型机 V86.P56。每侧均包含 md1img、md1dsp、mcf1、mcf2、connsys_gnss、spmfw、pi_img、dpm、medmcu、sspm、mcupm、LK 和 TEE。双系统更新两组 boot 和 rootfs，单系统只更新 B 的 boot 和 rootfs。
- 保留原机 nvcfg、nvdata、nvram、protect1/2、raw1/2、seccfg、boot_para、expdb、GPT 与 preloader。已有的 fh_data、39wrt_info、air6_b_data 和 air6_b_meta 不作为写入目标。不会合并分区。Stock43 的全部目标见[写入清单](https://github.com/Angrtoy/openwrt/releases/download/v26.12.07-r4-spft-rc5/Stock43-write-map.txt)。
- [组件与 DA 来源](../tools/air6-spft/Components.txt)及[镜像摘要](../tools/air6-spft/firmware.json)。SP Flash Tool、驱动和自动助手未附嵌入式数字签名。DA 项目匹配不代表目标机接受下载。

## 验证与构建

使用 Python 3.10 以上运行 `python unpack_sp_flash.py --out-dir out` 重建手动包。Windows 可运行 `python scripts/build_air6_auto.py out/Air6-r4-SPFT-RC5.zip out` 编译助手。构建器会检查手动包的 SHA-256。

[手动版 Windows 验证](https://github.com/Angrtoy/openwrt/actions/runs/49266968978) · [自动版 Windows 验证](https://github.com/Angrtoy/openwrt/actions/runs/49266969059)。这些测试使用无设备的 Windows 虚拟机。对原始 GPT 的核对和模拟磁盘写入不包含真实 DA 授权、刷后开机或联网。
