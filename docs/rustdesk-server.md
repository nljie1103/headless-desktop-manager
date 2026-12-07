# RustDesk Server OSS

菜单 7 → 1 一键部署。采用官方 rustdesk/rustdesk-server Docker 镜像；使用本地 Docker socket，不连接远程 Docker daemon。Ubuntu/Debian 标准系统缺少 Docker 时自动通过现有 APT 安装 docker.io，必要时启动 docker.service，验证本地服务，并尝试启用新安装 Docker 的自启；现有 Docker 自启设置不修改。其他系统须预先准备 Docker，无法在无 systemd 容器内自动安装或启动 Docker。无需 GNOME、Xvfb 或 RustDesk 客户端。

选择一键部署后，输入客户端可访问的 IPv4 或域名（无协议/端口）及 ID 端口（默认 21116）、独立中继端口（默认 21117），直接执行，不再额外确认。优先检查本机默认路由源地址；若不是公网 IPv4，则向 api.ipify.org 发出限时 HTTPS 请求（仅查询请求源 IP，不发送配置或密钥）。回车采用检测结果，检测失败必须手动填写。出口 IP 不证明公网入站可达。端口冲突时重新输入，输入 q 取消。服务监听 IPv4，域名须能通过 IPv4 访问。ID 端口为 P、中继端口为 R 时仅映射 TCP P-1、P、R 及 UDP P；默认 TCP 21115/21116/21117 和 UDP 21116。P 范围为 1025–65532，R 范围为 1025–65533，不得与 P 或 P-1 重复。采用 Docker bridge 映射，不发布额外 WebSocket 或 Pro API 端口，不提供相关部署选项。三项全部回车可采用检测到的地址与默认端口；输入 q 可取消。网络隔离和 NAT 行为与 host 模式可能不同。HDM 不改防火墙、安全组或现有 Docker 服务配置。Docker 发布端口可能绕过某些 UFW 规则，应通过云安全组或 Docker 感知的防火墙策略限制来源。

部署成功后立即显示（也可在菜单 7 → 7 随时查看） ID 服务器、中继地址及公钥；API 留空。客户端需手动设置并从外部验证设备注册、直连和中继。公钥不是访问控制密码，仍需客户端认证。OSS 不含 Pro 控制台。

数据保存在 /var/lib/hdm/rustdesk-server/data，备份位于同目录 backups。私钥不输出，目录 root 700，私钥 600。两个容器共享持久化目录。仅对带 HDM 归属标签且数据挂载符合预期的指定容器操作；更新前离线备份，失败尝试恢复旧镜像及数据，备份不会自动删除。卸载只移除容器，不删除密钥、数据库、配置或 Docker；之后选启动可按保存配置恢复。备份及更新会暂时中断连接；不要同时手动修改 Docker 容器或数据。新配置独立保存中继端口；旧版缺少 relay_port 字段时继续按原 ID+1 读取，不自动重建或迁移已有容器。镜像本地 ID 固定，两容器使用同一镜像，不自动更新。

官方文档：https://rustdesk.com/docs/en/self-host/rustdesk-server-oss/docker/
