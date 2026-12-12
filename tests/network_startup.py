"""Run the real startup script/renderer in an isolated filesystem, without a modem.
Usage: python3 tests/network_startup.py /path/to/compiled/gateway
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

binary = Path(sys.argv[1]).resolve()
source = Path(__file__).resolve().parents[1] / 'deploy/asterisk/start.sh'
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    config = root / 'config'
    config.mkdir()
    etc = root / 'etc'
    etc.mkdir()
    stub = root / 'asterisk'
    stub.write_text('#!/bin/sh\necho asterisk-started\n')
    stub.chmod(0o755)
    script = source.read_text().replace('/usr/local/bin/gateway', str(binary)).replace('/etc/asterisk', str(etc)).replace('/var/lib/asterisk', str(root / 'modem')).replace('/usr/share/asterisk', str(root / 'share')).replace('/usr/sbin/asterisk', str(stub))
    start = root / 'start.sh'
    start.write_text(script)
    env = dict(os.environ, CONFIG_DIR=str(config), LAN_IP='192.168.10.5', AMI_SECRET='test-secret-1234')
    def boot(ok=True):
        p = subprocess.run(['sh', str(start)], env=env, text=True, capture_output=True)
        assert (p.returncode == 0) == ok, p.stderr
        assert ('asterisk-started' in p.stdout) == ok, p.stdout
    boot()
    assert 'external_' not in (etc / 'network.conf').read_text()
    data = dict(enabled=True, signalingAddress='sip.example.com', mediaAddress='203.0.113.20', signalingPort=15060, localNets=['192.168.10.0/24'])
    (config / 'network.json').write_text(json.dumps(data))
    for _ in range(2):
        boot()
        text = (etc / 'network.conf').read_text()
        assert 'external_media_address=203.0.113.20\n' in text
        assert 'external_signaling_port=15060\n' in text
        assert 'local_net=192.168.10.0/24\n' in text
        assert f'#include "{etc}/network.conf"' in (etc / 'pjsip.conf').read_text()
    data['enabled'] = False
    (config / 'network.json').write_text(json.dumps(data))
    boot()
    assert 'external_' not in (etc / 'network.conf').read_text()
    (config / 'network.json').write_text('{broken')
    boot(ok=False)
print('PASS: default LAN, public settings across two starts, disable, corrupt-config refusal')
