# Cellar 单设备版离线安装说明

本包包含编译好的网页后台、Asterisk 和 EC20 驱动。安装过程中不下载软件、不构建镜像，
不附带任何客户账号、短信或通话数据。请先阅读包内 `VERSION.json` 的架构和验证状态。

## 一、安装前准备

- Linux 主机，USB 接入该主机；使用本机 Docker Engine、Compose v2 和 Python 3.8 或更新版本。
  Compose 必须支持 `up --wait --wait-timeout --pull`，安装工具会检查；旧版需在断网前更新。
- Docker 命令可用且有操作权限。需要 sudo 的设备，以下命令在前面加 sudo。
- amd64 包用于 x86_64，arm64 包用于 aarch64/arm64；查看：`uname -m`。
- 主机内核必须已能识别 EC20 的 USB 串口。容器镜像不提供宿主机内核驱动。
- 手机与主机在可互通的可信局域网。准备本机固定局域网 IPv4 地址。
- 预留至少 2 GB 可用磁盘空间，保存安装包、导入镜像和数据。
- 网页 TCP 8080、AMI 本机 TCP 5039、SIP UDP 5060 不得冲突；RTP 使用 UDP 10000–10049。

本包不包含 Docker、Compose、Python 或 NAS 的 USB 驱动安装包。完全断网的客户，需提前
由设备管理员准备这些依赖；NAS 依厂商支持方式安装。Windows/macOS Docker Desktop
和远程 Docker context 不在本交付的正式安装范围。

## 二、复制和解压

把相应架构的 `.tar.gz` 复制到客户设备，文件名以实际收到的为准。

```sh
tar -xzf cellar-single-RELEASE_VERSION-linux-amd64.tar.gz
cd cellar-single-RELEASE_VERSION-linux-amd64
```

发行包内会把 `RELEASE_VERSION` 替换为实际程序版本；查看源码文档时需按收到的文件名填写。
ARM 客户将上面文件名中的 `amd64` 换成 `arm64`。安装工具会自动校验安装包内的文件，如提示校验失败，请重新复制安装包。
请将解压目录保留在固定位置；生成的 `.env` 含内部密钥，勿公开或发给其他客户。

## 三、插入模块并运行安装工具

```sh
ip -br address
python3 install.py
```

安装工具自动识别已支持的 EC20 兼容接口，并把同一模块的控制口、音频口配成一组。
客户只需选择模块，无需辨认 AT、音频、诊断端口或其他无关 USB 串口。

只有一个已支持模块时，回车即可确认使用：

```text
发现 1 个已支持的 EC20 兼容模块，控制口和音频口已自动配对。
1. EC20 兼容模块
回车使用此模块；r 重新扫描；m 高级手动选择串口:
```

接入多个模块时，按模块序号选择；如无法区分，请只连接目标模块，再输入 `r` 重新扫描。
未找到完整、可自动配对的模块时，工具会提示检查供电、USB 线和宿主机驱动，
也可输入 `m` 进入高级手动选择。未知型号不会仅凭 tty 编号猜测接口用途。

高级模式会列出全部 USB 串口的名称、VID/PID、接口号、稳定路径和实际 tty 设备，
依次按序号选择 AT、音频口；在端口列表中输入 `m` 可手工填写路径。
不能重复选择同一端口，已识别的 USB 设备信息用于限制同模块配对。

当前自动配对支持已验证的 Quectel `2c7c:0125`：if02 为控制口、if01 为音频口，
两者必须来自同一个 USB 模块且各自唯一。优先保存 `/dev/serial/by-id/` 稳定路径，
其次为 `by-path`，缺少稳定路径时使用实际 tty 路径。
扫描只读取 `/dev` 和 `/sys` 设备信息，不打开串口，也不发送 AT 指令。

也可以明确指定（路径中的设备序列号须换成客户实际值）：

```sh
python3 install.py --lan-ip 192.168.1.20 \
  --at-device /dev/serial/by-id/实际设备-if02-port0 \
  --audio-device /dev/serial/by-id/实际设备-if01-port0
```

网页端口冲突时添加 `--web-port 8088`。首次安装默认 Docker 项目名为 `cellar`；
多套独立测试环境可显式添加 `--project-name 名称`，但同一地址上的 SIP 5060 不能重复占用。

