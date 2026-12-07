# RustDesk Server OSS

菜单 6 → 14 → 1 一键部署。采用官方 rustdesk/rustdesk-server Docker 镜像；使用本地 Docker socket，不连接远程 Docker daemon。Ubuntu/Debian 在标准系统模式、Docker 尚未安装时可以明确确认后通过现有 APT 安装 docker.io。其他系统须预先准备可用 Docker。无需 GNOME、Xvfb 或 RustDesk 客户端。

输入客户端可访问的 IPv4 或域名（无协议/端口）及 ID 端口，默认 21116。服务监听 IPv4，域名须能通过 IPv4 访问。ID 端口为 P 时映射 TCP P-1、P、P+1 及 UDP P；默认 TCP 21115/21116/21117 和 UDP 21116。采用 Docker bridge 映射，默认不开放 WebSocket 21118/21119 或 Pro API。网络隔离和 NAT 行为与 host 模式可能不同。HDM 不改防火墙、安全组或现有 Docker 服务配置。Docker 发布端口可能绕过某些 UFW 规则，应通过云安全组或 Docker 感知的防火墙策略限制来源。

菜单 6 → 14 → 7 显示 ID 服务器、中继地址及公钥；API 留空。客户端需手动设置并从外部验证设备注册、直连和中继。公钥不是访问控制密码，仍需客户端认证。OSS 不含 Pro 控制台。

数据保存在 /var/lib/hdm/rustdesk-server/data，备份位于同目录 backups。私钥不输出，目录 root 700，私钥 600。两个容器共享持久化目录。仅对带 HDM 归属标签且数据挂载符合预期的指定容器操作；更新前离线备份，失败尝试恢复旧镜像及数据，备份不会自动删除。卸载只移除容器，不删除密钥、数据库、配置或 Docker；之后选启动可按保存配置恢复。备份及更新会暂时中断连接；不要同时手动修改 Docker 容器或数据。镜像本地 ID 固定，两容器使用同一镜像，不自动更新。

官方文档：https://rustdesk.com/docs/en/self-host/rustdesk-server-oss/docker/
