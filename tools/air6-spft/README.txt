Air6 OpenWrt 26.12.07-r4 · Windows RC5 / 公开测试

会覆盖系统、引导固件、基带及 qraw，清空配置和 user_data。未完成实体 USB 写入及开机联网验证。先将本机完整备份保存到电脑。不要将别人的 NV、校准或原始设备数据写入本机。

1. 在 Windows 本地 NTFS 盘预留 15 GB，完整解压到短英文目录，例如 C:\Air6。不要混用旧包。
2. 核对当前 GPT。可双击 Check.html，在 Edge 或 Chrome 中选择已有的同机 GPT 头部回读文件。不能仅凭“原厂”、机型或系统名称选号。没有匹配项就停止。布局相同也不能保证设备授权。
3. 断开路由器电源及 USB。双击 Start.cmd，首次需要 USB 驱动时按 D，需要 VC++ x86 运行库时按 R。选择下表编号或将同机匹配的原始 scatter XML 拖到 Start.cmd。启动器只准备文件并打开工具。
4. 核对 Download Only、分区列表、文件路径和写入范围。手动加载路径为 Air6-所选布局\download_agent\flash.xml。工具与数据包已配套，不要另行修改 XML 或更换 DA。
5. 备份且确认后方可点下载。工具进入等待后接入 Air6 数据线，再接通电源。传输中保持供电。只有整包成功提示才算完成，单项 100% 不代表成功。成功后断开 USB 并重新上电。首次通过单独的网线访问 http://192.168.1.1/ 并设置管理密码。

分区布局表
1  Factory   512 MiB 双系统，含 fh_data，user_data 起点 0x66B08000
2  39Wrt     512 MiB 双系统，含 39wrt_info，user_data 起点 0x5D308000
3  OpenWrt   128 MiB 双系统，user_data 大小 128 MiB
4  AirOS     128 MiB 双系统，user_data 大小 32 MiB
5  Single    已合并的 512 MiB 单系统，有 air6_b_data 和 air6_b_meta
6  Stock43   原厂 A775 实测 43 项，128 MiB 双系统，user_data 起点 0x2CB08000，长度 0xBD4F0000

自动与手动的目标相同。双系统 33 项，单系统 31 项。写入 misc（设为 B 启动）、MCF、基带和 DSP（A 为 V109.P23，B 为原型机 V86.P56）、connsys_gnss、spmfw、pi_img、dpm、medmcu、sspm、mcupm、LK、TEE、boot、rootfs、公开包 qraw 及空白 ext4 user_data。单系统没有 boot_a 和 rootfs_a。

沿用目标机 GPT 及 preloader。保留 nvcfg、nvdata、nvram、protect1/2、raw1/2、seccfg、boot_para、expdb 及现有专用分区，不复制原型机整盘、身份或校准数据。不会合并分区。请先备份原机 qraw。

遇到 Security deny for [misc]、分区不匹配或其他下载错误，停止重试，保存弹窗和工具日志，确认传输已停止。不要格式化、跳项或使用 Firmware Upgrade。通过厂商确认设备授权和同机回读状态。RC5 未解决设备端下载授权拒绝。

开机验收请检查 air6-health、SIM 识别、蜂窝注册、WAN 外网、LAN、Wi-Fi、MLO 和冷启动恢复。5 GHz 可能需要等待雷达侦听。发现红灯或不读卡时先保留日志。
