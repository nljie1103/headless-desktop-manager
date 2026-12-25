#!/usr/bin/python3 -I
"""HDM console operations. Fixed source hosts and RustDesk actions only."""
import fcntl
import json
import os
from pathlib import Path
import re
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
        if host not in MIRRORS.values() and not (host in ("deb.debian.org","security.debian.org") and repo.startswith("debian") or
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
    if restoring:
        require(BACKUP.is_file(),"没有可恢复的备份")
        backup=json.loads(BACKUP.read_text())
        require(all(k in files and files[k][1]==v["after"] for k,v in backup.items()),"源文件已被外部修改，拒绝覆盖")
        changes={k:v["before"] for k,v in backup.items()}
    else:
        require(mirror in MIRRORS,"不支持的镜像")
        changes={k:rewrite(text,mirror,path.suffix==".sources") for k,(path,text,_) in files.items()}
        changes={k:v for k,v in changes.items() if v!=files[k][1]}
        require(changes,"没有匹配的源或当前已使用该镜像")
        require(not BACKUP.exists(),"请先恢复原镜像，再切换到其他镜像")
        write(BACKUP,json.dumps({k:{"before":files[k][1],"after":v} for k,v in changes.items()}))
    try:
        for k,value in changes.items():
            path,_,mode=files[k]
            write(path,value,mode)
        subprocess.run(["/usr/bin/apt-get","-o","APT::Update::Error-Mode=any","update"],capture_output=True,check=True,timeout=180)
    except Exception:
        for k in changes:
            write(*files[k])
        if not restoring:
            BACKUP.unlink()
        raise ValueError("APT 索引刷新失败，已恢复此次变更前的源文件")
    if restoring:
        BACKUP.unlink()
    return mirror_job("status")


def rust_status():
    result={"permissions":{},"id":"","version":""}
    for key,args in [("version",["/usr/bin/dpkg-query","-W","-f=${Version}","rustdesk"]),("id",["/usr/bin/rustdesk","--get-id"])]:
        try:
            r=subprocess.run(args,capture_output=True,text=True,timeout=7)
            if not r.returncode and re.fullmatch(r"[a-zA-Z0-9_.:+~ -]{1,64}",r.stdout.strip()):
                result[key]=r.stdout.strip()
        except (OSError,subprocess.TimeoutExpired):
            pass
    try:
        import tomllib
        options=tomllib.loads(Path("/root/.config/rustdesk/RustDesk2.toml").read_text()).get("options",{})
        result["permissions"]={k:options.get(k) for k in FLAGS if options.get(k) in ("Y","N")}
        result["mode"]=options.get("access-mode","")
        result["server"]=options.get("custom-rendezvous-server","")
        result["relay"]=options.get("relay-server","")
    except (ImportError,OSError,ValueError,AttributeError):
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
    return rust_status()


if __name__=="__main__":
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
