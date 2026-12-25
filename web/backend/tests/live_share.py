"""Under xvfb-run, check two RFB viewers see and control one preexisting X display."""
import os
from pathlib import Path
import socket
import struct
import subprocess
import sys
import tempfile
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"privileged"))
from hdm_system_session import export_command


def read(client, size):
    buf = bytearray()
    while len(buf) < size:
        data = client.recv(size - len(buf))
        if not data:
            raise RuntimeError("VNC disconnected")
        buf.extend(data)
    return bytes(buf)


def connect(path):
    client=socket.socket(socket.AF_UNIX)
    client.settimeout(4)
    client.connect(str(path))
    assert read(client,12)==b"RFB 003.008\n"
    client.sendall(b"RFB 003.008\n")
    assert 1 in read(client,read(client,1)[0])
    client.sendall(b"\1")
    assert read(client,4)==bytes(4)
    client.sendall(b"\1")
    info=read(client,24)
    assert struct.unpack(">HH", info[:4])==(640,480)
    read(client,int.from_bytes(info[20:24],"big"))
    client.sendall(struct.pack(">BBHi",2,0,1,0))
    return client


def pixel(client):
    client.sendall(struct.pack(">BBHHHH",3,0,2,2,1,1))
    assert read(client,4)==b"\0\0\0\1"
    assert struct.unpack(">HHHHi",read(client,12))==(2,2,1,1,0)
    return read(client,4)


def main():
    # Require a disposable, isolated test display. Never use a logged-in seat.
    assert os.getenv("HDM_ISOLATED_X_TEST")=="1" and "xvfb-run" in os.environ["XAUTHORITY"]
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/"rfb.sock"
        command=export_command(os.environ["DISPLAY"],path,"0")
        command[0]=os.getenv("HDM_TEST_X0",command[0])
        server=subprocess.Popen(command,stderr=subprocess.DEVNULL)
        try:
            for _ in range(70):
                if path.is_socket():
                    break
                time.sleep(.05)
            assert path.stat().st_mode & 0o777 == 0o660
            with connect(path) as one, connect(path) as two:
                colors=[]
                for color in ["red","green"]:
                    subprocess.run(["xsetroot","-solid",color],check=True)
                    time.sleep(.3)
                    a,b=pixel(one),pixel(two)
                    assert a==b
                    colors.append(a)
                assert colors[0]!=colors[1]
                with tempfile.TemporaryFile() as out:
                    listener=subprocess.Popen(["stdbuf","-oL","xev","-root","-event","keyboard"],
                                              stdout=out,stderr=subprocess.DEVNULL)
                    try:
                        time.sleep(.3)
                        for client,x,key in [(one,127,97),(two,237,98)]:
                            client.sendall(struct.pack(">BBHH",5,0,x,89))
                            for down in (1,0):
                                client.sendall(struct.pack(">BBHI",4,down,0,key))
                            time.sleep(.3)
                            coords=subprocess.check_output(["xdotool","getmouselocation","--shell"],text=True)
                            assert f"X={x}\n" in coords and "Y=89\n" in coords
                    finally:
                        listener.terminate()
                        listener.wait(timeout=4)
                    out.seek(0)
                    keys=out.read()
                    assert b"0x61, a" in keys and b"0x62, b" in keys
                print("PASS two live RFB clients share one X11 display, pixel changes, key and pointer input")
        finally:
            server.terminate()
            server.wait(timeout=4)


if __name__=="__main__":
    main()
