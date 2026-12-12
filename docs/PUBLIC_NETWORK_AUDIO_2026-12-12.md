# 公网转发无声音检查（2026-12-12）

## 修复前检查结果

客户照片只提供了排查过程，未提供最终生效配置或抓包，不能据此断言客户的唯一故障原因。

修复前 `deploy/asterisk/start.sh` 每次启动生成 `[lan]` UDP transport，仅设置 `bind=${LAN_IP}:5060`，没有 `local_net`、`external_media_address`、`external_signaling_address`。因此在服务器位于 NAT 后、手机通过公网访问的部署中，可能在 SDP 公布内网媒体地址，出现已接通但无声音。

端点已有 `direct_media=no`、`rtp_symmetric=yes`、`force_rport=yes`、`rewrite_contact=yes`；这些设置不能替代服务器的公网媒体地址配置。ARM64 和 AMD64 使用相同启动脚本，修复前均存在这一部署能力缺口。

项目 transport 名为 `lan`，检查应使用 `pjsip show transport lan`，照片中的 `transport-udp` 不对应本项目默认名称。

## 端口与持久化

网页读取运行时 WEB_PORT（默认 TCP 8080）；SIP UDP 5060；RTP UDP 10000–10049（deploy/asterisk/rtp.conf）。离线 Compose 使用 host 网络。

直接修改容器 `/etc/asterisk/pjsip.conf` 会被启动脚本重写。本次已在配置生成过程中增加可选的公网信令地址、媒体地址、局域网网段；不同客户地址不同，不应预填固定公网地址。transport 变更通常需完整重启 Asterisk。

## 后续部署需确认

- 穿透工具是否同时支持 SIP UDP 与 RTP UDP 范围。
- 对外媒体地址是否为真正可达的映射服务器地址。
- RTP 范围是否完整转发并保持端口对应；若重映射端口，需要额外媒体代理或匹配的媒体配置。
- 代理到 Asterisk 的源地址是否改变：local_net 的分类需按实际链路验证，不能仅填内网段就宣称可用。
- 抓取实际 SIP/SDP 和 RTP 确认双向地址，不以注册成功推断音频正常。

## 已实现的持久化配置

系统设置 → 公网通话，支持独立公网 SIP 地址、SIP 公网端口、音频地址及多个 IPv4 CIDR 局域网网段。默认关闭；只在需要公网媒体地址改写的部署启用。

配置写入现有 sip-config 卷中的 `/config/network.json`，由启动脚本调用 `gateway --render-network` 校验并生成 `/etc/asterisk/network.conf`，作为 transport `lan` 的参数包含。ARM64 与 AMD64 复用相同代码和启动脚本。不再依赖直接修改会被重写的 pjsip.conf。

保存不会中断通话；页面提示运行配置是否不同。在没有通话时，使用实际 Compose 部署目录执行 `docker compose restart gateway`，或容器管理界面重启网关容器。仅 reload 不能代替 transport 的完整重启。重新打开设置页可确认待重启提示消失。

填写示例（请替换成客户实际值）：

- 公网 SIP 信令地址：`sip.example.com`
- 公网 SIP 端口：`15060`，需转发到网关 UDP 5060
- 公网音频地址：实际承载 RTP 的公网 IPv4 或域名，通常与 SIP 地址相同
- 局域网网段：如 `192.168.10.0/24`，必须包含本机 LAN_IP
- RTP：公网 UDP 10000–10049 按原端口转发到网关，当前不支持任意重映射 RTP 端口范围

客户端需手动使用公网 SIP 地址和端口。当前扫码配置仍提供局域网地址。公网域名解析变化后应重启网关以重新解析；保存地址不自动配置云服务器、穿透工具或防火墙。

切回局域网：关闭公网通话并保存，再重启容器。配置文件损坏时启动脚本拒绝启动 Asterisk，避免静默使用错误地址；保留备份后修正 `/config/network.json`，或移走该文件恢复默认局域网配置再重启。

验证：Go 测试覆盖登录保护、输入校验、原子保存失败保护、配置卷重读与待重启状态；`tests/network_startup.py` 使用实际编译程序及隔离后的真实启动脚本，检查局域网默认、两次启动持久化、关闭公网与损坏配置拒绝启动。尚未进行客户公网链路的实际音频验收，也未部署生产。

官方依据：https://docs.asterisk.org/Configuration/Channel-Drivers/SIP/Configuring-res_pjsip/Configuring-res_pjsip-to-work-through-NAT/
