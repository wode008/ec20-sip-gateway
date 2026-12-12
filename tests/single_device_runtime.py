"""Check an already configured gateway without login, setup, calls or SMS.

Usage: python3 tests/single_device_runtime.py http://192.168.10.6:8080 --sip-user 1002
An unauthenticated SIP OPTIONS query checks UDP reachability only; it never
registers a contact or originates a call.
"""
import argparse
import json
import re
import secrets
import socket
import urllib.error
import urllib.parse
import urllib.request


def check_runtime(base, sip_user, sip_port=5060):
    base = base.rstrip("/")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def get(path):
        with opener.open(base + path, timeout=5) as response:
            return response.status, response.read()

    assert get("/healthz")[0] == 204
    status, body = get("/api/bootstrap")
    bootstrap = json.loads(body)
    assert status == 200 and bootstrap["configured"] is True
    assert bootstrap["authenticated"] is False
    status, body = get("/")
    assert status == 200 and b"EC20" in body
    assets = re.findall(r'(?:src|href)="(/assets/[^\"]+)"', body.decode())
    assert assets
    for asset in assets:
        status, body = get(asset)
        assert status == 200 and body
    for path, expected in (("/api/calls", 401), ("/api/sms", 401),
                           ("/api/device", 401), ("/api/setup/device", 403)):
        try:
            get(path)
        except urllib.error.HTTPError as error:
            assert error.code == expected, (path, error.code)
        else:
            raise AssertionError("Unexpected unauthenticated access: " + path)

    host = urllib.parse.urlsplit(base).hostname
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.connect((host, sip_port))
        sock.settimeout(5)
        local_ip, local_port = sock.getsockname()
        token = secrets.token_hex(10)
        request = (f"OPTIONS sip:{sip_user}@{host}:{sip_port} SIP/2.0\r\n"
                   f"Via: SIP/2.0/UDP {local_ip}:{local_port};branch=z9hG4bK-{token};rport\r\n"
                   f"From: <sip:rollback-probe@{host}>;tag={token}\r\n"
                   f"To: <sip:{sip_user}@{host}>\r\n"
                   f"Call-ID: {token}@{local_ip}\r\nCSeq: 1 OPTIONS\r\n"
                   "Max-Forwards: 1\r\nContent-Length: 0\r\n\r\n")
        sock.send(request.encode())
        response = sock.recv(8192).decode()
        assert response.startswith("SIP/2.0 401"), response.splitlines()[0]
        assert "WWW-Authenticate:" in response
    return {"health": "healthy", "configured": True, "web_assets": len(assets),
            "protected_routes": True, "sip_options": "401 authentication required"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base_url")
    parser.add_argument("--sip-user", required=True)
    args = parser.parse_args()
    print(json.dumps(check_runtime(args.base_url, args.sip_user), ensure_ascii=False))
