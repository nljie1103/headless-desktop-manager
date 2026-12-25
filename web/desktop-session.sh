#!/usr/bin/env bash
# HDM private desktop session
set -euo pipefail
umask 077
: "${RUNTIME_DIRECTORY:?}" "${DISPLAY:?}" "${HOME:?}"
export XDG_CONFIG_HOME="$HOME/.config" XDG_CACHE_HOME="$HOME/.cache" XDG_DATA_HOME="$HOME/.local/share"
unset DBUS_SESSION_BUS_ADDRESS WAYLAND_DISPLAY SESSION_MANAGER
export XDG_RUNTIME_DIR="$RUNTIME_DIRECTORY/user"
export XAUTHORITY="$RUNTIME_DIRECTORY/Xauthority"
export XDG_SESSION_TYPE=x11
mkdir -p "$XDG_RUNTIME_DIR"
case "$HDM_SESSION" in
  xfce)
    export XDG_CURRENT_DESKTOP=XFCE
    session_cmd=(xfce4-session)
    panel="$HOME/.config/xfce4/xfconf/xfce-perchannel-xml/xfce4-panel.xml"
    mkdir -p "$(dirname "$panel")"
    if [[ ! -e $panel && -f /etc/xdg/xfce4/panel/default.xml ]]; then
      cp /etc/xdg/xfce4/panel/default.xml "$panel"
    fi ;;
  kde) export XDG_CURRENT_DESKTOP=KDE KDE_FULL_SESSION=true; session_cmd=(startplasma-x11) ;;
  mate) export XDG_CURRENT_DESKTOP=MATE; session_cmd=(mate-session) ;;
  gnome) export XDG_CURRENT_DESKTOP=GNOME LIBGL_ALWAYS_SOFTWARE=1; session_cmd=(gnome-shell --x11) ;;
  *) exit 2 ;;
esac
: > "$XAUTHORITY"
printf 'add %s . %s\n' "$DISPLAY" "$(mcookie)" | xauth -q -f "$XAUTHORITY"
chmod 0640 "$XAUTHORITY"
socket="$RUNTIME_DIRECTORY/rfb.sock"
rm -f -- "$socket" "$RUNTIME_DIRECTORY/ready"
rfb=(-localhost -rfbport -1 -rfbunixpath "$socket" -rfbunixmode 0660 -SecurityTypes None)
case "$HDM_SCREEN" in
  xorg) ;;
  wayland)
    export XDG_SESSION_TYPE=wayland
    case "$HDM_SESSION" in
      xfce)
        export WLR_BACKENDS=x11 WLR_RENDERER=pixman
        session_cmd=(startxfce4 --wayland) ;;
      gnome)
        flags=$(LC_ALL=C gnome-shell --help-all 2>&1 || true)
        if [[ $flags == *--nested* ]]; then session_cmd=(gnome-shell --wayland --nested)
        elif [[ $flags == *--devkit* ]]; then session_cmd=(gnome-shell --wayland --devkit)
        else exit 2; fi ;;
      *) exit 2 ;;
    esac ;;
  *) exit 2 ;;
esac
case "${HDM_OUTPUT:-tigervnc}" in
  tigervnc) Xtigervnc "$DISPLAY" -geometry 1600x900 -depth 24 -auth "$XAUTHORITY" -nolisten tcp "${rfb[@]}" & ;;
  xvfb) Xvfb "$DISPLAY" -screen 0 1600x900x24 -auth "$XAUTHORITY" -nolisten tcp -noreset & ;;
  *) exit 2 ;;
esac
xpid=$!
trap 'rm -f -- "$RUNTIME_DIRECTORY/ready"; kill "$xpid" 2>/dev/null || true' EXIT
for _ in {1..100}; do
  kill -0 "$xpid" || exit 1
  if timeout 2 xrandr --query >/dev/null 2>&1; then break; fi
  sleep 0.1
done
timeout 4 xrandr --query >/dev/null
if [[ ${HDM_OUTPUT:-tigervnc} == xvfb ]]; then
  X0tigervnc -display "$DISPLAY" "${rfb[@]}" &
  for _ in {1..50}; do [[ -S $socket ]] && break; sleep .1; done
fi
[[ -S $socket ]] || exit 1
chmod 0660 "$socket"
dbus-run-session -- "${session_cmd[@]}" &
session=$!
for _ in {1..150}; do
  kill -0 "$session" || exit 1
  if { [[ $HDM_SCREEN == xorg ]] && xprop -root _NET_SUPPORTING_WM_CHECK | grep -q 'window id # 0x'; } ||
     { [[ $HDM_SCREEN == wayland ]] && find "$XDG_RUNTIME_DIR" -maxdepth 1 -type s -name 'wayland-*' | grep -q .; }; then
    touch "$RUNTIME_DIRECTORY/ready"
    wait -n
    exit 0
  fi
  sleep 0.2
done
echo "Window manager did not become ready" >&2
exit 1
