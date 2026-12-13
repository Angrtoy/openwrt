Air6 OpenWrt 26.12.07-r4 · Windows 10 / 11 · SP Flash Tool V6 · RC2

先看原来的分区布局，选一次就能生成刷机目录。制作文件时不用接路由器，无需 ADB、Python、输入哈希或预装特定系统。

1. 完整解压到短英文路径，例如 C:\Air6。建议预留 2 GB 空间。
2. 把配套的原版授权下载代理 DA_BR.bin 放在 Start.cmd 旁。也可以生成后放到对应目录的 download_agent 文件夹。
3. 双击 Start.cmd，按下面的数字选择设备现有布局。如果有上一次实际使用的分区表 scatter XML，也可把该文件拖到 Start.cmd 上自动匹配。拖放使用 Windows PowerShell，可直接用数字菜单代替。
4. 使用与设备配套的签名驱动和 SP Flash Tool V6，打开对应 Air6-名称\download_agent\flash.xml。仅使用 Download Only。核对选择的目录和写入项后按工具说明操作。

选择表
1  Factory   原厂 512 MiB 双系统，有 fh_data，user_data 起点 0x66B08000
2  39Wrt     512 MiB 双系统，有 39wrt_info，user_data 起点 0x5D308000
3  OpenWrt   旧版 OP 128 MiB 双系统，user_data 大小 128 MiB
4  AirOS     旧版 AirOS 128 MiB 双系统，user_data 大小 32 MiB
5  Single    已经合并过的 512 MiB 单系统，有 air6_b_data 和 air6_b_meta

同一固件名称可能装在不同布局上。以当前分区表为准。只知道系统名称时请先核对之前的刷机资料。拖入的是原有 scatter XML，不能用 flash.xml 或准备刷入的目标配置推断现有布局。

选项 1 到 4 只写 boot_a、rootfs_a、boot_b、rootfs_b，两套系统都会被替换。选项 5 只写 boot_b、rootfs_b。重装会丢失系统设置、插件及其中的备份。请先备份到电脑。所有选项保留原有分区表、启动加载器、基带和设备校准分区。不会把双系统改成单系统。

没有搭载厂商代理或刷机程序。设备必须支持所用工具与授权代理。若分区表、下载授权或工具加载报错请停止，保留报错代码。不要格式化或选择 Firmware Upgrade。系统无法启动时仍可离线生成文件，但本包不能修复损坏的 GPT、引导加载器、基带或硬件。

首次启动请在独立有线网络访问 http://192.168.1.1/，设置管理密码并查看新生成的无线密码。无线默认配置面向中国大陆适用区域，5 GHz 会等待雷达侦听。单系统沿用签名差分通道，双系统使用相应的完整线刷包更新。不要清空系统可写层。
本版本供公开测试。尚未完成全部机型的 Windows USB 写入和冷启动验收。
