#!/bin/sh
set -eu
case "${LAN_IP:-}" in ''|*[!0-9.]* ) echo "Set LAN_IP to the NAS IPv4 address" >&2; exit 1;; esac
case "${AMI_SECRET:-}" in ''|*[!a-zA-Z0-9_+.@!-]* ) echo "Invalid AMI_SECRET" >&2; exit 1;; esac
[ "${#AMI_SECRET}" -ge 12 ] && [ "${#AMI_SECRET}" -le 128 ] || exit 1
AMI_PORT="${AMI_PORT:-5039}"
case "$AMI_PORT" in ''|*[!0-9]*) echo "Invalid AMI_PORT" >&2; exit 1;; esac
[ "$AMI_PORT" -ge 1024 ] && [ "$AMI_PORT" -le 65535 ] || exit 1
umask 077
install -d /var/lib/asterisk/documentation
if [ -d /usr/share/asterisk/documentation ]; then
  cp -Rn /usr/share/asterisk/documentation/. /var/lib/asterisk/documentation/
fi
# Render validated persistent settings before starting Asterisk. Never source user input as shell.
/usr/local/bin/gateway --render-network > /etc/asterisk/network.conf.tmp
mv /etc/asterisk/network.conf.tmp /etc/asterisk/network.conf
cat > /etc/asterisk/pjsip.conf <<CONF
[global]
type=global
endpoint_identifier_order=username

[lan]
type=transport
protocol=udp
bind=${LAN_IP}:5060
#include "/etc/asterisk/network.conf"

#tryinclude "/config/endpoint.conf"
CONF
cat > /etc/asterisk/manager.conf <<CONF
[general]
enabled=yes
webenabled=no
bindaddr=127.0.0.1
port=${AMI_PORT}

[gateway]
secret=${AMI_SECRET}
deny=0.0.0.0/0.0.0.0
permit=127.0.0.1/255.255.255.255
read=call,cdr,user,system,reporting
write=call,system,config,reporting,message,command
CONF
cat > /etc/asterisk/quectel.conf <<CONF
[general]
interval=5
smsdb=/var/lib/asterisk/quectel.sqlite

[defaults]
context=cellular-in
callwaiting=no
resetquectel=no
autodeletesms=yes

[quectel0]
data=/dev/ec20-at
audio=/dev/ec20-audio
exten=s
CONF
exec /usr/sbin/asterisk -f -C /etc/asterisk/asterisk.conf
