# EC20 SIP Gateway

**把 EC20 模块连接到 Linux NAS，用手机 App 或 SIP 电话机接打手机号码。**

EC20 SIP Gateway 是一个运行在 Linux 主机上的家庭电话网关。它通过 EC20 模块和 SIM 卡接入蜂窝网络，通过 SIP 连接手机或桌面话机，并提供网页后台管理设备、电话和短信。

软件免费使用。已经有兼容模块的用户可以自行部署；需要购买硬件的用户可查看下方的兼容硬件说明。

[离线安装说明](docs/OFFLINE_INSTALL.md) · [部署与验收](docs/DEPLOYMENT.md) · [兼容硬件](#兼容硬件) · [常见问题](#常见问题)

## 网页管理后台

**设备总览**

![设备总览](docs/images/overview.png)

<details>
<summary>查看更多后台截图</summary>

**通话记录**

![通话记录](docs/images/calls.png)

**短信**

![短信](docs/images/sms.png)

**设备与线路**

![设备与线路](docs/images/device.png)

**系统设置**

![系统设置](docs/images/settings.png)

**公网通话与服务连接信息**

![公网通话与服务连接信息](docs/images/connections.png)

**运行日志**

![运行日志](docs/images/logs.png)

</details>

## 能做什么

- **接打电话**：通过 EC20 的 SIM 卡接听和拨打蜂窝电话，使用手机 SIP App 或 SIP 话机通话。
- **网页管理**：查看模块、SIM 卡、网络、SIP 注册状态、通话记录和运行日志。
- **短信收发**：在网页查看和发送短信，并可通过支持 SIP MESSAGE 的客户端收发基础文本消息。
- **简化安装**：安装工具扫描已支持的 USB 模块，自动配对 AT 控制口和音频口。
- **局域网和公网配置**：默认在可信局域网使用；需要公网通话时，可在后台配置公网地址和局域网网段，并按网络环境配置 SIP 和 RTP 转发。
- **容器部署**：采用 Docker 和 Compose，提供面向 Linux x86_64 和 ARM64 的构建与离线安装方案。

当前版本面向**单模块、单路蜂窝通话**。手机后台来电表现取决于 SIP 客户端和网络环境。

## 工作方式

```text
外部手机 ←→ 蜂窝网络 ←→ SIM 卡 + EC20 ←→ Linux NAS / Cellar
                                               ↕ SIP
                                        手机 App / SIP 电话机
                                               ↕
                                           网页管理后台
```

容器内运行 Asterisk、EC20 驱动和网页管理服务。手机 App 或 SIP 话机使用后台设置的 SIP 账号连接网关。

## 兼容硬件

- **模块**：已验证 Quectel EC20F（EC20CEFAG 系列）；实际可用性取决于固件、语音能力、接口和运营商网络。
- **USB 接口**：安装工具当前支持识别 USB ID `2c7c:0125`，将接口 `if02` 配对为 AT 控制口、`if01` 配对为音频口。其他型号或接口布局需要单独确认。
- **SIM 卡和网络**：SIM 卡需开通所需的语音及短信服务，模块必须能够在当地运营商网络中注册并完成语音通话。
- **终端**：可手动配置的 SIP 客户端或 SIP 电话机，例如 Linphone、Groundwire 和 SIP 桌面话机。短信收发还取决于客户端对 SIP MESSAGE 的支持。

### 硬件选购

以下为项目维护者的商品，使用闲鱼 App 扫描图片中的二维码即可查看商品详情。已有兼容模块的用户可以自行使用。

<table>
  <tr>
    <th>EC20 模块</th>
    <th>EC20 家庭 SIP 网关</th>
  </tr>
  <tr>
    <td align="center"><a href="docs/images/ec20-module-xianyu.jpg"><img src="docs/images/ec20-module-xianyu.jpg" alt="EC20 模块商品及闲鱼二维码" width="280"></a></td>
    <td align="center"><a href="docs/images/ec20-gateway-xianyu.jpg"><img src="docs/images/ec20-gateway-xianyu.jpg" alt="EC20 家庭 SIP 网关商品及闲鱼二维码" width="280"></a></td>
  </tr>
</table>

## 安装前准备

- Linux 主机，架构为 `x86_64`（amd64）或 `aarch64`（arm64），EC20 通过 USB 接入该主机。
- 主机已安装 Docker Engine、Docker Compose v2 和 Python 3.8 或更新版本，并具备执行 Docker 的权限。
- 主机能识别 EC20 USB 串口，准备好可用的局域网 IPv4 地址。
- 建议预留至少 2 GB 磁盘空间。默认使用网页 TCP 8080、SIP UDP 5060 和 RTP UDP 10000–10049。

离线安装包不包含 Docker、Compose、Python 或主机 USB 驱动。具体要求和版本对应关系见[离线安装说明](docs/OFFLINE_INSTALL.md)。

## 快速开始

1. 将 EC20 模块、天线和已开通服务的 SIM 卡连接到 Linux 主机。
2. 下载与主机架构对应的**已发布离线安装包**，复制到主机并按安装说明解压。
3. 在解压目录运行 `python3 install.py`，选择检测到的模块并填写主机局域网地址。
4. 在浏览器打开安装程序显示的后台地址，创建管理员并设置 SIP 账号。
5. 在手机 App 或 SIP 话机中填写 SIP 账号、密码、主机地址和 UDP 端口 5060，确认注册后测试呼入、呼出和双向声音。

在 [GitHub Releases](https://github.com/wode008/ec20-sip-gateway/releases/latest) 下载与主机架构对应的离线安装包。完整命令和故障排查请参阅[客户离线安装说明](docs/OFFLINE_INSTALL.md)。

## 常见问题

**模块未连接怎么办？** 先检查模块供电、USB 线、主机串口驱动和设备映射。拔插模块后如设备号发生变化，可能需要在无通话时重新创建容器，详见安装文档。

**为什么注册成功却没有声音？** SIP 信令和 RTP 音频都需要网络可达。公网或内网穿透场景下，请检查后台公网地址设置、SIP UDP 端口及 RTP UDP 10000–10049 的转发配置。详见[公网通话配置](docs/PUBLIC_NETWORK_AUDIO_2026-12-12.md)。

**手机锁屏后能收到来电吗？** 这取决于 SIP 客户端的后台注册或推送方式，以及客户端与网关之间的网络连通性。配置后请实际测试锁屏来电。

## 文档与反馈

- [客户离线安装说明](docs/OFFLINE_INSTALL.md)
- [NAS 部署和验收](docs/DEPLOYMENT.md)
- [产品设计](PRODUCT_DESIGN.md) · [技术方案](docs/TECHNICAL_PLAN.md)
- [纯前端原型](demo/README.md)

遇到问题时，请提供软件版本、主机架构、模块型号、操作步骤和相关日志。分享前请去除密码、电话号码、SIM 卡及设备标识等信息。

## 开发检查

开发环境需要 Go 1.25、C 编译器和 Node.js 22。网页生产构建由 Go 服务提供。

```sh
go test ./...
npm ci --prefix web
npm test --prefix web
npm run build --prefix web
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p 'test_*.py'
```

Linux 上可使用不带硬件映射的 `compose.yaml` 构建和启动容器，验证首次配置及 SIP 注册。实际接入 EC20 时还需要 `compose.hardware.yaml`。Docker 构建包含驱动补丁的回归检查。

## 许可证与致谢

项目许可证和第三方组件许可信息将在公开发布前确定并补充。项目使用 Asterisk 和 EC20 通道驱动，感谢相关开源项目及贡献者。
