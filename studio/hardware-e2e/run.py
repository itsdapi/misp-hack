"""Local Windows acceptance test using the real Studio UI and a USB speaker."""

import argparse
import json
import math
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager, suppress
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener


ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "builds" / "hardware-e2e"
NODE = "EQ77Media"
MODE = "standard"
ELEMENT = "element-6066-11e4-a52e-4f735466cecf"
EXTRACT = ("从音箱提取固件", "Extract firmware from speaker")
EXTRACTED_PATH = ("两次读取一致，已保存 2 MiB 固件：", "Both reads matched. The 2 MiB firmware image was saved to ")
CLOSE = ("关闭", "Close")
DIALOG = '[role="dialog"][data-state="open"]'
FOOTER_BUTTON = f'{DIALOG} [data-slot="dialog-footer"] button'
GAIN = '[role="slider"][aria-label="全局增益"], [role="slider"][aria-label="Global gain"]'


def wait_for(description, condition, timeout=30):
    deadline = time.monotonic() + timeout
    while True:
        result = condition()
        if result:
            return result
        if time.monotonic() >= deadline:
            raise RuntimeError(f"等待超时：{description}")
        time.sleep(0.25)


class StudioWindow:
    def __init__(self, port):
        self.url = f"http://127.0.0.1:{port}"
        self.opener = build_opener(ProxyHandler({}))
        self.session = None

    def request(self, method, path, data=None, timeout=30):
        body = json.dumps(data).encode("utf-8") if data is not None else None
        request = Request(self.url + path, body, {"Content-Type": "application/json"}, method=method)
        try:
            with self.opener.open(request, timeout=timeout) as response:
                return json.load(response)["value"]
        except HTTPError as error:
            detail = error.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"WebDriver {method} {path}: {detail}") from error

    def command(self, method, path, data=None):
        return self.request(method, f"/session/{self.session}{path}", data)

    def script(self, source, *args):
        return self.command("POST", "/execute/sync", {"script": source, "args": list(args)})

    def find(self, selector, labels=(), contains=False):
        return self.script(
            """
            const [selector, labels, contains] = arguments;
            return [...document.querySelectorAll(selector)].find(element => {
              if (!element.checkVisibility() || element.disabled || element.getAttribute('aria-disabled') === 'true') {
                return false;
              }
              const text = element.innerText.trim();
              return !labels.length || labels.some(label => contains ? text.includes(label) : text === label);
            }) ?? null;
            """,
            selector, labels, contains,
        )

    def click(self, selector, labels=(), contains=False):
        element = wait_for(" / ".join(labels) or selector, lambda: self.find(selector, labels, contains))
        self.command("POST", f"/element/{element[ELEMENT]}/click", {})

    def keys(self, element, keys):
        self.command("POST", f"/element/{element[ELEMENT]}/value", {"text": keys})

    def save_ui_log(self, path):
        text = self.script("return document.querySelector(arguments[0])?.innerText ?? document.body.innerText", DIALOG)
        path.write_text(text + "\n", encoding="utf-8")

    def close_task(self):
        self.click(FOOTER_BUTTON, CLOSE)
        wait_for("任务对话框关闭", lambda: not self.find(DIALOG))


@contextmanager
def open_studio(args, run_dir):
    driver = shutil.which("tauri-driver")
    edge = shutil.which("msedgedriver")
    if not driver or not edge:
        raise RuntimeError("请先安装 tauri-driver 和与本机版本匹配的 msedgedriver，并把两者放到 PATH。")

    # Reserve both ports together so the OS cannot return the same one twice.
    with socket.socket() as server, socket.socket() as native:
        server.bind(("127.0.0.1", 0))
        native.bind(("127.0.0.1", 0))
        port = server.getsockname()[1]
        native_port = native.getsockname()[1]

    window = StudioWindow(port)
    env = {**os.environ, "MISP_SNAPSHOT_DIR": str(run_dir / "snapshots")}
    command = [driver, "--port", str(port), "--native-port", str(native_port), "--native-driver", edge]
    with (run_dir / "webdriver.log").open("wb") as log:
        process = subprocess.Popen(command, cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
        try:
            def driver_ready():
                if process.poll() is not None:
                    raise RuntimeError("tauri-driver 提前退出，请查看 webdriver.log。")
                try:
                    return window.request("GET", "/status", timeout=2)["ready"]
                except (URLError, TimeoutError):
                    return False

            wait_for("WebDriver 启动", driver_ready)
            session = window.request("POST", "/session", {"capabilities": {"alwaysMatch": {
                "browserName": "wry",
                "tauri:options": {"application": str(args.app), "args": ["--hardware-e2e"]},
            }}}, timeout=90)
            window.session = session["sessionId"]
            yield window
        finally:
            if window.session:
                with suppress(RuntimeError, OSError):
                    window.command("DELETE", "")
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=10)


