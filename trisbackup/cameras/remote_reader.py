# Isolate the optional CloudID reader from the desktop process.
from trisbackup.cameras import sdk_registration as sdk_registration_module
from trisbackup.messages import message_text

"""Cliente de solo lectura del SDK opcional. Carga nativa únicamente en proceso hijo."""
import contextlib
import ctypes as C
import hashlib
import multiprocessing as mp
import os
import shutil
import tempfile
import time
from pathlib import Path

from trisbackup.cameras.recordings import I, P, S, download, query

DIGEST = {
    "NetSdk.dll": "a8b62bd65ca9a0c590ad3791b8f2721423a99de1050cc4924dc6a1949a2e2376",
    "StreamReader.dll": "ad416fac2c5c630e626edd8b3eb917695aff87a3b3202ebf3d478efbbcff81ed",
}
PRO = {
    "NetSdk.dll": "8fb7ae90c6e38822e875c43924d86c537c1ffa1e90f8feaf5b503255e50afe1e",
    "StreamReader.dll": "fea0af578a0934fe4756a524674e51082a0db81f9ec2d3fac700c3f443514c9c",
    "XNetSDK.dll": "ef24a2e099c73ce8496465e44b94e6adfa3300e32aa7762dfe5b0e7f563a8bd4",
}


# Locates or valids the components of the device's SDK.
def libs(root):
    return PRO if (Path(root) / "XNetSDK.dll").exists() else DIGEST


# Prepare the label that identifies the selection.
def label(root):
    return "VMS Pro 2025" if libs(root) == PRO else "NetSDK 2018"


# Locates or valids the components of the device's SDK.
def check_sdk(root):
    p = Path(root)
    if not root or not p.is_absolute() or not p.is_dir():
        raise ValueError(message_text("remote_reader.select_the_cloudid_sdk_folder"))
    for file, d in libs(p).items():
        f = p / file
        if not f.is_file() or f.is_symlink() or hashlib.sha256(f.read_bytes()).hexdigest() != d:
            raise ValueError(
                message_text("remote_reader.missing_or_incompatible_cloudid_component", after=" ")
                + file
            )
    return p


# Locates or valids the components of the device's SDK.
def sdk(root):
    with os.add_dll_directory(str(root)):
        dll = C.WinDLL(str(root / "NetSdk.dll"), winmode=0x1100)

    # Sets up the function of the native library.
    def fn(name, *args):
        f = getattr(dll, "H264_DVR_" + name)
        f.argtypes = args
        f.restype = I
        return f

    return {
        k: fn(k, *a)
        for k, a in dict(
            Init=[P, I],
            SetDVRMessCallBack=[P, I],
            Login_Cloud=[S, C.c_ushort, S, S, P, P, S],
            SetConnectTime=[I, I],
            Cleanup=[],
            LoginEx_V2=[S, C.c_ushort, S, S, P, I, P, I],
            Logout=[I],
            GetLastError=[],
            FindFile=[I, P, P, I, P, I],
            GetFileByName=[I, P, S, P, I, P],
            StopGetFile=[I],
            GetDownloadPos=[I],
        ).items()
    }


