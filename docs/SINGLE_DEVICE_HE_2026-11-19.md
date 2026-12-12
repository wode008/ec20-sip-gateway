# he 单设备版回退记录 · 2026-11-19

后续已在此单设备基线上发布[未接来电取消修复](SINGLE_DEVICE_RING_CANCEL_FIX_2026-11-19.md)；
下文保留当时回退过程和备份信息，当前部署版本与镜像以该修复记录为准。

he（SentinelX `host_cc2c2d1071f34946`）已回退至精确提交
`25a7091c8eaf5d44dc38dd2e8e0426f24e60fbc2`。生产目录为
`/home/he/ec20isp`，保持 detached HEAD 和干净工作区。
本记录、镜像固定文件和新增验证脚本单独提交，不改变生产源码基线。
本机 `release/single-device` 工作区未修改。

## 版本与镜像来源

回退前部署目录为 `b4a4f5c2f2d4a3a29b590df4b2bfbe6da18bb8e1`，但运行的是
`ec20isp-gateway:release-4a331ef`，镜像 ID 为
`sha256:bd2ca47d54794b10936e6f03ff9919a38577e9a2648a75cd64b25cfe174b7ba7`。
因此不能单凭目录 HEAD 判断回退前实际运行代码。

服务器原本没有目标提交；已通过完整 Git bundle 导入并校验目标 SHA，
从未修改的目标工作区和原 Dockerfile 构建 `ec20isp-gateway:single-25a7091`。
构建镜像带有 `org.opencontainers.image.revision` 精确提交标签。
最终镜像固定为：

```text
ec20isp-gateway@sha256:8a6da72e0e028ec5642f3748d683a7b296f38d0e772d7a1038cec18478c89936
```

新镜像与旧 `before-6800556` 镜像的全部 RootFS 层完全一致，验证了该旧镜像
的实际文件内容对应本次基线。`before-25a7091` 的拨号配置与目标不同，未使用。
构建工具 buildx 从主机配置的 Ubuntu 软件源下载，仅解包到本次构建工具目录，
没有安装系统软件包或修改 Docker/SentinelX 策略。

## 备份和数据兼容性

备份目录（仅 root 可访问）：

```text
/home/he/ec20isp-backups/20261119T083326Z-before-25a7091
```

包含 `source.tar.gz`（含 Git 和原 `.env`）、`volumes.tar.gz`（三个原持久卷）、
`gateway.sqlite` 在线一致性副本、`running-image.tar`、原容器/镜像检查信息、
`manifest.json` 和 `SHA256SUMS`。初次卷快照在确认无通话后短暂暂停容器生成；
切换前停止容器后又生成了 `cutover/volumes.tar.gz`、`cutover/gateway.sqlite`。

已实际解包源码备份并校验原 HEAD、原 `.env`；已用 `docker load` 加载镜像备份并
核对原镜像 ID；已用卷备份启动隔离容器验证旧版登录、记录读取及 SIP 配置。
隔离容器无网络、无设备映射，临时密码只写入数据副本，验证后已删除容器。

多设备库增加 `lines`、`users` 表，以及 `sms.line`、`calls.line`，默认值均为
`quectel0`。当前只有该默认线路，旧版查询和省略新字段的插入均通过。
没有删表、降级数据库或清空数据。切换前后逐行比较 `settings`、`sms`、`calls`、
`users`、`lines` 完全一致，SQLite 完整性检查为 `ok`；原 `.env` 及配置卷文件的
SHA256 完全一致。保留 329 条短信、702 条通话、1 个管理员、1 个多设备用户和
1 条线路。多设备用户配置保留，但旧版启用原单设备分机 `1002`。

## 已通过验证

- 目标源码：Go `go test -count=1 ./...`；前端 12 项测试及生产构建；原型 3 项测试。
- 新增兼容性回归：6 项，包括 WAL 读取、原文件不变、不兼容新字段和多线路拒绝。
- 新增脚本对备份库和在线库的旧版读写兼容验证；所有试写仅发生在内存副本。
- 隔离容器：使用备份数据登录，读取各 200 条短信/通话分页及 35 条日志，SIP 为 `1002`。
- 正式容器：健康检查正常，重启计数为 0；网页和 2 个静态资源正常；初始化入口已关闭，受保护接口拒绝匿名访问。
- Asterisk 22.12.0、`chan_quectel.so` Running、AMI 网关连接正常；UDP SIP OPTIONS 返回认证挑战 401。
- 正式端点仅 `1002`，监听 `192.168.10.6:5060/UDP`；没有注册联系人、活动通话或主动拨号。

日志中存在基线自带的可选 Asterisk 模块配置缺失提示；核心 SIP、AMI 和
EC20 驱动均正常加载。本次未更改基线来消除这些提示。

