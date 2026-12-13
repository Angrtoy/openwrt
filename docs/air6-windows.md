# Air6 r4 的 Windows 维护包

**RC1 仅供已完成单系统迁移、可以正常启动的 air6-512-v1 设备验证。** 此包重装系统会清除网络配置、管理密码、插件、无线密钥和存放在系统分区里的更新备份。先保存同机备份，并确认具备独立恢复条件。正在使用 r3 的机器优先选择 [LuCI 签名差分](air6-profile.md)。

## 刷写前

1. 使用 Windows 10/11 x64。核对随包清单中的 ZIP SHA-256，解压到空的短英文路径，例如 `C:\Air6`。双击 `Verify.cmd`，确认看到 PASS。此时仅验证本地文件。
2. 准备经授权且与此 Air6 匹配的 SP Flash Tool V6.2124、签名驱动、厂商原版下载代理及其独立 SHA-256。将代理放入 `vendor\DA_BR.bin`。把 Google 官方 Platform-Tools 整个目录解压到包内，使 `platform-tools\adb.exe` 存在。不要用文件自身算出的值代替供应方校验值。脚本执行受限时请使用管理员批准的环境。
3. 电脑只接这一台正常开机且已授权调试的 Air6。运行 `Prepare.cmd`，输入供应方提供的代理校验值。自动预检通过后输入 `RESET` 只会在本地生成文件，不会写入设备。任何报错都应停止，不能复用旧的 READY 文件夹或借用别人生成的 XML。
4. 阅读包中 [README.txt](../tools/air6-spft/README.txt)。在工具内加载 `READY\download_agent\flash.xml`，确认项目和区域正确。只接受 **Download Only** 且仅选中 **rootfs_b**。提示 GPT 不匹配、需要额外文件、DA 或认证失败时请停止并保存错误码。禁止格式化、Firmware Upgrade 或手工增加写入项。
5. 实验室验收需要记录工具加载结果、授权、实际写入范围、断电启动与版本，再检查 LAN、5G 自动拨号、SIM 插拔、MLO 终端地址、网关、DNS、外网和签名更新。启动后先在隔离的有线网络通过 [LuCI](http://192.168.1.1/) 设置管理员密码，查看并更换随机生成的无线密码。无线默认值面向中国大陆适用区域，5 GHz 使用信道 36 和 EHT160，保留雷达侦听。

## 设备范围

| 核验项 | 允许值 |
| --- | --- |
| 系统 | softbank,air6，Linux 6.18.65，原生 V86.P56 配套镜像 |
| 存储 | eMMC 每扇区 512 字节，7634944 个扇区，[44 行实际布局](../tools/air6-spft/layout.txt) 逐项相同 |
| 额外数据卷 | p25 为 air6_b_data，p26 为 64 KiB 布局信息区 |
| 系统目标 | p39，EMMC_USER，起点 `0x3C408000`，长度 `0x20000000`，最后一个字节 `0x5C407FFF` |
| 明确排除 | 原厂首刷、救砖、双系统、128 MiB、39Wrt 和尾部分区不同的其他 512 MiB 布局 |

程序读取内核运行中的分区名称、起点与长度，确认当前根设备和数据卷标签，并比对基带、DSP、内核与 84 MiB 只读系统的 SHA-256。此检查不验证备用 GPT 的 CRC 或硬件授权。预检结束后工具不会绑定 USB 设备，换机须从头预检。只保留一项写入，跳过分区表、启动镜像、基带、校准、独立数据卷及用户数据分区。

## 构建与验证

- 下载源码后运行 `python unpack_sp_flash.py` 或 Windows 根目录的批处理。需要 Python 3.10+ 和完整的 images 分片。默认使用经过校验的可写层，文件输出在 release_out。直接使用成品 ZIP 无需 Python。
- 从头构建请在有 e2fsprogs、xmllint 的 POSIX 环境运行 `python3 scripts/build_air6_spft.py /tmp/air6-out`。构建器只读取公共镜像和 [43 项清单](../tools/air6-spft/upper.txt)，重建 ext4 文件系统、校正属主和时间、执行 e2fsck、读回文件与符号链接，再按厂商 XSD 校验入口 XML。内核与只读系统的版本约束不变。恢复出厂会丢失可写层，切勿执行。
- Windows 路径使用 [文件校验清单](../tools/air6-spft/rc1.sha256) 比对十个解压文件。不同压缩库生成的 ZIP 哈希可能不同，应使用与具体 ZIP 同批次的 SHA256SUMS.txt。
- [Windows 自动测试](https://github.com/Angrtoy/openwrt/actions/workflows/air6-spft.yml) 覆盖 PowerShell 5.1、解压、XML 相对路径、错误布局、代理校验值不符、残留输出和损坏镜像。模拟代理只用于测试复制和路径解析。未运行厂商刷机程序，尚无实体 Windows USB 写入及刷后冷启动验收。通过检查不代表特定工具版本和设备一定接受此包。

### RC1 记录

2026-12-13 从原型机读取的分区与固件摘要符合预检条件。将成品镜像的 428 MiB 可写层复制到同机内存，内核以只读方式挂载 ext4，43 个文件摘要、四个服务的启动链接和构建号均核对通过。测试后卸载并删除临时文件，未在设备上重装系统。[Windows 构建与测试日志](https://github.com/Angrtoy/openwrt/actions/runs/49102427404) 使用脱敏采集结果作为输入。仓库中 `tools/spft` 的旧双系统模板仅供历史构建使用，切勿把它直接载入本次刷机。
