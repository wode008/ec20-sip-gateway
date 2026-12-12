#!/usr/bin/env python3
"""Offline first installation. Python 3 standard library only; never builds/pulls."""
import argparse
import hashlib
import ipaddress
import json
import os
import pathlib
import platform
import re
import secrets
import socket
import stat
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent


def run(*args, capture=False):
    if capture:
        result = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        stdout = result.stdout.decode("utf-8", errors="replace").strip()
        stderr = result.stderr.decode("utf-8", errors="replace").strip()
        if result.returncode:
            raise subprocess.CalledProcessError(result.returncode, args, output=stdout, stderr=stderr)
        return stdout
    return subprocess.run(args, check=True)


def verify_files(root):
    for line in (root / "SHA256SUMS").read_text().splitlines():
        digest, name = line.split("  ", 1)
        path = (root / name).resolve()
        if path.parent != root.resolve() or path.is_symlink():
            raise ValueError("Invalid checksum path")
        with path.open("rb") as source:
            actual = hashlib.sha256()
            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                actual.update(chunk)
        if actual.hexdigest() != digest:
            raise ValueError("文件校验失败: " + name)


def validate_ip(value):
    address = ipaddress.ip_address(value)
    private = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
    if address.version != 4 or not any(address in ipaddress.ip_network(network) for network in private):
        raise ValueError("请输入本机可供手机访问的局域网 IPv4 地址")
    return str(address)


def device_group(at, audio):
    paths = [pathlib.Path(value) for value in (at, audio)]
    for path in paths:
        if not str(path).startswith("/dev/") or not re.fullmatch(r"[A-Za-z0-9_./:+-]+", str(path)):
            raise ValueError("串口必须是 /dev 下不含空格的设备路径")
    if paths[0].resolve() == paths[1].resolve():
        raise ValueError("AT 和音频口必须是不同的设备")
    info = [path.stat() for path in paths]
    if not all(stat.S_ISCHR(item.st_mode) for item in info):
        raise ValueError("串口路径必须指向字符设备")
    if info[0].st_gid != info[1].st_gid:
        raise ValueError("两个串口的设备组不同，需要人工确认权限")
    return info[0].st_gid


def usb_info(tty, sys_root):
    info = {"usb_id": "", "vendor": "", "product_id": "", "label": "", "interface": ""}

    def read(path):
        try:
            return "".join(c for c in path.read_bytes().decode("utf-8", errors="replace").strip() if c.isprintable())
        except OSError:
            return ""

    node = (sys_root / tty / "device").resolve()
    for parent in (node,) + tuple(node.parents):
        if not info["interface"]:
            interface = read(parent / "bInterfaceNumber")
            info["interface"] = interface.lower().zfill(2) if interface else ""
        vendor, product = read(parent / "idVendor"), read(parent / "idProduct")
        if vendor and product:
            info.update(usb_id=str(parent), vendor=vendor.lower(), product_id=product.lower(),
                        label=" ".join(filter(None, [read(parent / "manufacturer"), read(parent / "product")])))
            break
    # Recommendations apply only to the hardware profile already supported here.
    info["role"] = {"02": "AT", "01": "音频"}.get(info["interface"], "") if (info["vendor"], info["product_id"]) == ("2c7c", "0125") else ""
    return info


def scan_serial_ports(dev_root=None, sys_root=None):
    dev_root = pathlib.Path(dev_root or "/dev")
    sys_root = pathlib.Path(sys_root or "/sys/class/tty")
    ports = {}
    # First alias wins: stable USB ID, physical USB path, then tty device name.
    candidates = []
    for directory in (dev_root / "serial/by-id", dev_root / "serial/by-path"):
        candidates.extend(sorted(directory.glob("*")))
    for pattern in ("ttyUSB*", "ttyACM*"):
        candidates.extend(sorted(dev_root.glob(pattern)))
    for path in candidates:
        try:
            device = path.resolve()
            if not stat.S_ISCHR(path.stat().st_mode) or not device.name.startswith(("ttyUSB", "ttyACM")):
                continue
            if str(device) not in ports:
                ports[str(device)] = dict(path=str(path), device=str(device), **usb_info(device.name, sys_root))
        except OSError:
            continue  # An unplugged or inaccessible entry must not abort the scan.
    return sorted(ports.values(), key=lambda port: port["device"])


