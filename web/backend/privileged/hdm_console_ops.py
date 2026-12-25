#!/usr/bin/python3 -I
"""HDM console operations. Fixed source hosts and RustDesk actions only."""
import fcntl
import json
import os
from pathlib import Path
import re
import pwd
import stat
import subprocess
import sys
import tempfile

STATE=Path("/var/lib/hdm-desktop-control")
BACKUP=STATE/"sources-backup.json"
APT=Path("/etc/apt")
FLAGS=("enable-keyboard","enable-clipboard","enable-file-transfer","enable-audio",
       "enable-tunnel","enable-remote-restart","enable-record-session","allow-remote-config-modification")
MIRRORS={"official":"","tuna":"mirrors.tuna.tsinghua.edu.cn","aliyun":"mirrors.aliyun.com","ustc":"mirrors.ustc.edu.cn"}
URL=re.compile(r"https?://([a-zA-Z0-9.-]+)/(ubuntu-ports|ubuntu|debian-security|debian)/?(?=\s|$)")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def rewrite(text, mirror, deb822):
    def change(m):
        host,repo=m.groups()
        if host not in MIRRORS.values() and host not in {
                "mirrors.cloud.aliyuncs.com", "mirrors.aliyuncs.com", "mirrors.tencentyun.com",
                "mirrors.cloud.tencent.com", "mirrors.huaweicloud.com", "repo.huaweicloud.com"
        } and not (host in ("deb.debian.org","security.debian.org") and repo.startswith("debian") or
                re.fullmatch(r"(?:[a-z]{2}\.)?archive\.ubuntu\.com|ports\.ubuntu\.com|security\.ubuntu\.com",host) and repo.startswith("ubuntu")):
            return m.group()
        if host in ("security.ubuntu.com","security.debian.org") or repo=="debian-security":
            return m.group()
        official={"ubuntu":"archive.ubuntu.com","ubuntu-ports":"ports.ubuntu.com","debian":"deb.debian.org"}
        return "https://"+(MIRRORS[mirror] or official[repo])+"/"+repo+"/"
    result=[]
    for line in text.splitlines(keepends=True):
        if re.match(r"^\s*URIs\s*:" if deb822 else r"^\s*deb(?:-src)?\s",line,re.I):
            prefix,mark,comment=line.partition("#")
            line=URL.sub(change,prefix)+mark+comment
        result.append(line)
    return "".join(result)


def write(path,data,mode=0o600):
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        f=Path(tmp)/"file"
        f.write_text(data)
        f.chmod(mode)
        f.replace(path)


def sources():
    folder=APT/"sources.list.d"
    require(not folder.is_symlink(),"拒绝链接目录")
    result={}
    for path in [APT/"sources.list",*folder.glob("*.list"),*folder.glob("*.sources")]:
        if not path.exists():
            continue
        st=path.lstat()
        require(stat.S_ISREG(st.st_mode) and not st.st_uid and not st.st_mode & 0o022 and st.st_size<1048576,"源文件权限或类型异常")
        result[path.name if path.parent==folder else "../sources.list"]=(path,path.read_text(),stat.S_IMODE(st.st_mode))
    return result


def mirror_job(mirror):
    files=sources()
    if mirror=="status":
        hosts=set()
        for path,text,_ in files.values():
            for line in text.splitlines():
                if re.match(r"^\s*(?:URIs\s*:|deb(?:-src)?\s)",line,re.I):
                    hosts.update(m.group(1) for m in URL.finditer(line.partition("#")[0]))
        return {"hosts":sorted(hosts),"backup":BACKUP.exists()}
    restoring=mirror=="restore"
    backup=json.loads(BACKUP.read_text()) if BACKUP.is_file() else {}
    if backup:
        require(all(k in files and files[k][1]==v["after"] for k,v in backup.items()),"源文件已被外部修改，拒绝覆盖")
    if restoring:
        require(backup,"没有可恢复的备份")
        changes={k:v["before"] for k,v in backup.items()}
    else:
        require(mirror in MIRRORS,"不支持的镜像")
        changes={k:rewrite(text,mirror,path.suffix==".sources") for k,(path,text,_) in files.items()}
        changes={k:v for k,v in changes.items() if v!=files[k][1]}
        require(changes,"没有匹配的源或当前已使用该镜像")
        updated=dict(backup)
        for k,value in changes.items():
            updated[k]={"before":backup[k]["before"] if k in backup else files[k][1],"after":value}
        write(BACKUP,json.dumps(updated))
    try:
        for k,value in changes.items():
            path,_,mode=files[k]
            write(path,value,mode)
        subprocess.run(["/usr/bin/apt-get","-o","APT::Update::Error-Mode=any","update"],capture_output=True,check=True,timeout=180)
    except Exception:
        for k in changes:
            write(*files[k])
        if not restoring:
            if backup:
                write(BACKUP,json.dumps(backup))
            else:
                BACKUP.unlink()
        raise ValueError("APT 索引刷新失败，已恢复此次变更前的源文件")
    if restoring:
        BACKUP.unlink()
    return mirror_job("status")


