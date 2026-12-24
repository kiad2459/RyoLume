"""An isolated, bounded stdio connection to the official Codex app-server.

No desktop auth files, inherited model keys, home directory, project config,
bridge-selected executables or persistent Codex thread state are used here.
"""
from __future__ import annotations

from collections import deque
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import queue
import shutil
import subprocess
import tempfile
import threading
import time

from rate_limit import AgentCancelled
from version_info import APP_VERSION

# Signature and byte-level RPC compatibility checked together. The executable is
# never redistributed. A different version requires a fresh capability check.
WINDOWS_RUNTIMES = {
    # OpenAI OpCo, LLC Authenticode valid. Both pins require real app-server
    # negotiation and the same isolated, non-subscription protocol contract.
    "354298e06c4272b6e5413bfd0554bc8f35e7862bc0dabe432909948964751beb": "0.180.0-alpha.5.1",
    "572ad2b9778a2ff7c793b82321290502dcc518dd933d9f24af27bf520535c024": "0.180.0-alpha.5",
}
PROVIDER = "openai_chatgpt_plan"
MAX_FRAME = 8 * 1024 * 1024


class RuntimeUnavailable(RuntimeError):
    pass


def locate():
    if os.name != "nt":
        raise RuntimeUnavailable("此平台尚未验证 Codex 运行时 / Runtime not verified on this platform.")
    local = Path(os.environ.get("LOCALAPPDATA", "")) / "OpenAI" / "Codex" / "bin"
    found = shutil.which("codex.exe")
    candidates = ([Path(found)] if found else []) + (sorted(local.glob("*/codex.exe")) if local.is_absolute() else [])
    seen = set()
    for path in candidates:
        try:
            path = path.resolve(strict=True)
            if path in seen or path.name.lower() != "codex.exe" or not path.is_file():
                continue
            seen.add(path)
            if not 0 < path.stat().st_size <= 600 * 1024 * 1024:
                continue
            with path.open("rb") as src:
                digest = hashlib.file_digest(src, "sha256").hexdigest()
            if digest in WINDOWS_RUNTIMES:
                return path, WINDOWS_RUNTIMES[digest], digest
        except (OSError, RuntimeError):
            continue
    raise RuntimeUnavailable("未找到已核验的官方 Codex 运行时。可继续使用文本预览。 / No verified Codex runtime. Text preview is available.")


def child_environment(home, access_token=None):
    """Allowlist machine essentials. Never start with os.environ.copy()."""
    env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR", "SystemDrive", "PROCESSOR_ARCHITECTURE",
           "COMSPEC", "PATHEXT") if k in os.environ}
    for sub in ("config", "roaming", "local", "tmp", "empty"):
        (home/sub).mkdir()
    root = Path(env.get("SystemRoot", r"C:\Windows"))
    env.update(USERPROFILE=str(home), HOME=str(home), CODEX_HOME=str(home/"config"),
               TEMP=str(home/"tmp"), TMP=str(home/"tmp"), APPDATA=str(home/"roaming"),
               LOCALAPPDATA=str(home/"local"), PATH=os.pathsep.join(map(str, (root/"System32", root))))
    if access_token is not None:
        env["ACCESS_TOKEN"] = access_token
    return env


def arguments(binary):
    from chatgpt_plan import RESOURCE
    args = [str(binary), "app-server", "--listen", "stdio://"]
    config = {
        "model_provider": PROVIDER, "web_search":"disabled", "sandbox_mode":"read-only",
        "approval_policy":"on-request", "check_for_update_on_startup":False,
        "analytics.enabled":False, "feedback.enabled":False,
        "features.apps":False, "features.shell_tool":False, "features.multi_agent":False,
        "features.remote_plugin":False, "features.shell_snapshot":False,
        "features.skill_mcp_dependency_install":False,
    }
    provider = dict(name="ChatGPT plan", base_url=RESOURCE, env_key="ACCESS_TOKEN", wire_api="responses",
                    requires_openai_auth=False, supports_websockets=False, request_max_retries=0, stream_max_retries=0)
    config.update({"model_providers."+PROVIDER+"."+key: value for key, value in provider.items()})
    for key, value in config.items():
        args.extend(["-c",key+"="+json.dumps(value)])
    return args


def protocol_error():
    return RuntimeUnavailable("Codex 协议或会话不匹配，已停止 / Invalid Codex session or protocol.")


def disconnected():
    return RuntimeUnavailable("Codex 连接中断，未自动重试 / Codex disconnected. Nothing was replayed.")


def public_error(payload):
    # Raw server errors may contain account details, local paths or request bodies.
    value = str(payload).casefold()
    if any(k in value for k in ("429","rate_limit","usagelimit","usage_limit","quota")):
        return RuntimeUnavailable("ChatGPT 用量受限，未自动重试 / Usage limit reached. Check Manage usage.")
    if any(k in value for k in ("401","403","unauthor","forbidden","authentication")):
        return RuntimeUnavailable("订阅授权或模型访问不可用，请检查登录 / Check ChatGPT sign-in and model access.")
    if "timeout" in value or "timed out" in value:
        return RuntimeUnavailable("Codex 请求超时，未重发 / Codex request timed out. No retry.")
    if "service_tier" in value or "service tier" in value or "effort" in value:
        return RuntimeUnavailable("当前账号或模型不接受所选速度或推理档 / Selected speed or reasoning option unavailable.")
    return RuntimeUnavailable("Codex 请求未完成，未切换模型或重发 / Codex request failed. No retry or fallback.")


