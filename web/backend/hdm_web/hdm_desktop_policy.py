"""Single compatibility policy shared by the HTTP API and the installed root helper."""
KEYS = ("mode", "desktop", "protocol", "manager", "output", "access")
VALUES = {
    "mode": ("virtual","system"),
    "desktop": ("xfce","gnome","mate","kde","external"),
    "protocol": ("xorg","wayland","vnc"),
    "manager": ("none","keep","gdm3","lightdm","lightdm-auto","gdm3-auto","sddm-auto","sddm"),
    "output": ("tigervnc","xvfb","keep","physical","dummy","vkms"),
    "access": ("web","web-rustdesk","rustdesk","vnc","rdp"),
}


def upgrade(profile):
    if not profile or "mode" in profile:
        return profile
    # Preserve only the two concrete operations previously saved by 5.6.9.
    external = profile.get("desktop")=="external"
    return {**profile, "mode":"virtual", "manager":"none", "output":"keep" if external else "tigervnc",
            "access":"vnc" if external else "web"}


def issues(p):
    if any(p.get(k) not in VALUES[k] for k in KEYS):
        return ["请填写运行模式和全部五项配置。"]
    mode, desktop, protocol, manager, output, access = (p[k] for k in KEYS)
    errors=[]
    if mode=="system":
        if access in ("vnc","rdp"):
            if (desktop,manager,output,protocol)!=("external","keep","keep","vnc" if access=="vnc" else "xorg"):
                errors.append("外部服务需要外部桌面、保留登录管理器和输出，VNC 沿用原协议，RDP 使用 X11。")
            return errors
        if protocol!="xorg":
            errors.append("系统共享需要 X11，不能用 Xwayland 代替完整桌面。")
        if desktop=="external" or output not in ("keep","physical","dummy","vkms"):
            errors.append("系统桌面需要具体桌面和系统显示输出。")
    else:
        if manager!="none":
            errors.append("独立桌面不通过主机登录管理器启动，请选择不启用。")
        if access=="vnc":
            if (desktop,protocol,output)!=("external","vnc","keep"):
                errors.append("已有 VNC 需选择外部会话、已有 VNC 协议和保持现有输出。")
        elif access=="rdp":
            if protocol!="xorg" or output!="keep" or desktop!="external":
                errors.append("RDP 使用已配置的 xrdp Xorg 会话，请选择 X11、保持现有输出及外部会话。")
        elif access=="web":
            if output not in ("tigervnc","xvfb") or desktop=="external" or protocol=="vnc":
                errors.append("独立网页桌面需要具体桌面、X11 或 Wayland，以及 TigerVNC 或 Xvfb 输出。")
            if desktop in ("mate","kde") and protocol=="wayland":
                errors.append("当前 MATE 与 Plasma 的独立虚拟会话仅支持 X11。")
        else:
            errors.append("同屏访问请使用系统桌面模式。")
    return errors
