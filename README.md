<div align="center">

# 🖥️ Headless Desktop Manager

**HDM · Linux 无显示器远程桌面及 RustDesk 管理工具**

安装、维护 XFCE / GNOME / MATE，管理登录界面、图形协议、显示输出与远程控制。

[![Version](https://img.shields.io/badge/Version-v5.6.14-2473d1?style=for-the-badge)](https://github.com/nljie1103/headless-desktop-manager/releases)
[![Platform](https://img.shields.io/badge/Platform-Linux-454c55?style=for-the-badge&logo=linux)](docs/installation.md)
[![License](https://img.shields.io/badge/License-MIT-378a64?style=for-the-badge)](LICENSE)

**简体中文** · [English](README.en.md) · [版本记录](CHANGELOG.md) · [Releases](https://github.com/nljie1103/headless-desktop-manager/releases)

</div>

---

## 🚀 快速开始

在 Ubuntu 终端中执行：

```bash
curl -fsSLo hdm-install.sh https://raw.githubusercontent.com/nljie1103/headless-desktop-manager/main/install.sh && sudo bash hdm-install.sh
```

安装器会显示精简管理菜单。安装完成后，运行：

```bash
sudo hdm
```

终端默认只提供安装 HDM、更新 HDM、控制台配置和卸载 HDM 四项基础操作；复杂桌面及系统管理功能以 Web 控制台为主要入口。 卸载时可选择仅删除 HDM、同时删除 /etc/hdm 配置，或额外卸载 GNOME/XFCE/MATE、GDM3/LightDM、Xvfb 与 Xorg Dummy；桌面清理经过 APT 安全预检查，不会自动删除 Xorg、RustDesk 或用户文件。**安装命令部署的是 HDM 管理器**，不会自动替你卸载桌面或更改 RustDesk。`main` 是持续更新分支，执行前可以先检查安装脚本；需要固定版本请使用 [GitHub Releases](https://github.com/nljie1103/headless-desktop-manager/releases)。远程服务器请始终保留 SSH 或云控制台。

## ✨ 核心功能

| 模块 | 能做什么 |
|---|---|
| **桌面环境** | 检测 GNOME、KDE Plasma、XFCE、MATE，以及 Xorg / Wayland 会话入口 |
| **显示与会话** | 识别显示输出、登录管理器、活动图形会话和显示协议 |
| **远程桌面** | 浏览器远程桌面、分辨率、缩放、全屏和码率控制 |
| **RustDesk** | 客户端与服务端管理、连接配置、权限诊断 |
| **系统维护** | 软件清单、资源监控、诊断、日志和安全在线更新 |

底层保留**七节点依赖线轴**，依次为：显示输出 → 登录管理器 → 图形协议 → 桌面环境 → 图形会话 → RustDesk → 设备 ID。节点绿色表示对应的**本地条件**已满足，并不等于远程锁屏、重启后的控制已经验证。

## 网页桌面

首次进入「远程桌面」会跳转到「桌面环境」。分别选择桌面和协议，保存后点「一键开启网页桌面」。仅在确认后安装缺少的组件。托管会话通过 TigerVNC 独立虚拟屏幕提供，不更改主机的登录管理器。请通过 HTTPS 访问控制台。

- GNOME、XFCE 可选 Xorg/X11 或嵌套 Wayland。GNOME 需支持对应模式的 Shell，XFCE Wayland 需 4.20+ 和 labwc。MATE 支持 X11。
- 断开连接不退出桌面。更换组合前请保存工作并停止托管桌面。主机重启后需再次开启。
- 已有 VNC 用户请选择「使用已有本机 VNC」。HDM 不会覆盖其配置或密码。

## 🔐 RustDesk 访问权限

在 `sudo hdm` 中选择 **`6 → 11 访问权限管理`**，可以设置完全访问、仅查看、自定义权限，并分别开关键盘鼠标、剪贴板、文件传输、音频、TCP 隧道、远程重启及会话录制。**`6 → 11 → 13`** 诊断客户端设置全灰、Polkit 授权及配置问题。

权限保存采用 root 和当前登录用户配置双端读回、备份与失败回滚。RustDesk 运行期间更改权限可能短暂中断当前远程连接，因此只在必要时确认一次。**GUI 全灰不一定是权限值问题**：管理员 Unlock、XFCE 的 Polkit 图形授权代理，以及服务端更高优先级的策略，都可能影响 GUI 能否编辑。[RustDesk 官方权限说明](https://rustdesk.com/docs/zh-cn/self-host/client-configuration/advanced-settings/)。

## 🧭 推荐部署和兼容性

| 场景 | 建议方案 | 说明 |
|---|---|---|
| **Ubuntu 26.04 · ARM64** | **XFCE + X11 + LightDM + RustDesk** | 已有实际远程登录界面与 XFCE 用户会话测试；冷启动与锁屏仍需分别验证 |
| Ubuntu 26.04 · x86_64 | XFCE / X11 或 GNOME / Wayland | 按实际桌面与云机图形支持选择 |
| Ubuntu 24.04 · x86_64 / ARM64 | XFCE、MATE 或 GNOME | 依赖兼容及 CI 测试不等于所有机器的实际远控验收 |

**DRM 不是 X11/Wayland 的替代协议。** DRM/KMS 提供内核显示输出；Xorg 通常提供 X11；LightDM/GDM3 负责登录界面；XFCE、MATE 和 GNOME 提供桌面。若云主机已经有 connected 的虚拟 DRM 输出，先测试它，**不需要同时安装 Dummy、Xvfb、VKMS**。

Ubuntu 26 GNOME 只提供 Wayland 会话，不要通过 `WaylandEnable=false` 强行恢复 GNOME Xorg。对 RustDesk 的登录前远控，优先尝试 XFCE + X11 / LightDM，并分别验证密码登录、键鼠、锁屏和重启。更多内容见 [Ubuntu 26 ARM64 指南](docs/ubuntu26-arm64.md) 与 [兼容矩阵](docs/testing-and-limitations.md)。

## 🌐 RustDesk Server OSS

在菜单 **7 → 1** 一键部署官方开源 ID / 中继服务器（Docker）。输入地址、ID 端口和独立中继端口即可部署，支持公网 IPv4 检测及默认端口 21116/21117，成功直接显示 ID、中继地址和公钥。无需桌面或客户端；支持启停、更新、备份、连接配置及保留数据卸载。详见 [服务端部署](docs/rustdesk-server.md)。

## 🧪 无 systemd 容器（实验）

使用现有菜单：4 安装桌面 → 1 → 3 → 2 安装 Xvfb 及依赖 → 5 → 2 启动独立 X11 会话 → 6 安装并启动 RustDesk（6 → 12 可选本地 deb）。不替换 PID 1、不修改平台 Supervisor；图形会话使用专用非 root 用户。仅确认本地进程与窗口管理器，不保证 RustDesk 外部连接、认证、重启恢复。详情见 [容器实验模式](docs/container-mode.md)。

## ⌨️ 常用命令

| 命令 | 用途 |
|---|---|
| `sudo hdm` | 打开交互菜单 |
| `hdm --chain` | 七节点线轴与完整判断依据 |
| `hdm --readiness` | 组件安装和服务就绪检查 |
| `hdm --doctor` | 诊断图形和远程控制问题 |
| `hdm --rustdesk-permissions` | RustDesk 权限/Polkit 只读诊断 |
| `sudo hdm --export-diagnostics` | 导出经过脱敏的诊断资料 |

## 🗂️ 项目结构与数据存储

```text
├── hdm.sh             # 主程序
├── install.sh         # 安装入口
├── ui/                # 菜单及动作路由
├── modules/           # 桌面、显示、RustDesk、会话、诊断
├── scripts/           # 状态检查、配置校验、菜单生成
├── config/            # 版本及兼容数据
├── tests/             # 自动化测试
└── docs/              # 安装、设计和故障排查说明
```

| 路径 | 内容 |
|---|---|
| `/opt/hdm/` | HDM 历史安装版本与当前版本链接 |
| `/etc/hdm/` | HDM 自有系统配置 |
| `/var/lib/hdm/` | 状态记录、备份快照和回滚信息 |
| `/var/log/hdm/` | 管理器操作日志 |

**安全原则**：软件包安装不等于服务运行；登录界面可显示不等于用户已登录；RustDesk 服务运行也不等于远端已验证。停止登录管理器、重启 RustDesk 或改动虚拟显示前，请保留独立 SSH / 云控制台及必要的快照。

[安装文档](docs/installation.md) · [七节点链路说明](docs/desktop-chain.md) · [菜单指南](docs/menu-guide.md) · [诊断与限制](docs/testing-and-limitations.md) · [Issues](https://github.com/nljie1103/headless-desktop-manager/issues) · [许可证](LICENSE)

## Web Console

在支持的 Debian/Ubuntu systemd 主机上，HDM 安装时会自动部署独立的 hdm-web 服务；非 systemd 容器继续使用 CLI/手动开发模式。
Web 控制台提供用户名/密码登录、系统状态、诊断、软件清单、实时资源监控、桌面环境检测和浏览器远程桌面。
首次安装在进度条结束后配置公网/内网访问、端口（默认 8765）、访问地址、随机访问路径、用户名和密码；终端第 3 项先展示地址、用户名和服务状态，可单独重置密码或修复目录权限并重启。root 交互终端直接显示密码。新设密码通过 systemd-creds 使用本机密钥加密保存副本，认证仍使用哈希。旧用户可选 4 验证现有密码或选 2 重置。避免共享终端或录屏。支持直接公网 HTTP 和 HTTPS 反向代理，公网 HTTP 不提供 TLS 加密。
一般桌面安装/切换/卸载和任意系统命令不会通过 Web 暴露。
架构和部署方式见
[Web Console 架构说明](docs/web-console-architecture.md)。

## 桌面与远程访问

选择运行模式、桌面环境、图形协议、登录管理器、显示输出和访问方式。冲突项会显示原因，可清空相关选择再更换组合。

- 系统桌面可选仅网页、仅 RustDesk 或网页与 RustDesk 同屏。仅网页模式不检查或安装 RustDesk。选择同屏时要求同一用户、同一显示编号、一个活动 X11 屏幕，并需在 RustDesk 中允许键鼠控制。锁屏或切换用户会结束共享。
- 例如选择 GNOME、Xorg、GDM3、Xorg Dummy、仅网页，保存后点击「一键安装并应用配置」。主机软件源需提供对应 X11 会话。软件包安装可能启动服务，启动设置需重启生效。备份用于恢复托管配置，不回退安装的软件包。
- 无人值守为可选开关，支持 GDM3、LightDM 和 SDDM。启用后重启自动登录无 sudo 权限的 hdm-seat，网页免原桌面确认。能访问物理或云控制台的人可操作桌面。未启用时需登录并确认共享。请保留 SSH 恢复通道。结束共享并恢复启动配置后重启，专用账户及文件保留。
- 独立网页桌面支持 TigerVNC 或 Xvfb，嵌套 Wayland 仅供 GNOME 和支持的 XFCE 版本。已有本机 VNC 需自行提供服务。原生 RDP 可按需安装 xrdp，可能创建独立会话。两种外部服务均不保证与系统桌面同屏。