# Run the chosen operation with your options.
def execute(pipe, temp, root, sn, user, pw, uid):
    if C.windll.shell32.IsUserAnAdmin():
        raise ValueError(
            message_text("remote_reader.run_tris_backup_without_administrator_privileges_to")
        )
    if temp:
        prev = os.getcwd()
        try:
            os.chdir(temp)
            source = check_sdk(root)
            chosen = libs(source)
            for name in chosen:
                shutil.copyfile(source / name, Path(temp) / name)
            if libs(temp) != chosen:
                raise ValueError(message_text("remote_reader.package_changed_during_verification"))
            api = sdk(check_sdk(temp))
            # Keep both references up to after Cleanup.
            disconnected = C.WINFUNCTYPE(None, I, P, I, I)(lambda *_: None)
            message = C.WINFUNCTYPE(C.c_bool, I, P, I, I, I)(lambda *_: True)
            if not api["Init"](disconnected, 0):
                raise ConnectionError(message_text("remote_reader.could_not_start_cloudid"))
            h = 0
            try:
                api["SetDVRMessCallBack"](message, 0)
                api["SetConnectTime"](30000, 1)
                time.sleep(4 if chosen == PRO else 2)
                info = C.create_string_buffer(16384)
                err = I()
                h = sdk_registration_module.login(api, sn, user, pw, info, C.byref(err), uid)
                if h <= 0:
                    code = err.value or api["GetLastError"]()
                    route = (
                        message_text("remote_reader.application")
                        if uid
                        else message_text("remote_reader.serial_number")
                    )
                    raise ConnectionError(
                        message_text("remote_reader.cloudid_session_failed", f"{route}", f"{code}")
                    )
                if info.raw[224:288].split(b"\0")[0].lower() != sn.encode():
                    raise ValueError(
                        message_text("remote_reader.remote_identity_mismatch_check_the_cloudid")
                    )
                pipe.send(("ok", True))
                cache = {}
                while True:
                    cmd, *args = pipe.recv()
                    if cmd == "end":
                        break
                    if cmd == "list":
                        rows = query(api, h, *args)
                        for meta, rec in rows:
                            cache[meta["FileName"]] = rec
                        pipe.send(("ok", [r[0] for r in rows]))
                    elif cmd == "get":
                        name, path = args
                        target = Path(temp) / "clip.h264"
                        try:
                            download(api, h, cache[name], target)
                            shutil.copyfile(target, path)
                            pipe.send(("ok", True))
                        finally:
                            target.unlink(missing_ok=True)
            finally:
                if h > 0:
                    api["Logout"](h)
                api["Cleanup"]()
        finally:
            os.chdir(prev)


# Second-best performing the remote card task.
def worker(pipe, *args):
    try:
        with open(os.devnull, "w") as sink:
            for fd in [1, 2]:
                with contextlib.suppress(OSError):
                    os.dup2(sink.fileno(), fd)
            execute(pipe, *args)
    except (ValueError, ConnectionError) as ex:
        pipe.send(("fail", str(ex)[:160]))
    except Exception as ex:
        pipe.send(
            ("fail", "CloudID · " + type(ex).__name__ + " · " + str(getattr(ex, "winerror", "")))
        )
    finally:
        pipe.close()


# Deletes a remote reading session with the SDK.
class Remote:
    # Initialize this object's state and dependencies.
    def __init__(self, root, sn, user, pw, check, uid=""):
        self.check = check
        self.args = (str(check_sdk(root)), sn, user, pw, uid)

    # Acquire resources for this context.
    def __enter__(self):
        self.check()
        ctx = mp.get_context("spawn")
        self.io, child = ctx.Pipe()
        self.tmp = tempfile.TemporaryDirectory(prefix="tb42-", ignore_cleanup_errors=True)
        self.proc = ctx.Process(target=worker, args=(child, self.tmp.name, *self.args), daemon=True)
        self.proc.start()
        child.close()
        try:
            self.wait(60)
        except BaseException:
            self.close()
            raise
        return self

    # Expects an answer while respecting the cancellation.
    def wait(self, seconds):
        until = time.monotonic() + seconds
        while not self.io.poll(0.15):
            self.check()
            if not self.proc.is_alive() or time.monotonic() > until:
                raise ConnectionError(message_text("remote_reader.no_response_from_cloudid"))
        try:
            status, data = self.io.recv()
        except EOFError:
            raise ConnectionError(message_text("remote_reader.cloudid_component_closed"))
        if status != "ok":
            raise ConnectionError(data)
        return data

    # Gets the requested information from the remote card.
    def fetch(self, b, e):
        self.check()
        self.io.send(("list", b, e))
        return {"Ret": 100, "OPFileQuery": self.wait(40)}

    # Gets the requested information from the remote card.
    def get(self, f, path):
        self.check()
        self.io.send(("get", f["FileName"], str(path.resolve())))
        self.wait(900)

    # Unleash the active resources from the remote card.
    def close(self):
        with contextlib.suppress(OSError):
            self.io.send(("end",))
        self.proc.join(3)
        if self.proc.is_alive():
            self.proc.terminate()
            self.proc.join(2)
        self.io.close()
        self.tmp.cleanup()

    # Release resources when leaving this context.
    def __exit__(self, *_):
        self.close()