def load_gain(image):
    # Use the same local firmware importer as Studio, with scratch files in a temporary directory.
    from misp.firmware import IMAGE_SIZE, extract_import_stream_bytes
    from misp.worker import load_stream

    raw = image.read_bytes()
    if len(raw) != IMAGE_SIZE:
        raise RuntimeError(f"固件大小不是 2 MiB：{image}")
    with tempfile.TemporaryDirectory(prefix="misp-hardware-acceptance-") as temp:
        stream = Path(temp) / "stream.bin"
        stream.write_bytes(extract_import_stream_bytes(raw))
        document = load_stream(str(stream))
    nodes = [node for node in document["topology"]["nodes"] if node.get("protocolName") == NODE]
    if len(nodes) != 1:
        raise RuntimeError(f"固件中找不到唯一的 {NODE} 节点：{image}")
    config = document["configs"][nodes[0]["config"][MODE]]
    return float(config["value"]["global_gain"])


def wait_for_task(window, description, log, timeout):
    def completed():
        stage = window.script(
            """
            const dialog = document.querySelector(arguments[0]);
            if (!dialog) return 'closed';
            const texts = [...dialog.querySelectorAll('span')].map(span => span.innerText.trim());
            if (texts.includes('失败') || texts.includes('Failed')) return 'failed';
            return texts.includes('已完成') || texts.includes('Completed') ? 'done' : null;
            """, DIALOG,
        )
        if stage == "failed" or stage == "closed":
            raise RuntimeError(f"{description}失败或对话框已关闭，请查看 {log.name}。")
        return stage == "done"

    try:
        wait_for(description, completed, timeout)
    finally:
        with suppress(RuntimeError, OSError):
            window.save_ui_log(log)


def wait_for_speaker(window, timeout, expected_busid=None):
    def normal_usb():
        response = window.script("""
            return window.__TAURI_INTERNALS__.invoke('studio_request', {
              request: { op: 'check_device', payload: {} },
            });
        """)
        if not response["ok"] or response["data"]["state"] != "normal-shared":
            return None
        busid = response["data"]["busid"]
        if expected_busid is not None and busid != expected_busid:
            raise RuntimeError(f"重启后音箱出现在其他 USB 端口：预期 {expected_busid}，实际 {busid}。")
        return busid

    return wait_for("音箱恢复到已共享的普通 USB 模式", normal_usb, timeout)


def extract(window, directory, timeout, *, welcome=False):
    directory.mkdir()
    if welcome:
        window.click("main button, .welcome-card", EXTRACT, contains=True)
    else:
        window.click("header button", ("文件", "File"))
        window.click('[role="menuitem"]', EXTRACT, contains=True)
    print("即将读取固件。请在 Windows UAC 出现时批准。", flush=True)
    window.click(FOOTER_BUTTON, ("开始提取", "Start extraction"))
    log = directory / "studio.log"
    wait_for_task(window, "固件提取", log, timeout)
    paths = {
        Path(line.removeprefix(prefix).strip())
        for line in log.read_text(encoding="utf-8").splitlines()
        for prefix in EXTRACTED_PATH if line.startswith(prefix)
    }
    if len(paths) != 1:
        raise RuntimeError(f"未能从 Studio 结果确定唯一的固件路径：{log}")
    source = paths.pop()
    if not source.is_absolute() or not source.match("misp-firmware-*.bin") or not source.is_file():
        raise RuntimeError(f"Studio 报告的固件路径不可用：{source}")
    image = directory / source.name
    if source.resolve() != image.resolve():
        shutil.copy2(source, image)
    print(f"已收集提取固件：{image}", flush=True)
    window.close_task()
    return image