## Linphone 与 EC20 回退时状态

后台：[http://192.168.10.6:8080](http://192.168.10.6:8080)。管理员及密码保持原值。
Linphone 用户名和认证用户名填 `1002`，域名填 `192.168.10.6`，UDP，端口 `5060`，
使用原单设备 SIP 密码；也可登录后台生成导入二维码。多设备版生成的 `u-…` 账号
不用于旧版注册。

用户已明确选择稍后接回 EC20、先完成回退。主机当前没有 `/dev/serial/by-id`
和原 USB 串口，因此正式容器暂不添加硬件映射；`quectel0` 为 Not connected，
尚不能验收蜂窝通话、SIM、运营商或音频。未执行模块初始化、AT 命令、拨号或短信发送。

运行时使用基础 Compose 和外置镜像固定文件：

```sh
cd /home/he/ec20isp
docker compose -f compose.yaml \
  -f /home/he/ec20isp-deployment/compose.single-device.yaml \
  up -d --no-build --wait
```

设备接回后先核对原 `.env` 中两个串口路径和权限。确认后可重新创建容器以加入
`compose.hardware.yaml`（本次没有执行以下命令）：

```sh
docker compose -f compose.yaml -f compose.hardware.yaml \
  -f /home/he/ec20isp-deployment/compose.single-device.yaml \
  up -d --no-build --wait
```

该命令会启动驱动的正常设备连接流程；在用户要求继续检查硬件前不执行。
不要用 `--build` 或切换到多设备分支覆盖这次精确部署。

## 恢复路径

恢复前先停止网关并另存当时的数据。原源码可从 `source.tar.gz` 解包到新目录，
先核对 `.env`、Git HEAD 和 Compose；原镜像可用 `docker load -i running-image.tar`
恢复，标签为 `ec20isp-gateway:rollback-20261119t083326z`，精确 ID 见上文。
用外置 Compose 将 image 指向该备份镜像，`pull_policy: never`，再以 `--no-build`
启动。设备缺席时仍省略硬件覆盖文件。当前数据库额外表完整保留，恢复多设备镜像
时可沿用现有数据；若需恢复切换前的完整数据快照，应在停止容器并备份后，恢复
`cutover/volumes.tar.gz` 中的三个卷，保留原 UID/GID。

备份目录内 `verification/` 保存新增验证脚本，`baseline-tests.log`、
`isolated-runtime-verification.json`、`production-verification.json` 保存验证结果。
源码及镜像备份的实际恢复测试没有替换运行中的生产服务。

## 16:55 接回模块后的硬件映射修复

用户接回模块后，he 已枚举出原 `ttyUSB0`–`ttyUSB3`。AT 的 `if02` 和音频的
`if01` 稳定路径与原 `.env` 完全一致，设备组均为 `20`；串口未被其他进程占用，
ModemManager 未运行。未识别的原因是回退时省略了硬件映射，容器内没有这两个设备。

确认没有活动通话后，已将当前容器信息、配置摘要、三个卷和 SQLite 一致性副本
备份到 `/home/he/ec20isp-backups/20261119T085521Z-before-hardware-map`，随后使用
`compose.yaml`、`compose.hardware.yaml` 和外置镜像固定文件，以 `--no-build`
重建容器。生产 HEAD 及镜像摘要保持上文的精确基线，原 `.env` 和 SIP 配置文件
摘要不变，原短信/通话 ID 完整保留；数据仍为 329 条短信、702 条通话。

实际检查结果：

- AT 和音频分别映射到 `/dev/ec20-at`、`/dev/ec20-audio`，进程具备读写权限及串口组。
- 模型 `EC20F`，固件 `EC20CEFAGR08A03M4G`，线路 `quectel0` 为 `Free`。
- SIM 已识别，网络注册 `Registered, home network`，运营商 `CHN-CT`（中国电信），信号 `22, -69 dBm`。
- 驱动报告 Voice/SMS 均为 `Yes`。Mode/Submode 仍报告 `No Service`，未据此推断实际通话或音频质量。
- 容器健康、AMI 正常，网页及 SIP OPTIONS 认证挑战验证通过；没有 Linphone 注册联系人，0 次已处理通话。
- 5 项新增硬件映射回归测试通过；连同兼容性测试共 11 项通过。

没有手动发送初始化/调试 AT 命令、主动拨号或发送短信。驱动按基线执行正常设备连接流程。
容器重建使原后台会话失效，网页刷新后需要用原账号重新登录；此后可查看最新设备状态。
后续重建应使用上文包含 `compose.hardware.yaml` 的启动命令。

另外，回退后的浏览器旧首页缓存曾导致白屏；带版本参数的
[后台地址](http://192.168.10.6:8080/?v=25a7091)已在实际浏览器验证可显示登录页。
