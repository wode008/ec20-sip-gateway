# 2026-11-19 离线交付验证记录

程序基线：`4df69f4660ec99b51d6863037ca5d5549769a091`，包含主叫取消时快速停止响铃的修复。
离线安装与验证工具提交：`7003691`、`f90df54`。
客户安装说明见 [OFFLINE_INSTALL.md](OFFLINE_INSTALL.md)。

## AMD64

- 文件：`cellar-single-4df69f4-linux-amd64.tar.gz`，187381827 字节。
- SHA-256：`697934b69184fab829e08ddb9c29c2570f177ee9e0d027d66c04537f3b7db3e5`。
- 镜像 ID：`sha256:b3a11b7dbcc58687f3c363992916bf66297b4a6e2ed5d331d6f0b15cef35c567`。
- 使用通用 CPU 编译选项，明确禁用 Asterisk `BUILD_NATIVE`；未改动程序基线的业务逻辑。
- C 驱动回归测试通过：CLCC 挂断恢复、NO CARRIER 快速取消和异常状态保护。
- 从最终交付包校验、导入镜像，使用包内 Compose 在无网络、无 USB 映射的独立环境启动。
  软件健康检查通过，首次配置为空，`chan_quectel.so` 为 Running。
- gateway、Asterisk、chan_quectel.so 三个 ELF 的机器类型均为 62（x86_64）。
- 下载后的安装包外部校验、全部内部校验和文档/安装器与源码一致性检查均通过。

## ARM64

- 文件：`cellar-single-4df69f4-linux-arm64.tar.gz`，128619962 字节。
- SHA-256：`60413b94088d6feedde9661142d462a24accd48e7bacb6e9da853b11c0b32969`。
- 镜像 ID：`sha256:14aa21517cd99a632437e0b59b3347f6704fd0c451a0c80909dc22f3815de621`。
- 使用原生交叉编译工具加速构建，ARM 程序、Go 测试和 C 驱动回归测试通过 QEMU 执行。
  Asterisk 明确禁用 `BUILD_NATIVE`；加速构建所用的主机工具不进入运行镜像。
- 最终包执行了校验、镜像导入和隔离 Compose 启动检查；软件健康、全新配置、驱动 Running 均通过。
- gateway、Asterisk、chan_quectel.so 三个 ELF 的机器类型均为 183（AArch64）。
- 下载后的安装包外部校验、全部内部校验和文档/安装器与源码一致性检查均通过。
- 验证状态为 `emulated-smoke`，未进行 ARM 真机 USB、音频或 NAS 驱动验收。

## 自动验证

本地与 Linux 构建机均通过全部 23 项 Python 单元测试。
新增打包测试验证私密配置及数据库不会被复制，并核对镜像配置摘要、架构、校验清单及不支持的平台拒绝逻辑。
`tests/offline_package_smoke.py` 分别验证了上述两份最终安装包，测试容器及临时卷已清理。
两套包均包含独立的 `VERSION.json`、内部 `SHA256SUMS` 和安装说明；外部校验文件随包交付。

## 交付约束

安装包按白名单生成，不含 `.env`、管理员、短信、通话或生产数据卷。
验证容器使用随机项目名及独立临时数据卷，验证结束后只删除自身资源。
构建和验证不重启现有生产容器，不连接真实串口，不拨打电话或发送短信。

客户需提前准备 Linux Docker Engine、支持等待健康检查的 Compose v2、Python 3.8+ 和宿主机 USB 驱动。
自动测试不代替客户硬件上的线路、USB、双向语音及手机注册验收。