def select_serial_port(role, ports, exclude=None, usb_id=""):
    excluded = str(pathlib.Path(exclude).resolve()) if exclude else ""
    while True:
        available = [p for p in ports if p["device"] != excluded and
                     (not usb_id or not p["usb_id"] or p["usb_id"] == usb_id)]
        suggested = [i for i, port in enumerate(available, 1) if port["role"] == role]
        default = suggested[0] if len(suggested) == 1 else None
        print("\n选择" + role + "串口（仅扫描设备信息，不发送 AT 指令）：")
        for index, port in enumerate(available, 1):
            details = [port["label"] or "USB 串口"]
            if port["vendor"]:
                details.append(port["vendor"] + ":" + port["product_id"])
            if port["interface"]:
                details.append("接口 " + port["interface"])
            if port["role"]:
                details.append("建议" + port["role"] + "口")
            print(str(index) + ". " + port["path"] + " -> " + port["device"] + " [" + ", ".join(details) + "]")
        if not available:
            print("未找到可选 USB 串口，请检查供电、USB 线及宿主机驱动；连接后输入 r 重新扫描。")
        prompt = "输入序号、r 重新扫描、m 手动输入路径"
        if default:
            prompt += "（回车选 " + str(default) + "）"
        choice = input(prompt + ": ").strip()
        if choice.lower() == "r":
            ports = scan_serial_ports()
            continue
        if choice.lower() == "m":
            choice = input(role + "串口完整路径: ").strip()
        if choice.startswith("/dev/"):
            if str(pathlib.Path(choice).resolve()) == excluded:
                print("AT 和音频口必须是不同的设备。")
                continue
            return choice, ports
        if not choice and default:
            choice = str(default)
        if choice.isdecimal() and 1 <= int(choice) <= len(available):
            return available[int(choice) - 1]["path"], ports
        print("请选择列表中的有效序号，或输入 r / m。")


def supported_modules(ports):
    groups = {}
    for port in ports:
        if port["usb_id"] and (port["vendor"], port["product_id"]) == ("2c7c", "0125"):
            groups.setdefault(port["usb_id"], []).append(port)
    modules = []
    for usb_id, group in sorted(groups.items()):
        at = [p for p in group if p["role"] == "AT"]
        audio = [p for p in group if p["role"] == "音频"]
        if len(at) == len(audio) == 1 and at[0]["device"] != audio[0]["device"]:
            modules.append(dict(usb_id=usb_id, at=at[0]["path"], audio=audio[0]["path"]))
    return modules


def select_module(ports):
    while True:
        modules = supported_modules(ports)
        if modules:
            print("\n发现 " + str(len(modules)) + " 个已支持的 EC20 兼容模块，控制口和音频口已自动配对。")
            for index, module in enumerate(modules, 1):
                location = "（USB 位置 " + pathlib.Path(module["usb_id"]).name + "）" if len(modules) > 1 else ""
                print(str(index) + ". EC20 兼容模块" + location)
            if len(modules) > 1:
                print("如无法区分，请只连接要安装的模块，再输入 r 重新扫描。")
            prompt = "回车使用此模块" if len(modules) == 1 else "输入模块序号"
        else:
            print("\n未找到可自动配对的 EC20 模块，请检查模块供电、USB 连接和宿主机驱动。")
            prompt = "连接模块后输入 r 重新扫描"
        choice = input(prompt + "；r 重新扫描；m 高级手动选择串口: ").strip().lower()
        if choice == "r":
            ports = scan_serial_ports()
            continue
        if choice == "m":
            return None, ports
        if not choice and len(modules) == 1:
            choice = "1"
        if choice.isdecimal() and 1 <= int(choice) <= len(modules):
            module = modules[int(choice) - 1]
            return (module["at"], module["audio"]), ports
        print("请选择有效的模块序号，或输入 r / m。")


def select_devices(at=None, audio=None):
    if at and audio:
        return at, audio
    ports = scan_serial_ports()
    if not at and not audio:
        pair, ports = select_module(ports)
        if pair:
            return pair
    if not at:
        at, ports = select_serial_port("AT", ports, exclude=audio)
    selected = next((p for p in ports if p["device"] == str(pathlib.Path(at).resolve())), None)
    if not audio:
        audio, ports = select_serial_port("音频", ports, exclude=at, usb_id=selected["usb_id"] if selected else "")
    # Manually selected paths also get a module consistency check when metadata is available.
    selected_audio = next((p for p in ports if p["device"] == str(pathlib.Path(audio).resolve())), None)
    if selected and selected_audio and selected["usb_id"] and selected_audio["usb_id"] and selected["usb_id"] != selected_audio["usb_id"]:
        raise ValueError("AT 和音频口属于不同的 USB 模块，请重新选择")
    return at, audio


