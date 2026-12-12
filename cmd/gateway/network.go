package main

import (
	"encoding/json"
	"errors"
	"fmt"
	"net"
	"net/http"
	"os"
	"path/filepath"
	"regexp"
	"strings"
)

type networkConfig struct {
	Enabled          bool     `json:"enabled"`
	SignalingAddress string   `json:"signalingAddress"`
	MediaAddress     string   `json:"mediaAddress"`
	SignalingPort    int      `json:"signalingPort"`
	LocalNets        []string `json:"localNets"`
}

var dnsLabel = regexp.MustCompile(`^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?$`)
var dnsLetter = regexp.MustCompile(`[A-Za-z]`)

func validNetworkAddress(s string) bool {
	if ip := net.ParseIP(s); ip != nil {
		return ip.To4() != nil && !ip.IsUnspecified() && !ip.IsMulticast() && !ip.IsLoopback()
	}
	if len(s) > 253 || !strings.Contains(s, ".") {
		return false
	}
	if !dnsLetter.MatchString(s) {
		return false
	}
	for _, label := range strings.Split(s, ".") {
		if !dnsLabel.MatchString(label) {
			return false
		}
	}
	return true
}
func normalizeNetwork(c networkConfig, host string) (networkConfig, error) {
	c.SignalingAddress = strings.TrimSpace(c.SignalingAddress)
	c.MediaAddress = strings.TrimSpace(c.MediaAddress)
	if c.SignalingPort == 0 {
		c.SignalingPort = 5060
	}
	if c.SignalingPort < 1 || c.SignalingPort > 65535 {
		return c, errors.New("公网 SIP 端口需在 1–65535 之间")
	}
	for _, addr := range []string{c.SignalingAddress, c.MediaAddress} {
		if addr != "" && !validNetworkAddress(addr) {
			return c, errors.New("公网地址请填写 IPv4 或域名，不含协议、路径和端口")
		}
	}
	if len(c.LocalNets) > 32 {
		return c, errors.New("局域网网段最多填写 32 条")
	}
	nets := []string{}
	containsHost := false
	seen := map[string]bool{}
	for _, value := range c.LocalNets {
		_, n, err := net.ParseCIDR(strings.TrimSpace(value))
		if err != nil || n.IP.To4() == nil {
			return c, errors.New("局域网网段需使用 IPv4 CIDR 格式，例如 192.168.10.0/24")
		}
		ones, bits := n.Mask.Size()
		if bits != 32 || ones == 0 {
			return c, errors.New("局域网网段不能使用 0.0.0.0/0，这会阻止公网地址改写")
		}
		if n.Contains(net.ParseIP(host)) {
			containsHost = true
		}
		if !seen[n.String()] {
			nets = append(nets, n.String())
			seen[n.String()] = true
		}
	}
	c.LocalNets = nets
	if c.Enabled && (c.SignalingAddress == "" || c.MediaAddress == "" || !containsHost) {
		return c, errors.New("启用公网通话需填写信令地址、音频地址，以及包含本机 LAN_IP 的局域网网段")
	}
	return c, nil
}
func readNetwork(dir, host string) (networkConfig, error) {
	c := networkConfig{}
	b, err := os.ReadFile(filepath.Join(dir, "network.json"))
	if errors.Is(err, os.ErrNotExist) {
		return normalizeNetwork(c, host)
	}
	if err != nil {
		return c, err
	}
	if err = json.Unmarshal(b, &c); err != nil {
		return c, err
	}
	return normalizeNetwork(c, host)
}
func networkText(c networkConfig) string {
	if !c.Enabled {
		return "; Public calling disabled\n"
	}
	var s strings.Builder
	fmt.Fprintf(&s, "external_signaling_address=%s\nexternal_signaling_port=%d\nexternal_media_address=%s\n", c.SignalingAddress, c.SignalingPort, c.MediaAddress)
	for _, n := range c.LocalNets {
		fmt.Fprintf(&s, "local_net=%s\n", n)
	}
	return s.String()
}
func (a *app) networkSettings(w http.ResponseWriter, r *http.Request) {
	a.authMu.Lock()
	defer a.authMu.Unlock()
	c, err := readNetwork(a.config, a.host)
	if err != nil {
		fail(w, 500, "无法读取公网通话配置，请检查配置卷中的 network.json")
		return
	}
	if r.Method == http.MethodPut {
		if !decode(w, r, &c) {
			return
		}
		c, err = normalizeNetwork(c, a.host)
		if err != nil {
			fail(w, 400, err.Error())
			return
		}
		b, _ := json.MarshalIndent(c, "", "  ")
		if err = writeConfig(filepath.Join(a.config, "network.json"), b); err != nil {
			fail(w, 500, "无法保存公网通话配置")
			return
		}
		a.audit("公网通话配置已保存，重启容器后生效")
	}
	applied, err := os.ReadFile(env("ASTERISK_NETWORK_FILE", "/etc/asterisk/network.conf"))
	reply(w, 200, map[string]any{"config": c, "restartRequired": err != nil || string(applied) != networkText(c)})
}
