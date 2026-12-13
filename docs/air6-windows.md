# Air6 Windows 线刷

[下载 Air6-r4-SPFT-RC2.zip](https://github.com/Angrtoy/openwrt/releases/download/v26.12.07-r4-spft-rc2/Air6-r4-SPFT-RC2.zip) · [发布记录](https://github.com/Angrtoy/openwrt/releases/tag/v26.12.07-r4-spft-rc2) · [Windows 测试](https://github.com/Angrtoy/openwrt/actions/runs/49103741821)

这个包用于 Air6 原厂首刷和重装。电脑可以离线准备文件，路由器不必能进入系统。下载成品无需 Python、ADB、管理员终端、指定版本或手填校验值。

## 三步准备

1. 解压到短英文路径，例如 `C:\Air6`，预留约 2 GB。将与设备配套的原版授权下载代理 `DA_BR.bin` 放在 `Start.cmd` 旁边。也可以在生成后放入输出目录的 `download_agent`。
2. 双击 **Start.cmd**，根据设备**现有分区表**按一次数字。如果保存着上次刷机实际使用的 scatter XML，将它拖到 **Start.cmd** 上就能自动匹配。可选拖放功能使用 Windows PowerShell，普通数字菜单只使用系统自带的 CMD。
3. 在 SP Flash Tool V6 打开生成目录里的 `download_agent\flash.xml`，确认使用 **Download Only** 并核对写入项。例如选 1 对应 `Air6-Factory\download_agent\flash.xml`。刷机软件、配套签名驱动和厂商代理需另备。

| 选项 | 当前布局 | 特征 | 输出目录 |
| --- | --- | --- | --- |
| 1 | Factory · 512 MiB | 有 fh_data 和两套系统，user_data 从 0x66B08000 开始 | Air6-Factory |
| 2 | 39Wrt · 512 MiB | 有 39wrt_info，user_data 从 0x5D308000 开始 | Air6-39Wrt |
| 3 | OpenWrt · 128 MiB | user_data 大小为 128 MiB | Air6-OpenWrt |
| 4 | AirOS · 128 MiB | user_data 大小为 32 MiB | Air6-AirOS |
| 5 | Single · 512 MiB | 有 air6_b_data 和 air6_b_meta | Air6-Single |

同名系统可以装在不同分区表上。例如在原厂 512 MiB 布局上安装 OpenWrt 后，如果没有重新分区，下次仍选 1。拖入文件时使用原来的 scatter，不要用 flash.xml。菜单不读取硬件，选择错误会写到其他分区。如不清楚布局，先查同机的分区资料。

## 写入范围

**请先把备份保存到电脑。** 选项 1 至 4 会重装两套系统，包括原有备用系统。选项 5 只重装一套。系统设置、插件和系统内的备份都会被替换。保留 GPT、启动加载器、基带、校准及独立用户数据分区。不会改变活动槽或合并分区。

| 布局 | boot_a | rootfs_a | boot_b | rootfs_b |
| --- | --- | --- | --- | --- |
| 512 MiB 双系统 | 0x11A08000 | 0x13A08000 | 0x3A408000 | 0x3C408000 |
| 128 MiB 双系统 | 0x11A08000 | 0x13A08000 | 0x22408000 | 0x24408000 |
| 512 MiB 单系统 | 保留数据 | 保留布局信息 | 0x3A408000 | 0x3C408000 |

boot 镜像均为 32 MiB。两个启动镜像分别指向 p26 和 p39。双系统使用同一份 rootfs 文件。每份 rootfs 均含 84 MiB 只读系统，其余空间为重建的 ext4 可写层。单系统保留 [签名差分更新](air6-profile.md)，双系统使用对应布局的完整线刷包更新。请勿清空可写层。

## 常见问题

- **无法开机**　可直接准备文件。如果 GPT、启动加载器、基带或硬件已经损坏，此系统包无法修复这些故障。
- **找不到下载代理**　检查 `DA_BR.bin` 与输出目录中的 `flash.xml` 是否在同一个 download_agent 目录。工具、代理、设备及授权必须配套。
- **分区表或授权报错**　停止并记录错误码、工具版本和原有布局。请勿格式化、增加其他写入项或切换到 Firmware Upgrade。
- **刷后找不到无线密码**　首次连接使用独立的有线网络，打开 [LuCI](http://192.168.1.1/)，设置管理员密码并查看本机随机生成的无线密码。无线初始配置面向中国大陆相应监管区域。5 GHz 启动需等待雷达侦听。

## 构建和测试

完整源码下运行 `python unpack_sp_flash.py`，Windows 也可双击根目录的构建批处理。Python 3.10+ 会把成品输出到 release_out。使用 POSIX 环境和 e2fsprogs、xmllint 可运行 `python3 scripts/build_air6_spft.py /tmp/air6` 从源码重建三个可写层。

2026-12-13 的 Windows 测试逐项运行了五个数字选项及五次 XML 匹配，检查加载路径、镜像哈希、长度和写入列表。XML 匹配用测试文件，代理复制用占位文件。四套双系统地址与旧包分区资料比对，单系统与原型机读回资料比对。实机内存只读挂载了两种双系统可写层，分别检查 38 个文件和固件管理接口编译。当前为公开测试版。厂商工具加载、设备授权、实际 USB 写入、冷启动、各机型 5G 与 MLO 仍需对应硬件验收。