class Rpc:
    def __init__(self, process, stopped):
        self.process = process
        self.stopped = stopped
        self.inbox = queue.Queue(maxsize=512)
        self.closed = threading.Event()
        self.serial = 0
        self.early = deque()
        self.reader = threading.Thread(target=self._read, name="ryolume-codex-stdio", daemon=True)
        self.reader.start()

    def _put(self, msg):
        while not self.closed.is_set():
            try:
                self.inbox.put(msg,timeout=.1)
                return
            except queue.Full:
                pass

    def _read(self):
        try:
            while not self.closed.is_set():
                raw = self.process.stdout.readline(MAX_FRAME+1)
                if not raw:
                    break
                if len(raw)>MAX_FRAME or not raw.endswith(b"\n"):
                    raise ValueError("Invalid RPC length")
                msg = json.loads(raw.decode("utf8"))
                if not isinstance(msg,dict):
                    raise ValueError("Invalid RPC frame")
                self._put(msg)
        except (OSError, ValueError, RecursionError):
            self._put(protocol_error())
        finally:
            self._put(disconnected())

    def send(self, data):
        raw = (json.dumps(data, ensure_ascii=False, separators=(",",":"), allow_nan=False)+"\n").encode("utf8")
        if len(raw)>MAX_FRAME:
            raise RuntimeUnavailable("请求过大，未发送 / Request too large.")
        try:
            self.process.stdin.write(raw)
            self.process.stdin.flush()
        except (OSError,ValueError):
            raise disconnected() from None

    def receive(self, deadline):
        if self.stopped():
            raise AgentCancelled("Cancelled")
        if self.early:
            return self.early.popleft()
        return self._incoming(deadline)

    def _incoming(self,deadline):
        while True:
            if self.stopped():
                raise AgentCancelled("Cancelled")
            remaining = deadline-time.monotonic()
            if remaining<=0:
                raise RuntimeUnavailable("Codex 长时间无响应，已停止 / Codex response timed out.")
            try:
                msg = self.inbox.get(timeout=min(.08,remaining))
            except queue.Empty:
                continue
            if isinstance(msg,Exception):
                raise msg
            return msg

    def request(self, method, params, timeout=15):
        if self.stopped():
            raise AgentCancelled("Cancelled")
        self.serial += 1
        self.send(dict(id=self.serial, method=method, params=params))
        deadline = time.monotonic()+timeout
        while True:
            msg = self._incoming(deadline)
            if "method" in msg:
                if method=="turn/start":
                    # Notifications can race the RPC acknowledgment. Dispatch only
                    # after both the thread and turn IDs can be validated.
                    if len(self.early)>=128:
                        raise protocol_error()
                    self.early.append(msg)
                elif "id" in msg or msg.get("method") in ("error","turn/started","turn/completed"):
                    raise protocol_error()
                continue
            if type(msg.get("id")) is not int or msg["id"]!=self.serial:
                raise protocol_error()
            if "error" in msg:
                raise public_error(msg["error"])
            if not isinstance(msg.get("result"),dict):
                raise protocol_error()
            return msg["result"]

    def initialize(self):
        result = self.request("initialize", dict(clientInfo=dict(name="RyoLume",title="RyoLume",version=APP_VERSION),
                                                capabilities={"experimentalApi":True}))
        if not isinstance(result.get("userAgent"),str):
            raise protocol_error()
        self.send({"method":"initialized"})

    def interrupt(self, thread_id, turn_id):
        self.serial += 1
        try:
            self.send(dict(id=self.serial,method="turn/interrupt",params=dict(threadId=thread_id,turnId=turn_id)))
        except RuntimeUnavailable:
            pass

    def close(self):
        self.closed.set()
        try:
            self.process.stdin.close()
        except (OSError,ValueError):
            pass
        try:
            self.process.wait(timeout=1.5)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait(timeout=3)
        self.reader.join(timeout=1)
        self.process.stdout.close()


@contextmanager
def server(stopped, session=None):
    from chatgpt_plan import PLAN_SCOPES
    if session is not None and (not PLAN_SCOPES.issubset(session.scopes) or not session.access_token
                                or session.expires_at<=time.time()):
        raise RuntimeUnavailable("请重新授权 ChatGPT / Renew ChatGPT authorization.")
    if stopped():
        raise AgentCancelled("Cancelled")
    binary,version,digest = locate()
    with tempfile.TemporaryDirectory(prefix="ryo-codex-") as base:
        home = Path(base).resolve()
        env = child_environment(home, session.access_token if session else None)
        try:
            process = subprocess.Popen(arguments(binary), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                       stderr=subprocess.DEVNULL, env=env, cwd=home/"empty", close_fds=True,
                                       creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        except OSError:
            raise RuntimeUnavailable("无法启动 Codex / Could not start Codex.") from None
        finally:
            env.pop("ACCESS_TOKEN",None)
        rpc = Rpc(process, stopped)
        rpc.version, rpc.digest = version,digest
        try:
            rpc.initialize()
            yield rpc
        finally:
            rpc.close()
