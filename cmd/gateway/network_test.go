package main

import (
	"encoding/json"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func publicNetwork() networkConfig {
	return networkConfig{Enabled: true, SignalingAddress: "sip.example.com", MediaAddress: "203.0.113.20", SignalingPort: 15060, LocalNets: []string{"192.168.1.0/24", "10.0.0.0/24"}}
}
func TestNetworkValidation(t *testing.T) {
	c, err := normalizeNetwork(publicNetwork(), "192.168.1.20")
	if err != nil {
		t.Fatal(err)
	}
	text := networkText(c)
	for _, line := range []string{"external_signaling_address=sip.example.com\n", "external_signaling_port=15060\n", "external_media_address=203.0.113.20\n", "local_net=192.168.1.0/24\n", "local_net=10.0.0.0/24\n"} {
		if !strings.Contains(text, line) {
			t.Fatal(text)
		}
	}
	cases := []struct {
		name   string
		change func(*networkConfig)
	}{
		{"injection", func(c *networkConfig) { c.MediaAddress = "1.2.3.4\nlocal_net=0.0.0.0/0" }},
		{"url", func(c *networkConfig) { c.SignalingAddress = "https://sip.example.com" }},
		{"address-port", func(c *networkConfig) { c.SignalingAddress = "example.com:5060" }},
		{"bad-ip", func(c *networkConfig) { c.MediaAddress = "999.999.999.999" }},
		{"ipv6", func(c *networkConfig) { c.MediaAddress = "::1" }},
		{"missing-media", func(c *networkConfig) { c.MediaAddress = "" }},
		{"port", func(c *networkConfig) { c.SignalingPort = 65536 }},
		{"negative-port", func(c *networkConfig) { c.SignalingPort = -1 }},
		{"all-nets", func(c *networkConfig) { c.LocalNets = []string{"0.0.0.0/0"} }},
		{"wrong-net", func(c *networkConfig) { c.LocalNets = []string{"192.168.2.0/24"} }},
		{"bad-net", func(c *networkConfig) { c.LocalNets = []string{"192.168.1.0"} }},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			c := publicNetwork()
			tc.change(&c)
			if _, err := normalizeNetwork(c, "192.168.1.20"); err == nil {
				t.Fatal("invalid config accepted")
			}
		})
	}
	c = publicNetwork()
	c.LocalNets = []string{"192.168.1.25/24", "192.168.1.0/24"}
	c.SignalingPort = 0
	c, err = normalizeNetwork(c, "192.168.1.20")
	if err != nil || len(c.LocalNets) != 1 || c.SignalingPort != 5060 {
		t.Fatal(c, err)
	}
}
func TestNetworkPersistenceAndPendingRestart(t *testing.T) {
	a := testApp(t, ami{})
	a.sessions["network"] = time.Now().Add(time.Hour)
	cookie := &http.Cookie{Name: "ec20_session", Value: "network"}
	runtimeFile := filepath.Join(t.TempDir(), "network.conf")
	t.Setenv("ASTERISK_NETWORK_FILE", runtimeFile)
	initial, err := readNetwork(a.config, a.host)
	if err != nil || initial.Enabled || strings.Contains(networkText(initial), "external_") {
		t.Fatal(initial, err)
	}
	os.WriteFile(runtimeFile, []byte(networkText(initial)), 0600)
	h := a.routes(http.NotFoundHandler())
	for _, method := range []string{"GET", "PUT"} {
		if w := request(h, method, "/api/network", "{}", nil); w.Code != 401 {
			t.Fatal(w.Code)
		}
	}
	c := publicNetwork()
	b, _ := json.Marshal(c)
	w := request(h, "PUT", "/api/network", string(b), cookie)
	if w.Code != 200 || !strings.Contains(w.Body.String(), `"restartRequired":true`) {
		t.Fatal(w.Code, w.Body.String())
	}
	saved, err := readNetwork(a.config, a.host)
	if err != nil || networkText(saved) != networkText(c) {
		t.Fatal(saved, err)
	}
	stat, _ := os.Stat(filepath.Join(a.config, "network.json"))
	if stat.Mode().Perm() != 0600 {
		t.Fatal(stat.Mode())
	}
	// Saving must not change the running transport or need a live AMI connection.
	applied, _ := os.ReadFile(runtimeFile)
	if string(applied) != networkText(initial) {
		t.Fatal("running configuration changed")
	}
	invalid := request(h, "PUT", "/api/network", `{"enabled":true,"mediaAddress":"bad\nvalue"}`, cookie)
	if invalid.Code != 400 {
		t.Fatal(invalid.Code)
	}
	saved, err = readNetwork(a.config, a.host)
	if err != nil || networkText(saved) != networkText(c) {
		t.Fatal("invalid save damaged previous settings")
	}
	// A new application instance reads the same volume after restart.
	restarted := &app{db: a.db, config: a.config, host: a.host, sessions: a.sessions}
	os.WriteFile(runtimeFile, []byte(networkText(saved)), 0600)
	w = request(restarted.routes(http.NotFoundHandler()), "GET", "/api/network", "", cookie)
	if w.Code != 200 || !strings.Contains(w.Body.String(), `"restartRequired":false`) {
		t.Fatal(w.Body.String())
	}
	c.Enabled = false
	b, _ = json.Marshal(c)
	w = request(h, "PUT", "/api/network", string(b), cookie)
	saved, err = readNetwork(a.config, a.host)
	if w.Code != 200 || err != nil || strings.Contains(networkText(saved), "external_") {
		t.Fatal(w.Body.String(), err)
	}
}
func TestCorruptNetworkConfigFailsClosed(t *testing.T) {
	dir := t.TempDir()
	os.WriteFile(filepath.Join(dir, "network.json"), []byte("not json"), 0600)
	if _, err := readNetwork(dir, "192.168.1.20"); err == nil {
		t.Fatal("corrupt settings silently ignored")
	}
}
