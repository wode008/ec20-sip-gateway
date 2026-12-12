# NAS 部署和验收

使用 Linux NAS 上的 Docker Engine 和 Compose。Asterisk 与后台使用主机网络：SIP 和网页监听指定的局域网地址，AMI 只监听本机回环。RTP 使用 UDP 10000–10049。在 NAS 防火墙中将网页 TCP 8080、SIP UDP 5060 和 RTP UDP 10000–10049 限制在可信的家庭局域网内。后台通过局域网 HTTP 提供服务。

网页后台和 Asterisk 在同一个 `gateway` 容器内运行，由 Supervisor 管理；日志通过 `docker compose logs gateway` 查看。

## 1. 配置部署

```sh
cp .env.example .env
ls -l /dev/serial/by-id/
stat -Lc '%g %n' /dev/serial/by-id/*
openssl rand -hex 24
```

编辑 `.env`：

| 参数 | 填写内容 |
| --- | --- |
| `LAN_IP` | NAS 的固定局域网 IPv4；本机测试可以使用 `127.0.0.1` |
| `AMI_SECRET` | 使用命令生成的随机字符串，供容器内 Asterisk 与后台 API 通信 |
| `EC20_AT_DEVICE` | EC20 的 AT 口，优先使用稳定的 `/dev/serial/by-id/…` 路径 |
| `EC20_AUDIO_DEVICE` | EC20 的串行音频口，优先使用稳定的 `/dev/serial/by-id/…` 路径 |
| `SERIAL_GID` | 串口设备文件所属的数字组 ID |

Asterisk 镜像从源码构建 Asterisk 22.12.0 和 [固定的驱动版本](https://github.com/biaide/asterisk-chan-quectel/tree/005f74f11a8bac5102e17a6d092136f20336f4db)。Dockerfile 可在 amd64 或 arm64 Linux 主机上原生构建。部署使用 EC20 的 AT 与串口音频接口，需确保这两个串口设备已连接并映射给容器。

```sh
docker compose -f compose.yaml -f compose.hardware.yaml config --quiet
docker compose -f compose.yaml -f compose.hardware.yaml up -d --build --remove-orphans
docker compose logs --tail 80 gateway
```

## 2. 初始化和使用

1. 打开 `http://NAS地址:8080`，创建管理员账号，查看 EC20 检测结果，设置 SIP 账号并应用。尚未初始化时，局域网内任何访问者都可以创建首个管理员；初始化完成后入口自动关闭。
2. 登录后台的“系统设置”，点击“生成导入二维码”，在 Linphone 中扫码添加账号。二维码含 SIP 密码，仅在可信局域网生成和扫描；导入链接 10 分钟失效。也可手动添加第三方 SIP 账号：用户名和认证用户名均填后台显示的分机，SIP 域名填写 NAS 局域网地址（不带端口），传输选 UDP，端口 5060。在后台设备页刷新并确认已注册。
3. 在 Linphone 直接拨打号码。发送短信时，以 `sip:手机号码@NAS地址` 创建单聊并发送纯文本，例如 `sip:+8613800000000@192.168.1.20`。第一版发出短信限制为单段，最多 70 个可用 UCS-2 编码的字符。也可从网页后台发出短信。
4. 来电转给已注册的 Linphone。Linphone 在线且可接收 SIP MESSAGE 时，网关会转发已保存的蜂窝短信。

Linphone 的 SIP 消息确认表示服务器接收了 SIP 请求。网页短信记录中的“已提交蜂窝网络”来自模块发送事件，“已交给 SIP 服务”表示 Asterisk 接受了转发请求。两者都不表示收件人已收到。

## 3. 真机验收

- 确认设备页识别出 EC20、SIM 和运营商；确认 Linphone 注册。
- 用第二部电话分别呼入和呼出，验证来电号码、双向语音、拒接及双方挂断。通话中再发一条短信，确认驱动和音频不受影响。
- 用第二部电话与 Linphone 双向发送单条中文短信，核对接收内容及后台记录。让 Linphone 暂时离线，验证保存的来信会在重新注册后转发。
- 补发时短信正文首行显示网关从 EC20 读取短信时记录的北京时间。手机返回 SIP 成功回执后，网关将短信标为已接收并停止重试。升级前标为「已交给 SIP 服务」的记录缺少手机回执，仍保留在网页收件箱中。
- 重启容器，确认配置和 SQLite 记录保留；重新插拔模块后检查状态。如果 NAS 重新枚举了设备节点，可重新创建 `gateway` 容器以刷新 Docker 设备映射。
- 检查手机锁屏或后台状态下的来电表现。首版没有移动推送服务，来电依赖 Linphone 保持可用注册。

设备排查：`docker compose exec gateway asterisk -rx 'quectel show devices'`；线路排查：`docker compose exec gateway asterisk -rx 'pjsip show contacts'`。记录依赖后台保持 AMI 连接，Asterisk 不会补发后台停机期间错过的事件；已写入数据库的短信和记录会保留。

## 4. 无硬件的 Compose 验证

在可丢弃的新测试部署中，设置 `LAN_IP=127.0.0.1`，向环境导出随机测试 `AMI_SECRET`，运行：

```sh
docker compose up -d --build --wait
SMOKE_SMS_RECEIPTS=1 python3 tests/compose_smoke.py
```

此验证覆盖容器启动、初始化、SIP UDP 注册、后台状态和 SIP 短信回执，不依赖串口或音频设备。启用短信回执验证时，需在运行脚本的环境提供同一测试部署的 `AMI_SECRET` 和 `AMI_PORT`（默认 5039）。硬件验收仍需执行上一节。
