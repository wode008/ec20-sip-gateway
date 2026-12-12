#!/usr/bin/env python3
"""Linux/Docker integration: isolated PTYs, no USB, network or customer data."""
import argparse
import json
import os
import pathlib
import pty
import re
import select
import subprocess
import tempfile
import threading
import time
import tty
import uuid


def run(*args):
    return subprocess.check_output(args, text=True, stderr=subprocess.STDOUT).strip()


def verify(image, startup):
    name = 'cellar-modem-qa-' + uuid.uuid4().hex[:10]
    descriptors = [pty.openpty(), pty.openpty()]
    for master, slave in descriptors:
        tty.setraw(slave)
        os.chmod(os.ttyname(slave), 0o666)
    master = descriptors[0][0]
    stop = threading.Event()
    commands = []
    state = {'incoming': False, 'probes': 0, 'hangups': 0, 'urcport': 'usbat'}

    def send(message):
        os.write(master, ('\r\n' + message + '\r\n').encode())

    def respond():
        pending = b''
        while not stop.is_set():
            if not select.select([master], [], [], 0.1)[0]:
                continue
            pending += os.read(master, 4096)
            while b'\r' in pending:
                raw, pending = pending.split(b'\r', 1)
                command = raw.decode('ascii', errors='replace').strip()
                if not command:
                    continue
                commands.append(command)
                answer = {
                    'AT+CGMI': 'Quectel', 'AT+CGMM': 'EC20F',
                    'AT+CGMR': 'EC20-test', 'AT+CGSN': '860000000000001',
                    'AT+CIMI': '460030000000001', 'AT+CPIN?': '+CPIN: READY',
                    'AT+CREG?': '+CREG: 2,1,"1234","123456"',
                    'AT+COPS?': '+COPS: 0,0,"TEST",7',
                    'AT+CSQ': '+CSQ: 20,99',
                    'AT+CSCA?': '+CSCA: "+8613334262200",145',
                }.get(command, '')
                if command == 'AT+QURCCFG="urcport"':
                    answer = '+QURCCFG: "urcport","' + state['urcport'] + '"'
                result = 'OK'
                if command == 'AT+QPCMV?':
                    state['probes'] += 1
                    if state['probes'] == 1:
                        result = 'ERROR'
                    else:
                        answer = '+QPCMV: 1,0'
                elif command == 'AT+CPCMREG?' or command.startswith('AT+CMGR='):
                    result = 'ERROR'
                elif command == 'AT+CLCC' and state['incoming']:
                    answer = '+CLCC: 1,1,4,0,0,"13800000000",129'
                elif command == 'AT+CHUP' or command.startswith('AT+CHLD=1'):
                    state['incoming'] = False
                    state['hangups'] += 1
                send((answer + '\r\n\r\n' if answer else '') + result)

    thread = threading.Thread(target=respond, daemon=True)
    thread.start()

    def cli(command):
        return run('docker', 'exec', name, 'asterisk', '-rx', command)

    def wait_for(predicate, seconds=40):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            try:
                if predicate():
                    return
            except subprocess.CalledProcessError:
                pass
            time.sleep(0.5)
        raise AssertionError('Timed out; recent AT commands: ' + repr(commands[-30:]))

    try:
        with tempfile.TemporaryDirectory(prefix='cellar-modem-qa-') as directory:
            script = pathlib.Path(directory) / 'start.sh'
            script.write_text(startup.read_text().replace('autodeletesms=yes', 'disablesms=yes\nautodeletesms=yes'))
            script.chmod(0o755)
            args = ['docker', 'run', '-d', '--name', name, '--network', 'none',
                    '-e', 'LAN_IP=127.0.0.1', '-e', 'AMI_SECRET=isolated-test-only',
                    '-v', str(script) + ':/usr/local/bin/start-asterisk:ro']
            for (_, slave), target in zip(descriptors, ('/dev/ec20-at', '/dev/ec20-audio')):
                device = os.stat(os.ttyname(slave)).st_rdev
                args += ['--device-cgroup-rule', f'c {os.major(device)}:{os.minor(device)} rwm',
                         '--mount', f'type=bind,src={os.ttyname(slave)},dst={target}']
            run(*args, image)
            wait_for(lambda: re.search(r'Voice\s+: Yes', cli('quectel show device state quectel0')))
            assert 2 <= state['probes'] <= 4, state
            for port, status in [('usbat', 'ok'), ('uart1', 'mismatch')]:
                state['urcport'] = port
                result = json.loads(run('docker', 'exec', name, 'curl', '-fsS',
                                        'http://127.0.0.1:8080/api/setup/device'))
                assert result.get('urcport') == port and result.get('urcstatus') == status, result
            state['urcport'] = 'usbat'
            run('docker', 'exec', name, 'curl', '-fsS', '-H', 'Content-Type: application/json',
                '-d', json.dumps({'admin': 'admin', 'password': 'qa-admin-password',
                                 'sip': '1001', 'sipPassword': 'qa-sip-password'}),
                'http://127.0.0.1:8080/api/setup')
            for attempt in range(3):
                previous = state['hangups']
                state['incoming'] = True
                send('RING')
                wait_for(lambda: state['hangups'] > previous)
                wait_for(lambda: re.search(r'Calls/Channels\s+: 0', cli('quectel show device state quectel0')), 8)
                assert '0 active channels' in cli('core show channels')
            print(json.dumps({'image': image, 'voice_probe_attempts': state['probes'],
                              'urc_api_checks': ['usbat=ok', 'uart1=mismatch'], 'offline_incoming_releases': 3, 'usb_devices': [], 'network': 'none'}))
    except Exception:
        print(run('docker', 'logs', '--tail', '100', name))
        raise
    finally:
        subprocess.run(['docker', 'rm', '-fv', name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        stop.set()
        thread.join(timeout=2)
        for pair in descriptors:
            for fd in pair:
                os.close(fd)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('image')
    parser.add_argument('--startup', type=pathlib.Path, required=True)
    args = parser.parse_args()
    verify(args.image, args.startup)
