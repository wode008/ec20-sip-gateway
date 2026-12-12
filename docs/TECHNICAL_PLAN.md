# EC20CEFAG SIP 网关 MVP 技术方案

## 1. 方案概述

采用 Asterisk 作为 SIP/PBX 核心，通过 `chan-quectel` 驱动连接 EC20CEFAG；另建轻量网页管理应用，提供首次部署向导、状态查看和配置管理。整体以 Docker Compose 部署，首版仅面向家庭局域网和单张 SIM 卡。

推荐从 **Asterisk 22 LTS** 开始评估，并固定 Asterisk 版本及 `chan-quectel` 的具体仓库和 commit。选择 22 LTS 是为了兼顾维护周期和驱动兼容性；不跟随刚发布的新版本，直到选定驱动完成构建与集成验证。

## 2. 系统组成

```mermaid
flowchart LR
    Phone[Linphone]
    Web[网页后台\nVue 3]
    API[管理 API\nGo]
    PBX[Asterisk\nPJSIP + dialplan + chan-quectel]
    Modem[EC20CEFAG\nAT 串口 + USB 音频]
    SIM[SIM 卡与蜂窝网络]
    DB[(SQLite 持久化数据)]

    Phone <-->|SIP / RTP / SIP MESSAGE| PBX
    Web <--> API
    API <-->|受限管理接口 / 运行状态| PBX
    API --> DB
    PBX <-->|AT / serial audio| Modem
    Modem <--> SIM
```

### 单容器运行时

- 同一容器运行固定版本的 Asterisk、PJSIP、`chan-quectel` 驱动和网页后台进程。
- PJSIP 处理 Linphone 账号注册；dialplan 处理呼叫路由和 SIP MESSAGE。
- `chan-quectel` 负责 EC20 的拨号、来电、挂断、串口音频及短信操作。
- 通话限定为每个 EC20 一路并发。

### 网页管理应用

- 前端使用 Vue 3，管理 API 使用 Go；API 与 Asterisk 使用仅在容器内部开放的管理接口交互。
- 单机配置与短信记录使用 SQLite，存放在持久化卷中。
- 管理 API 负责初始化向导、配置校验与生成、Asterisk 状态展示，以及短信和运行日志的呈现。
- 管理应用不直接占用 EC20 串口或音频设备；只有 Asterisk 进程访问这些设备。
- Supervisor 管理两个进程并将其日志输出到容器日志；AMI 只在主机回环地址监听。

## 3. 通话与短信处理

### 通话

- Linphone 作为 PJSIP 客户端注册到 Asterisk。
- 呼出时，dialplan 将号码路由到 EC20 通道；EC20 通过蜂窝网络拨号。
- 蜂窝来电由驱动上报给 Asterisk，再路由到 Linphone。
- 语音由 Asterisk 在 SIP RTP 与 EC20 串口音频接口之间桥接。

### 短信

- Linphone 发出的 SIP MESSAGE 进入 Asterisk 的消息上下文；服务端将消息内容和目标号码交给 EC20 驱动发送蜂窝短信。
- EC20 收到短信后，由驱动通知 Asterisk；服务端将内容转成发给 Linphone 的 SIP MESSAGE。
- 管理应用保存必要的收发记录和发送结果。MVP 支持基础文本和中文短信，不做 MMS。

开始实现前要在选定驱动分支中确认 SIP MESSAGE 到蜂窝 SMS、以及反向转发的实现接口；不同 `chan-quectel` 分支的功能和命令接口并不完全相同。

## 4. 首次部署与网页后台

首次打开网页后台时进入初始化向导：

1. 创建管理员账号和密码。
2. 从 Asterisk/驱动状态确认 EC20 设备、串口、音频设备及 SIM/网络状态。
3. 设置 Linphone 使用的 SIP 账号和密码。
4. 校验并保存配置，生成 Asterisk 配置并应用。
5. 展示 Linphone 服务器地址、账号、密码及注册状态。

完成初始化后，后台提供设备和网络状态、SIP 注册状态、短信记录、日志查看及必要配置修改。后台与 SIP 服务首版只在局域网提供访问。

## 5. 容器与 NAS 部署

- 使用 Docker Compose 运行一个 `gateway` 服务容器；容器内包括 Asterisk 与网页后台，SQLite 与配置文件使用持久化卷。
- 在同一镜像内编译并安装 Asterisk 和对应的 `chan-quectel`，避免运行时模块与 Asterisk 版本不匹配。
- 为 `amd64` 和 `arm64` 构建镜像；Asterisk 与驱动需在每个目标架构分别构建。
- 只将所需的 EC20 AT 与串口音频设备映射给网关容器，并通过稳定设备路径配置。
- 在 NAS 局域网发布 SIP、RTP 和网页后台端口；SIP 配置使用 NAS 的局域网地址。

## 6. 实施顺序

1. **固定驱动候选和 Asterisk 基线**：检查分支维护状态、功能接口、许可证；构建候选 Asterisk 22 镜像。
2. **完成软件集成验证**：在已确认可用的 EC20 硬件上验证驱动加载、呼入/呼出双向语音、SIP MESSAGE 与短信双向转换。此步骤验证驱动与 Asterisk 的组合，不重复做硬件功能确认。
3. **实现通话与短信配置**：将稳定工作的拨号计划、PJSIP 和驱动配置整理成模板，并为短信转换补齐自动化测试。
4. **实现网页后台和初始化向导**：接入配置生成、服务状态、日志、短信记录和 Linphone 参数展示。
5. **完善 Compose 部署**：增加持久化、健康检查、开机自启和 `amd64`/`arm64` 镜像构建。

## 7. 主要技术风险

- **驱动分支与型号覆盖**：公开分支对 EC20 的说明不等于已在 EC20CEFAG 上验证；应选定具体 commit 并先跑通软件集成，再锁定生产版本。
- **Asterisk 版本兼容**：`chan-quectel` 是原生通道模块，需要与目标 Asterisk 版本、架构共同构建和测试。
- **Linphone 消息互通**：短信界面实际依赖 Linphone 的 SIP 即时消息功能，需验证一对一文本消息的格式和回执行为。
- **设备映射差异**：NAS 系统的设备权限和串口名可能不同，向导和部署文档应提供可诊断的设备状态。
- **许可证**：所选 `chan-quectel` 分支采用的许可证需纳入镜像分发方案审查；常见分支为 GPL-2.0。

## 8. MVP 验收

- Docker Compose 在目标 NAS 架构启动后，网页向导能完成初始化并展示 Linphone 参数。
- Linphone 可注册并完成蜂窝呼入、呼出、接听、拒接、挂断和双向语音。
- Linphone 与 EC20 可双向收发基础文本及中文短信。
- NAS 重启后配置、短信记录保留，服务自动恢复；网页后台可显示设备、服务及错误状态。

## 参考资料

- [Asterisk 版本支持策略](https://docs.asterisk.org/About-the-Project/Asterisk-Versions/)
- [Asterisk PJSIP `message_context` 配置](https://docs.asterisk.org/Latest_API/API_Documentation/Module_Configuration/res_pjsip/)
- [`chan-quectel` EC20 兼容分支](https://github.com/biaide/asterisk-chan-quectel)
- [`chan-quectel` SMS 与 UAC 能力示例](https://github.com/damiendaldin/asterisk-chan-quectel)
- [Quectel LTE Standard UAC 应用说明](https://www.quectel.com/content/uploads/2021/03/Quectel_LTE_Standard_UAC_Application_Note_V1.0.pdf)