def change_gain(window, before, target_gain=None):
    wait_for("标准模式已选中", lambda: window.find(
        'header button[data-state="on"]', ("标准", "Standard"),
    ))
    window.click(f'button[data-node-protocol="{NODE}"][aria-pressed]')
    slider = wait_for("全局增益控件", lambda: window.find(GAIN))
    current = float(window.script("return Number(arguments[0].getAttribute('aria-valuenow'))", slider))
    if not math.isclose(current, before, abs_tol=0.051):
        raise RuntimeError(f"界面增益 {current:g} dB 与提取固件 {before:g} dB 不一致。")
    minimum = float(window.script("return Number(arguments[0].getAttribute('aria-valuemin'))", slider))
    maximum = float(window.script("return Number(arguments[0].getAttribute('aria-valuemax'))", slider))
    target = target_gain if target_gain is not None else round(before - 3 if before - 3 >= minimum else before + 3, 1)
    if not minimum <= target <= maximum or not math.isclose(target, round(target, 1)):
        raise RuntimeError(f"目标增益 {target:g} dB 必须在 {minimum:g} 至 {maximum:g} dB 内，精确到 0.1 dB。")
    if math.isclose(current, target, abs_tol=0.051):
        raise RuntimeError(f"目标增益与当前值相同（{target:g} dB），无法用读回结果验证改动。")
    window.keys(slider, "\ue007")  # Enter opens the numeric editor.
    entry = wait_for("全局增益文本框", lambda: window.find('input[inputmode="decimal"]:focus'))
    window.keys(entry, f"\ue009a\ue000{target:.1f}\ue007")  # Ctrl+A, release modifiers, type, Enter.
    wait_for("全局增益更新", lambda: math.isclose(
        float(window.script("return Number(arguments[0].getAttribute('aria-valuenow'))", slider)),
        target, abs_tol=0.001,
    ))
    return target


def run(args, run_dir, report):
    with open_studio(args, run_dir) as window:
        wait_for("Studio 桌面桥接启动", lambda: window.script("return !!window.__TAURI_INTERNALS__?.invoke"))
        directory = window.script("return window.__TAURI_INTERNALS__.invoke('hardware_e2e_extract_directory')")
        if not directory or Path(directory).resolve() != args.app.parent:
            raise RuntimeError("Studio 没有将验收模式的保存位置设为 EXE 所在目录。")
        print(f"自动提取保存位置：{directory}", flush=True)
        baseline = extract(window, run_dir / "before", args.timeout, welcome=True)
        report["baseline"] = str(baseline)
        before = load_gain(baseline)
        target = change_gain(window, before, args.target_gain)
        report.update(before_db=before, expected_db=target)

        if args.pause_before_flash:
            input("基线已保存。按本轮验收要求调整设备状态，完成后按 Enter。")
        busid = wait_for_speaker(window, args.timeout)
        report["pre_flash_busid"] = busid
        window.click("header button", ("刷入", "Flash"))
        window.click('[role="dialog"] button', ("准备刷入", "Prepare flash"))
        wait_for("当前工作区刷入确认框", lambda: window.find(
            f"{DIALOG} h2", ("刷入当前工作区", "Flash current workspace"),
        ))
        print(f"{NODE} / {MODE} 全局增益：{before:g} → {target:g} dB。", flush=True)
        print("即将自动确认刷入。请在 Windows UAC 出现时批准。", flush=True)
        window.click(FOOTER_BUTTON, ("确认刷入", "Confirm flash"))
        wait_for_task(window, "刷入校验", run_dir / "flash.log", args.timeout)
        window.close_task()

        wait_for_speaker(window, args.timeout, expected_busid=busid)
        readback = extract(window, run_dir / "after", args.timeout)
        report["readback"] = str(readback)
        after = load_gain(readback)
        report["actual_db"] = after
        if not math.isclose(after, target, abs_tol=0.051):
            raise RuntimeError(f"重启后读回 {after:g} dB，预期 {target:g} dB。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app", type=Path, required=True, help="已安装或解压的 misp-studio.exe 路径")
    parser.add_argument("--timeout", type=int, default=600, help="每次硬件操作的等待秒数（默认 600）")
    parser.add_argument("--target-gain", type=float, help="本轮要写入的全局增益，单位 dB")
    parser.add_argument("--pause-before-flash", action="store_true", help="提取基线后暂停，便于切换本轮测试条件")
    args = parser.parse_args()
    args.app = args.app.resolve()
    if os.name != "nt" or not args.app.is_file() or args.app.suffix.lower() != ".exe":
        parser.error("请在 Windows 上传入现有 Studio EXE 的路径。")
    if args.timeout <= 0:
        parser.error("--timeout 必须大于零。")
    if not sys.stdin.isatty():
        parser.error("请从本地终端运行，并在 Windows 桌面批准 UAC。")

    sys.path.insert(0, str(ROOT))
    RESULTS.mkdir(parents=True, exist_ok=True)
    run_dir = Path(tempfile.mkdtemp(prefix=time.strftime("%Y%m%d-%H%M%S-"), dir=RESULTS))
    print(f"验收产物：{run_dir}", flush=True)
    report = {"result": "fail", "app": str(args.app), "node": NODE, "mode": MODE}
    try:
        run(args, run_dir, report)
        report["result"] = "pass"
        print(f"通过：重启后重新提取读回 {report['actual_db']:g} dB。")
        return 0
    except (Exception, KeyboardInterrupt) as error:
        report["error"] = str(error) or type(error).__name__
        print(f"验收未通过：{report['error']}", file=sys.stderr)
        return 1
    finally:
        (run_dir / "result.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
