# EC20 通话释放与语音检测恢复修复

ARM64 实机出现分机离线时来电失败后，Asterisk 无通话，但驱动仍显示 Ring/Incoming。
同时发现模块初始化期间语音能力查询暂时失败，之后查询已正常，驱动却一直保留 Voice: No。
这些路径由 AMD64、ARM64 共用，修复同时适用于两种架构。

- 本地通道已销毁时，收到模块的成功挂断确认后也释放驱动通道；仍等待新的 CLCC 成功结果确认可再次拨号。
- NO CARRIER 和两次完整空 CLCC 的恢复路径覆盖没有 Asterisk 通道的残留呼叫；保持单呼叫、方向及呼叫状态保护。
- CLCC 遍历改为安全遍历，避免释放当前通道后继续访问已释放的列表节点。
- 初始化完成但语音检测失败时，仅在无通话、无串口排队命令的情况下重试能力查询。
  每五次一秒空闲等待重试一次，每次连接最多重试三次；成功沿用正常检测结果，永久失败不会强制标为支持语音。
- 设备断开时清空重试计数；排队失败沿用驱动原有错误恢复路径。

回归测试编译执行实际补丁中的恢复代码，覆盖 SIP 通道消失、成功挂断确认、重复结束事件、
活动及多通话保护、语音探测暂时失败后恢复、永久失败次数限制和排队期间不重复探测。

本修复不提供手机后台推送。Groundwire 的本地推送仍需设置正确 Wi-Fi SSID，且网络可访问 SIP 服务。

## 构建与验证（2026-11-25）

驱动修复提交为 `b6516d6`。新镜像为 `cellar/gateway:single-b6516d6-amd64` 和
`cellar/gateway:single-b6516d6-arm64`。本次只替换驱动模块，应用及 Asterisk 沿用对应架构
已交付的运行时基线；两种架构都重新编译驱动，并验证实际 Asterisk 模块加载成功。

- Python 安装、打包等测试：42 项通过。
- 实际补丁 C 代码回归：4 组通过；ARM64 构建中也编译并模拟执行。
- 从最终离线包加载镜像，在无网络、无 USB、独立临时数据卷中启动：两种架构均 healthy，
  首次安装状态正确，`chan_quectel.so` 为 Running，ELF 架构匹配。
- `tests/quectel_virtual_modem.py` 用宿主机 PTY 模拟模块，容器无网络、不映射真实 USB、
  不接触生产数据。第一次 `AT+QPCMV?` 返回 ERROR，随后返回有效能力；再配置未注册的
  SIP 分机，连续三次注入来电，仅回复挂断 OK，不发送结束事件，验证驱动通道回到零。
  AMD64 原生与 ARM64 模拟运行均通过：语音查询第二次成功，三次来电均释放。

复现测试（Linux、Docker，需允许挂载新建的 PTY）：

```sh
python3 tests/quectel_hangup_regression.py /path/to/pristine/chan_quectel
python3 -m unittest discover -s tests -p 'test_*.py'
python3 tests/quectel_virtual_modem.py cellar/gateway:single-b6516d6-amd64 --startup deploy/asterisk/start.sh
python3 tests/quectel_virtual_modem.py cellar/gateway:single-b6516d6-arm64 --startup deploy/asterisk/start.sh
```

ARM64 在 x86 宿主机执行需已有 QEMU/binfmt 支持；安装包本身不依赖模拟器。
虚拟模块不验证 USB 驱动、真实 SIM、运营商信令和通话音频。修复后的真机呼入、呼出、
锁屏后台来电仍需人工验收。已有设备升级请遵循离线安装说明第六节，保留项目名、配置和数据卷。
