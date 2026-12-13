Air6 OpenWrt 26.12.07-r4 · Windows 一体包 RC3

已包含 SP Flash Tool V6.2124、MediaTek USB 驱动、VC++ 运行库和三套下载代理（DA）。不需要另外下载刷机工具、复制 DA、安装 Python 或连接 ADB。

1. 完整解压到短英文路径，例如 C:\Air6。建议预留 2 GB 空间。先把路由器设置和同机备份保存到电脑。
2. 双击 Start.cmd。首次使用且尚未安装联发科 USB 驱动时，按 D 运行驱动安装向导。按 Windows 提示操作，如需重启请重启后再打开 Start.cmd。已装好驱动可直接选数字。
3. 按设备当前分区布局选 1 至 5。也可以把上次实际使用的 scatter XML 拖到 Start.cmd 上自动匹配。拖放使用 Windows PowerShell，也可以直接使用数字菜单。
4. 程序会复制配套 DA，写入本次配置路径并打开 SP Flash Tool。若未自动载入，手动打开 Air6-对应名称\download_agent\flash.xml。若工具缺少 MSVCP140.dll 或 VCRUNTIME140.dll，重新打开 Start.cmd 按 R 安装内附 x86 运行库。
5. 核对工具显示的目录、Download Only 和写入列表后，按设备和工具的连接提示操作。启动器不会自动写入。切换布局前请先关闭上一次打开的 SP Flash Tool。

选择表
1  Factory   原厂 512 MiB 双系统，有 fh_data，user_data 起点 0x66B08000
2  39Wrt     512 MiB 双系统，有 39wrt_info，user_data 起点 0x5D308000
3  OpenWrt   旧版 OP 128 MiB 双系统，user_data 大小 128 MiB
4  AirOS     旧版 AirOS 128 MiB 双系统，user_data 大小 32 MiB
5  Single    已经合并过的 512 MiB 单系统，有 air6_b_data 和 air6_b_meta

同名系统可能采用不同布局。以现有分区表为准。选项 1 到 4 只写 boot_a、rootfs_a、boot_b、rootfs_b，两套系统都会被替换。选项 5 只写 boot_b、rootfs_b。重装会清除系统设置、插件及其中的备份。所有选项保留原有 GPT、启动加载器、基带和设备校准分区，不会改变系统分区布局。

设备仍需接受对应 DA。若 Windows 拒绝安装驱动，或刷机工具报告分区表、下载授权或加载异常，请停止并保留错误代码，不要关闭系统防护、格式化或切换为 Firmware Upgrade。若 GPT、引导加载器、基带或硬件已经损坏，本包无法修复这些问题。

首次启动时使用独立有线网络访问 http://192.168.1.1/，设置管理密码并查看新生成的无线密码。无线默认配置面向中国大陆适用区域，5 GHz 会等待雷达侦听。单系统沿用签名差分通道，双系统使用相应的完整线刷包更新。不要清空系统可写层。

此版本供公开测试，尚未完成所有机型的 Windows 驱动安装、实体 USB 写入和冷启动验收。