def local_options(home):
    try:
        import tomllib
    except ImportError:
        import tomli as tomllib
    path=home/".config/rustdesk/RustDesk2.toml"
    if path.is_symlink() or not path.is_file() or path.stat().st_size>1048576:
        raise ValueError("配置不可用")
    options=tomllib.loads(path.read_text()).get("options",{})
    require(isinstance(options,dict),"权限配置无效")
    mode=options.get("access-mode") or "custom"
    require(mode in ("view","full","custom"),"未知权限模式")
    # RustDesk 1.5.5 flutter/lib/common.dart: access mode precedes individual
    # settings. Server-side connection policies can override this local result.
    permissions={}
    for key in FLAGS:
        allowed=options.get(key)=="Y" if key.startswith("allow-") else options.get(key)!="N"
        permissions[key]="Y" if mode=="full" or (mode=="custom" and allowed) else "N"
    return {"permissions":permissions,"mode":mode,"server":options.get("custom-rendezvous-server",""),
            "relay":options.get("relay-server",""),"has_key":bool(options.get("key"))}


def seat_permissions():
    listing=subprocess.run(["/usr/bin/loginctl","list-sessions","--no-legend","--no-pager"],
                           capture_output=True,text=True,check=True,timeout=4)
    names=[]
    for row in listing.stdout.splitlines()[:32]:
        if not row.strip() or not re.fullmatch(r"[A-Za-z0-9]+",row.split()[0]):
            continue
        session=subprocess.run(["/usr/bin/loginctl","show-session",row.split()[0],
              "-p","Active","-p","Class","-p","Name","-p","Remote","-p","Type"],
              capture_output=True,text=True,check=True,timeout=3)
        info=dict(line.split("=",1) for line in session.stdout.splitlines() if "=" in line)
        if (info.get("Class") in ("user","user-early") and info.get("Active")=="yes"
                and info.get("Remote")=="no" and info.get("Type") in ("x11","wayland")):
            names.append(info["Name"])
    if len(names)!=1:
        return {"status":"ambiguous" if names else "absent"}
    account=pwd.getpwnam(names[0])
    require(1000<=account.pw_uid<65534 and account.pw_dir=="/home/"+names[0],"无法核对会话")
    # Never read files inside a user-controlled home as root.
    result=subprocess.run(["/usr/bin/python3","-I",str(Path(__file__).resolve()),"--read-seat"],
            user=account.pw_uid, group=account.pw_gid, extra_groups=[], cwd="/",
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=4)
    if result.returncode:
        return {"status":"unreadable","name":names[0]}
    return {"status":"ok","name":names[0],**json.loads(result.stdout)}


def rust_status():
    result={"permissions":{},"id":"","version":"","seat":{"status":"unavailable"}}
    for key,args in [("version",["/usr/bin/dpkg-query","-W","-f=${Version}","rustdesk"]),
                     ("id",["/usr/bin/rustdesk","--get-id"]),
                     ("service",["/usr/bin/systemctl","show","rustdesk.service","-p","ActiveState","--value"])]:
        try:
            r=subprocess.run(args,capture_output=True,text=True,timeout=7)
            if not r.returncode and re.fullmatch(r"[a-zA-Z0-9_.:+~ -]{1,64}",r.stdout.strip()):
                result[key]=r.stdout.strip()
        except (OSError,subprocess.TimeoutExpired):
            pass
    try:
        result.update(local_options(Path("/root")))
    except (ImportError,OSError,ValueError,AttributeError):
        result["config_error"]="无法读取系统服务配置。请先安装并启动 RustDesk，再重新读取。"
    try:
        result["seat"]=seat_permissions()
    except (OSError,ValueError,KeyError,subprocess.SubprocessError):
        pass
    return result


def execute(data):
    action=data["action"]
    if action=="mirror":
        return mirror_job(data["mirror"])
    if action=="info":
        return rust_status()
    values=[]
    if action=="servers":
        values=[data[k] for k in ("server","relay","key")]
    elif action=="permission":
        require(data["flag"] in FLAGS and data["value"] in ("Y","N"),"无效的权限")
        values=[data["flag"],data["value"]]
    elif action=="password":
        values=[data["password"]]
    else:
        require(action=="install","无效操作")
    require(all(isinstance(x,str) and 0<len(x)<=512 and x.isprintable() for x in values),"输入为空、过长或含控制字符")
    result=subprocess.run(["/usr/bin/bash","/usr/local/lib/hdm-web/console-rustdesk.sh",action],
        input="\n".join(values)+"\n",text=True,capture_output=True,timeout=900)
    require(result.returncode==0,"RustDesk 操作失败，请检查软件源、配置格式、服务和权限，未确认生效")
    result=rust_status()
    if action=="permission":
        flag=data["flag"]
        require(result.get("permissions",{}).get(flag)==data["value"],"系统服务权限回读不一致，请重新读取。")
        seat=result.get("seat",{})
        if seat.get("status")=="ok":
            require(seat["permissions"].get(flag)==data["value"],"系统服务已写入，但活动桌面权限不一致。请重新读取。")
    return result


if __name__=="__main__":
    if sys.argv[1:]==["--read-seat"] and os.geteuid()!=0:
        options=local_options(Path(pwd.getpwuid(os.getuid()).pw_dir))
        print(json.dumps({k:options[k] for k in ("mode","permissions")}))
        raise SystemExit(0)
    try:
        require(os.geteuid()==0,"需要系统代理")
        data=json.loads(sys.stdin.buffer.read(8192))
        with open("/run/lock/hdm-web-system-actions.lock","a") as lock:
            if data["action"]!="info" and not (data["action"]=="mirror" and data.get("mirror")=="status"):
                fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            result=execute(data)
        print(json.dumps(result))
    except BlockingIOError:
        print(json.dumps({"error":"其他系统任务正在执行"}))
    except ValueError as exc:
        print(json.dumps({"error":str(exc)[:180]}))
    except Exception:
        print(json.dumps({"error":"系统任务执行失败，请检查服务状态"}))