def write_env(path, settings):
    # Exclusive creation protects existing installations and their credentials.
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as output:
        output.write("".join(key + "=" + str(value) + "\n" for key, value in settings.items()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lan-ip")
    parser.add_argument("--at-device")
    parser.add_argument("--audio-device")
    parser.add_argument("--web-port", type=int, default=8080)
    parser.add_argument("--project-name", default="cellar")
    parser.add_argument("--configure-only", action="store_true", help="仅校验并生成配置，不导入或启动容器")
    args = parser.parse_args()
    if platform.system() != "Linux":
        raise ValueError("此安装包仅适用于 Linux Docker Engine 主机")
    verify_files(ROOT)
    manifest = json.loads((ROOT / "VERSION.json").read_text())
    arch = {"x86_64": "amd64", "aarch64": "arm64", "arm64": "arm64"}.get(platform.machine())
    if arch != manifest["architecture"]:
        raise ValueError("安装包架构与主机不匹配，请使用 linux/" + str(arch) + " 包")
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,39}", args.project_name):
        raise ValueError("项目名仅支持小写字母、数字、下划线和短横线")
    if (ROOT / ".env").exists():
        raise ValueError("已有 .env，已停止以保留原配置；请按文档启动或升级")
    if not 1024 <= args.web_port <= 65535 or args.web_port in (5039, 5060):
        raise ValueError("网页端口应在 1024–65535，且不得使用 5039/5060")
    at, audio = select_devices(args.at_device, args.audio_device)
    print("模块接口已确认。")
    gid = device_group(at, audio)
    ip = validate_ip(args.lan_ip or input("本机局域网 IPv4 地址: ").strip())
    # Binding proves this address belongs to the host and checks key conflicts.
    for host, port, kind in [(ip, args.web_port, socket.SOCK_STREAM), ("127.0.0.1", 5039, socket.SOCK_STREAM), (ip, 5060, socket.SOCK_DGRAM)]:
        with socket.socket(socket.AF_INET, kind) as probe:
            probe.bind((host, port))
    compose = ["docker", "compose", "--project-directory", str(ROOT), "--env-file", str(ROOT / ".env"), "-f", str(ROOT / "compose.yaml")]
    if not args.configure_only:
        try:
            run("docker", "info", capture=True)
        except FileNotFoundError as error:
            raise ValueError("未找到 Docker。请先在主机安装并启动 Docker Engine，再运行安装脚本。") from error
        except subprocess.CalledProcessError as error:
            detail = error.stderr or error.output or "无错误详情"
            raise ValueError("Docker Engine 当前不可用，请检查 Docker 服务和当前用户权限：" + detail) from error
        try:
            run("docker", "compose", "version", capture=True)
        except FileNotFoundError as error:
            raise ValueError("未找到 Docker 命令，请先安装 Docker Engine。") from error
        except subprocess.CalledProcessError as error:
            detail = error.stderr or error.output or "无错误详情"
            raise ValueError("Docker Compose 插件不可用。请先安装 Docker Compose v2 插件；原始错误：" + detail) from error
        help_text = run("docker", "compose", "up", "--help", capture=True)
        if not all(flag in help_text for flag in ("--wait", "--wait-timeout", "--pull")):
            raise ValueError("Compose 版本过旧；请提前安装支持 --wait、--wait-timeout、--pull 的 Compose v2")
        existing = run("docker", "ps", "-a", "--filter", "label=com.docker.compose.project=" + args.project_name, "--format", "{{.ID}}", capture=True)
        if existing:
            raise ValueError("该项目已有容器，请按升级文档操作，不自动覆盖")
    settings = {"COMPOSE_PROJECT_NAME": args.project_name, "CELLAR_IMAGE": manifest["image_tag"], "LAN_IP": ip, "WEB_PORT": args.web_port, "AMI_PORT": 5039, "AMI_SECRET": secrets.token_hex(24), "EC20_AT_DEVICE": at, "EC20_AUDIO_DEVICE": audio, "SERIAL_GID": gid}
    write_env(ROOT / ".env", settings)
    # The package configuration must win over unrelated shell variables.
    for key in settings:
        os.environ.pop(key, None)
    if args.configure_only:
        print("配置已生成，尚未启动服务。")
        return
    run("docker", "load", "-i", str(ROOT / "gateway-image.tar"))
    loaded = json.loads(run("docker", "image", "inspect", manifest["image_tag"], capture=True))[0]
    if (loaded["Id"] not in (manifest["image_id"], manifest["image_config_digest"]) or
            loaded["Architecture"] != arch or loaded["RootFS"]["Layers"] != manifest["rootfs_layers"]):
        raise ValueError("导入镜像的 ID 或架构与交付清单不一致")
    run(*compose, "config", "--quiet")
    run(*compose, "up", "-d", "--no-build", "--pull", "never", "--wait", "--wait-timeout", "120")
    print("服务已启动。后台: http://" + ip + ":" + str(args.web_port))
    print("请创建管理员、检查模块和 SIM，再生成二维码配置 Linphone；实际通话由您手动验收。")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, EOFError, subprocess.CalledProcessError) as error:
        print("安装未完成:", error, file=sys.stderr)
        print("如已生成 .env，请保留该文件，参考安装文档排查；不会自动删除数据卷。", file=sys.stderr)
        sys.exit(1)