工具执行：文件/架构校验 → 设备和端口检查 → 生成权限为 600 的独立 `.env` →
导入本地镜像 → 核对镜像身份 → 以禁止拉取、禁止构建的方式启动并等待健康检查。
不会读取或初始化串口来猜测型号。服务启动后，驱动会执行正常的设备连接流程。

如仅需检查并生成配置，使用 `--configure-only`；该模式不会导入镜像或启动容器。
已有 `.env` 或同名容器时，工具会停止，避免覆盖配置和数据。

## 四、后台与手机设置

1. 打开工具显示的 `http://本机IP:网页端口`。
2. 首次部署时在可信局域网内立即创建管理员。管理密码和 SIP 密码均至少 12 个字符；
   SIP 密码按网页要求使用英文字母、数字和 `_ + . @ ! -`。
3. 查看“设备与线路”，依次确认模块、SIM、网络注册状态。
4. 在“系统设置”生成 Linphone 导入二维码并用手机导入；二维码包含账号信息，勿外传。
5. 手工配置时，用户名/认证用户名为设置的 SIP 分机，服务器为本机局域网 IP，UDP 5060。

软件健康不等于蜂窝线路可用。检查顺序：服务已启动 → 模块已连接 → SIM 已注册 →
Linphone 已注册 → 用户手动验收双向语音、主叫取消、接听后挂断、短信。
本工具不自动拨打电话、发短信、恢复出厂或刷固件。

## 五、日常启动、停止和排错

在解压目录执行；这些命令读取本目录 `.env`，不需要重新运行首次安装工具。

```sh
docker compose -f compose.yaml ps
docker compose -f compose.yaml logs --tail 80 gateway
docker compose -f compose.yaml stop
docker compose -f compose.yaml up -d --no-build --pull never --wait
docker compose -f compose.yaml exec gateway asterisk -rx 'quectel show devices'
docker compose -f compose.yaml exec gateway asterisk -rx 'pjsip show contacts'
```

- 主机没有串口：先检查供电、USB 线和主机驱动；容器无法修复主机未识别的硬件。
- 串口权限错误：检查 `.env` 中组 ID 和实际 `stat -Lc '%g' 串口路径` 是否一致。
- 重新插拔后不连接：确认稳定路径未变、没有活动通话后，执行上述启动命令并加
  `--force-recreate`，刷新 Docker 设备映射。
- 启动失败：查看日志。安装已生成 `.env` 后不会自动覆盖；保留它，修复原因后手工导入
  `docker load -i gateway-image.tar`，再运行上述启动命令。
- 手机未注册：核对分机、密码、地址、UDP 和网络；主机多网卡时核实选用的 IP。
- 网页白屏：强制刷新或换无痕窗口，避免缓存旧版首页。

## 六、升级、备份及恢复

本安装入口针对首次部署，升级采用以下受控流程，不自动迁移或删除数据：

1. 记录旧目录、版本、项目名；确保没有通话和短信发送任务，再停止旧容器。
2. 备份旧 `.env`、Compose、镜像，并在容器停止后备份三个数据卷：sip-config、modem-data、
   admin-data。实际卷名前缀与 COMPOSE_PROJECT_NAME 相同，可用 `docker volume ls` 查看。
3. 解压新包并校验，执行 `docker load -i gateway-image.tar`。
4. 将旧 `.env` 复制到新目录；仅把 `CELLAR_IMAGE` 改为新包 `VERSION.json` 中的 `image_tag`，
   保留项目名、密钥、IP 和串口设置。不要运行首次安装工具生成一套新配置。
5. 在新目录执行禁止构建/拉取的启动命令，检查软件、模块、手机和记录，并手动验收。
6. 回退前核对数据库兼容性。兼容时使用旧目录和旧 `.env` 启动；不兼容时，由管理员先保存
   升级后的数据，再恢复升级前的完整镜像/配置/数据快照，不直接用旧程序打开新库。

更换解压目录不会自动更换数据卷，前提是 COMPOSE_PROJECT_NAME 保持一致。
卸载容器后数据卷仍应保留；不要执行 `down -v` 或清理卷命令。

## 七、验证范围

`VERSION.json` 中 native-smoke 表示在对应架构执行过软件启动检查；emulated-smoke
表示只在模拟器上完成检查。模拟通过不等于 ARM 真机 USB、音频及 NAS 驱动已验证。
amd64 对应软件基线已在 he 的 EC20F 上验证呼叫取消；客户设备仍须按第四节自行验收。
