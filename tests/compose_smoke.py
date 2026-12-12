"""Run against a hardware-free Compose stack with isolated ports and data."""
import base64
import hashlib
import http.cookiejar
import json
import os
import re
import socket
import time
import urllib.error
import urllib.request

host = os.environ["LAN_IP"]
base = "http://" + host + ":" + os.getenv("WEB_PORT", "8080")
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))


def api(path, payload=None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(base + "/api/" + path, data=data,
                                 headers={"Content-Type": "application/json"})
    with opener.open(req, timeout=20) as res:
        return json.load(res)


for attempt in range(30):
    try:
        assert api("bootstrap")["configured"] is False
        with urllib.request.urlopen(base + "/", timeout=4) as res:
            assert b"EC20" in res.read()
        break
    except OSError:
        if attempt == 29:
            raise
        time.sleep(2)

try:
    api("setup/device")
except urllib.error.HTTPError as error:
    assert error.code != 403, "first-run device check must not require a deployment token"

admin_password = "smoke-admin-password"
sip_password = "smoke-sip-password"
assert api("setup", {"admin": "smoke", "password": admin_password,
                     "sip": "1001", "sipPassword": sip_password})["sip"] == "1001"
assert api("bootstrap")["authenticated"]
assert api("calls") == []
assert api("sms") == []
device = api("device")
assert device.get("registered") == "no", device

# Register a local UDP SIP contact and verify the browser API sees it.
digest = lambda s: hashlib.md5(s.encode()).hexdigest()
with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
    sock.bind((host, 0))
    sock.connect((host, 5060))
    sock.settimeout(5)
    addr = f"{host}:{sock.getsockname()[1]}"
    uri = f"sip:{host}:5060"

    def register(sequence, authorization=""):
        packet = (f"REGISTER {uri} SIP/2.0\r\n"
                  f"Via: SIP/2.0/UDP {addr};branch=z9hG4bK-smoke-{sequence};rport\r\n"
                  f"From: <sip:1001@{host}>;tag=smoke\r\nTo: <sip:1001@{host}>\r\n"
                  f"Call-ID: smoke-test@{host}\r\nCSeq: {sequence} REGISTER\r\n"
                  f"Contact: <sip:1001@{addr}>\r\nExpires: 60\r\nMax-Forwards: 70\r\n"
                  f"{authorization}Content-Length: 0\r\n\r\n")
        sock.send(packet.encode())
        return sock.recv(8192).decode()

    challenge = register(1)
    assert challenge.startswith("SIP/2.0 401"), challenge
    nonce = re.search(r'nonce="([^"]+)"', challenge).group(1)
    realm = re.search(r'realm="([^"]+)"', challenge).group(1)
    nc, cnonce = "00000001", "a1b2c3d4"
    response = digest(f"{digest(f'1001:{realm}:{sip_password}')}:{nonce}:{nc}:{cnonce}:auth:{digest(f'REGISTER:{uri}')}")
    auth = (f'Authorization: Digest username="1001", realm="{realm}", nonce="{nonce}", uri="{uri}", '
            f'response="{response}", algorithm=MD5, qop=auth, nc={nc}, cnonce="{cnonce}"\r\n')
    registered = register(2, auth)
    assert registered.startswith("SIP/2.0 200"), registered
    assert api("device")["registered"] == "yes"

    if os.environ.get("SMOKE_SMS_RECEIPTS") == "1":
        # Exercise the real PJSIP transaction and its AMI receipt.
        with socket.create_connection(("127.0.0.1", int(os.getenv("AMI_PORT", "5039"))), timeout=6) as conn:
            stream = conn.makefile("rb")
            stream.readline()

            def ami_send(**fields):
                conn.sendall(("".join(f"{k}: {v}\r\n" for k, v in fields.items()) + "\r\n").encode())

            def ami_frame():
                while True:
                    line = stream.readline()
                    assert line, "AMI disconnected"
                    lines = []
                    while line.strip():
                        lines.append(line.decode().strip().split(": ", 1))
                        line = stream.readline()
                    if lines:
                        return dict(lines)

            ami_send(Action="Login", Username="gateway", Secret=os.environ["AMI_SECRET"], Events="user")
            assert ami_frame()["Response"] == "Success"
            receipt_id = "SMSRECEIPTTEST"
            sms = "【EC20 收到于 2026-01-01 08:00:00 北京时间】\n" + "测" * 400
            ami_send(Action="MessageSend", ActionID=receipt_id, Destination="pjsip:1001",
                     To=f"sip:1001@{host}", From=f"sip:10086@{host}",
                     Base64Body=base64.b64encode(sms.encode()).decode(),
                     Variable=f"X-EC20-Delivery-ID={receipt_id}")
            while True:
                head, body = sock.recv(16384).decode().split("\r\n\r\n", 1)
                lines = head.split("\r\n")
                headers = dict(line.split(": ", 1) for line in lines[1:])
                to = headers["To"]
                if ";tag=" not in to:
                    to += ";tag=smoke-receipt"
                response = ("SIP/2.0 200 OK\r\n" + f"To: {to}\r\n" +
                            "".join(f"{key}: {headers[key]}\r\n" for key in ("Via", "From", "Call-ID", "CSeq")) +
                            "Content-Length: 0\r\n\r\n")
                sock.send(response.encode())
                if lines[0].startswith("MESSAGE "):
                    assert body == sms, "SMS was truncated or changed"
                    break
            while True:
                event = ami_frame()
                if event.get("Event") == "GatewaySMSDelivery":
                    assert event["DeliveryID"] == receipt_id and event["SIPCode"] == "200", event
                    break
                assert event.get("Response") != "Error", event

api("logout", {})
api("login", {"admin": "smoke", "password": admin_password})
assert api("bootstrap")["authenticated"]
