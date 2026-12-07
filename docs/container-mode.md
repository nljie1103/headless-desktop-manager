# 无 systemd 实验模式

HDM 检测实际 systemd 运行能力。原有服务器服务路径保持不变；没有 systemd 时，不启动 GDM3/LightDM，不配置平台自带 Supervisor。

1. 菜单 4 安装需要的桌面（GNOME X11、XFCE 或 MATE）。GNOME Wayland-only 版本不可使用此实验 X11 路径。
2. 菜单 1 → 3 → 2 安装 Xvfb、X11 授权、D-Bus 与 Mesa。
3. 菜单 5 → 2 选择桌面，明确确认创建独立非 root 账户 hdm-desktop。Xvfb 不监听 TCP、使用 Xauth；不覆盖已有 DISPLAY。
4. 菜单 5 → 1 查看状态；5 → 4 停止 HDM 管理的会话。日志位于 /run/hdm-container/control/，仅 root 可读。
5. 菜单 6 → 1 在线安装，或 6 → 12 从本地安装经独立核实的 .deb；6 → 2 启动用户客户端，6 → 13 查询 ID。6 → 9 尝试客户端密码命令，需从外部验证。
6. 容器用户客户端的权限、服务器配置暂需从其 GUI 验证；不使用传统 root/systemd 权限事务写入不同账户配置。实例停止后需重新启动会话，暂不承诺自动恢复。

本地进程存在、X11 窗口管理器响应、设备 ID 和外部远程控制是四个独立检查。GNOME 42 + Xvfb、RustDesk 用户模式是否能完成远程控制，须在目标实例实测。不使用容器模式的标准系统功能不受影响。
