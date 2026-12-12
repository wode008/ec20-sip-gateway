package main

import (
	"bytes"
	"crypto/pbkdf2"
	"crypto/rand"
	"crypto/sha256"
	"crypto/subtle"
	"database/sql"
	"encoding/base64"
	"encoding/json"
	"encoding/xml"
	"errors"
	"fmt"
	"io"
	"log"
	"mime"
	"net"
	"net/http"
	"os"
	"path/filepath"
	"regexp"
	"strconv"
	"strings"
	"sync"
	"time"
	"unicode"
	"unicode/utf16"
	"unicode/utf8"

	_ "github.com/mattn/go-sqlite3"
)

const schema = `
CREATE TABLE IF NOT EXISTS settings (id INTEGER PRIMARY KEY CHECK(id=1), admin TEXT NOT NULL, hash TEXT NOT NULL, sip TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sms (id TEXT PRIMARY KEY, direction TEXT NOT NULL, number TEXT NOT NULL, body TEXT NOT NULL, status TEXT NOT NULL, created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS calls (id TEXT PRIMARY KEY, direction TEXT NOT NULL, number TEXT NOT NULL, status TEXT NOT NULL, seconds INTEGER NOT NULL, created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS logs (id INTEGER PRIMARY KEY, message TEXT NOT NULL, created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
`

type app struct {
	db           *sql.DB
	ami          ami
	config, host string
	mu           sync.Mutex
	sessions     map[string]time.Time
	provisions   map[string]sipProvision
	authMu       sync.Mutex
	attempts     int
	attemptUntil time.Time
	smsRetry     map[string]time.Time
}

type sipProvision struct {
	xml     []byte
	expires time.Time
	reads   int
}

const sipProvisionLifetime = 10 * time.Minute

var (
	userPattern   = regexp.MustCompile(`^[A-Za-z0-9_-]{1,32}$`)
	secretPattern = regexp.MustCompile(`^[A-Za-z0-9_+.@!-]{12,128}$`)
	numberPattern = regexp.MustCompile(`^\+?[0-9]{1,20}$`)
	senderPattern = regexp.MustCompile(`^[A-Za-z0-9+_.-]{1,32}$`)
)

func env(k, fallback string) string {
	if v := os.Getenv(k); v != "" {
		return v
	}
	return fallback
}

func main() {
	if len(os.Args) == 2 && os.Args[1] == "--render-network" {
		c, err := readNetwork(env("CONFIG_DIR", "/config"), os.Getenv("LAN_IP"))
		if err != nil {
			log.Fatal("Invalid persistent public network configuration: ", err)
		}
		fmt.Print(networkText(c))
		return
	}
	a := &app{ami: ami{env("AMI_ADDR", "127.0.0.1:5039"), os.Getenv("AMI_SECRET")}, config: env("CONFIG_DIR", "/config"), host: os.Getenv("LAN_IP"), sessions: map[string]time.Time{}}
	if ip := net.ParseIP(a.host); ip == nil || ip.To4() == nil || !(ip.IsPrivate() || ip.IsLoopback()) || !secretPattern.MatchString(a.ami.secret) {
		log.Fatal("LAN_IP must be a private IPv4 address; AMI_SECRET needs 12–128 valid characters")
	}
	var err error
	a.db, err = sql.Open("sqlite3", filepath.Join(env("DATA_DIR", "/data"), "gateway.sqlite")+"?_busy_timeout=5000&_journal_mode=WAL")
	if err != nil {
		log.Fatal(err)
	}
	a.db.SetMaxOpenConns(1)
	if _, err = a.db.Exec(schema); err != nil {
		log.Fatal(err)
	}
	go a.events()
	go a.deliverLoop()
	s := &http.Server{Addr: net.JoinHostPort(a.host, env("WEB_PORT", "8080")), Handler: a.routes(http.FileServer(http.Dir(env("WEB_DIR", "/web")))), ReadHeaderTimeout: 5 * time.Second, ReadTimeout: 10 * time.Second, WriteTimeout: 35 * time.Second, IdleTimeout: 60 * time.Second}
	log.Fatal(s.ListenAndServe())
}

func token() string          { return rand.Text() }
func equal(a, b string) bool { return subtle.ConstantTimeCompare([]byte(a), []byte(b)) == 1 }
func passwordHash(p, salt string) string {
	key, _ := pbkdf2.Key(sha256.New, p, []byte(salt), 600000, 32)
	return salt + ":" + base64.RawStdEncoding.EncodeToString(key)
}

func (a *app) audit(s string) {
	if _, err := a.db.Exec("INSERT INTO logs(message) VALUES(?)", s); err != nil {
		log.Print(err)
	}
}

func (a *app) setting() (string, string, string, error) {
	var u, h, s string
	err := a.db.QueryRow("SELECT admin,hash,sip FROM settings WHERE id=1").Scan(&u, &h, &s)
	return u, h, s, err
}

func (a *app) authorized(r *http.Request) bool {
	c, err := r.Cookie("ec20_session")
	if err != nil {
		return false
	}
	a.mu.Lock()
	defer a.mu.Unlock()
	return a.sessions[c.Value].After(time.Now())
}

func (a *app) session(w http.ResponseWriter) {
	id := token()
	a.mu.Lock()
	for k, v := range a.sessions {
		if time.Now().After(v) {
			delete(a.sessions, k)
		}
	}
	a.sessions[id] = time.Now().Add(12 * time.Hour)
	a.mu.Unlock()
	http.SetCookie(w, &http.Cookie{Name: "ec20_session", Value: id, Path: "/", HttpOnly: true, SameSite: http.SameSiteStrictMode, MaxAge: 43200})
}

func reply(w http.ResponseWriter, code int, v any) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(code)
	_ = json.NewEncoder(w).Encode(v)
}
func fail(w http.ResponseWriter, code int, msg string) { reply(w, code, frame{"error": msg}) }

func decode(w http.ResponseWriter, r *http.Request, out any) bool {
	media, _, _ := mime.ParseMediaType(r.Header.Get("Content-Type"))
	if media != "application/json" {
		fail(w, 415, "需要 JSON 请求")
		return false
	}
	d := json.NewDecoder(http.MaxBytesReader(w, r.Body, 8192))
	d.DisallowUnknownFields()
	if d.Decode(out) != nil || d.Decode(new(any)) != io.EOF {
		fail(w, 400, "请求格式错误")
		return false
	}
	return true
}

func (a *app) routes(web http.Handler) http.Handler {
	m := http.NewServeMux()
	m.Handle("/", web)
	m.HandleFunc("GET /api/bootstrap", func(w http.ResponseWriter, r *http.Request) {
		_, _, sip, err := a.setting()
		if err != nil && !errors.Is(err, sql.ErrNoRows) {
			fail(w, 500, "无法读取配置")
			return
		}
		ok := a.authorized(r)
		out := map[string]any{"configured": err == nil, "authenticated": ok, "host": a.host}
		if ok {
			out["sip"] = sip
			out["services"] = map[string]any{"webPort": env("WEB_PORT", "8080"), "sipPort": 5060, "rtpStart": 10000, "rtpEnd": 10049}
		}
		reply(w, 200, out)
	})
	m.HandleFunc("POST /api/login", a.login)
	m.HandleFunc("POST /api/setup", a.configure)
	m.HandleFunc("PUT /api/settings", a.protect(a.configure))
	m.HandleFunc("GET /api/network", a.protect(a.networkSettings))
	m.HandleFunc("PUT /api/network", a.protect(a.networkSettings))
	m.HandleFunc("POST /api/linphone-qr", a.protect(a.createLinphoneQR))
	m.HandleFunc("GET /api/linphone-provision/{token}", a.serveLinphoneProvision)
	m.HandleFunc("POST /api/logout", a.protect(func(w http.ResponseWriter, r *http.Request) {
		c, _ := r.Cookie("ec20_session")
		a.mu.Lock()
		delete(a.sessions, c.Value)
		a.mu.Unlock()
		http.SetCookie(w, &http.Cookie{Name: "ec20_session", Path: "/", MaxAge: -1, HttpOnly: true, SameSite: http.SameSiteStrictMode})
		reply(w, 200, frame{"status": "ok"})
	}))
	m.HandleFunc("GET /api/device", a.protect(a.device))
	m.HandleFunc("GET /api/setup/device", func(w http.ResponseWriter, r *http.Request) {
		_, _, _, err := a.setting()
		if err != nil && !errors.Is(err, sql.ErrNoRows) {
			fail(w, 500, "无法读取配置")
			return
		}
		if !errors.Is(err, sql.ErrNoRows) {
			fail(w, 403, "初始化已完成，请登录后检测设备")
			return
		}
		a.device(w, r)
	})
	m.HandleFunc("GET /api/sms", a.protect(a.records("SELECT id,direction,number,body,status,created FROM sms ORDER BY created DESC,rowid DESC LIMIT 200")))
	m.HandleFunc("GET /api/calls", a.protect(a.records("SELECT id,direction,number,status,seconds,created FROM calls ORDER BY created DESC LIMIT 200")))
	m.HandleFunc("GET /api/logs", a.protect(a.records("SELECT message,created FROM logs ORDER BY id DESC LIMIT 100")))
	m.HandleFunc("POST /api/sms", a.protect(func(w http.ResponseWriter, r *http.Request) {
		var in struct{ Number, Body string }
		if !decode(w, r, &in) {
			return
		}
		id, status, err := a.sendSMS(in.Number, in.Body)
		if err != nil {
			fail(w, 400, err.Error())
			return
		}
		if status == "failed" || status == "unknown" {
			reply(w, 502, frame{"id": id, "status": status, "error": "短信未确认提交，请查看记录"})
			return
		}
		reply(w, 202, frame{"id": id, "status": status})
	}))
	m.HandleFunc("GET /healthz", func(w http.ResponseWriter, r *http.Request) {
		if a.db.Ping() != nil {
			w.WriteHeader(503)
			return
		}
		w.WriteHeader(204)
	})
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("X-Content-Type-Options", "nosniff")
		w.Header().Set("X-Frame-Options", "DENY")
		w.Header().Set("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'")
		if strings.HasPrefix(r.URL.Path, "/api/") {
			w.Header().Set("Cache-Control", "no-store")
		}
		if r.Method != http.MethodGet && r.Method != http.MethodHead {
			if origin := r.Header.Get("Origin"); origin != "" && origin != "http://"+r.Host {
				fail(w, 403, "来源无效")
				return
			}
		}
		m.ServeHTTP(w, r)
	})
}

func (a *app) createLinphoneQR(w http.ResponseWriter, r *http.Request) {
	a.authMu.Lock()
	defer a.authMu.Unlock()
	_, _, sip, err := a.setting()
	if errors.Is(err, sql.ErrNoRows) || sip == "" {
		fail(w, 409, "请先配置 SIP 账号")
		return
	}
	if err != nil {
		fail(w, 500, "无法读取 SIP 配置")
		return
	}
	password, err := a.configuredSIPPassword(sip)
	if err != nil {
		fail(w, 500, "无法读取当前 SIP 配置，请重新应用 SIP 账号")
		return
	}
	id := token()
	now := time.Now()
	a.mu.Lock()
	if a.provisions == nil {
		a.provisions = map[string]sipProvision{}
	}
	for key, value := range a.provisions {
		if !value.expires.After(now) || value.reads >= 20 {
			delete(a.provisions, key)
		}
	}
	if len(a.provisions) >= 64 {
		a.mu.Unlock()
		fail(w, 429, "二维码生成次数过多，请稍后再试")
		return
	}
	provision := sipProvision{xml: linphoneProvisionXML(sip, password, a.host), expires: now.Add(sipProvisionLifetime)}
	a.provisions[id] = provision
	a.mu.Unlock()
	time.AfterFunc(sipProvisionLifetime, func() {
		a.mu.Lock()
		if current, ok := a.provisions[id]; ok && current.expires.Equal(provision.expires) {
			delete(a.provisions, id)
		}
		a.mu.Unlock()
	})
	url := fmt.Sprintf("http://%s:%s/api/linphone-provision/%s", a.host, env("WEB_PORT", "8080"), id)
	reply(w, http.StatusCreated, map[string]any{"url": url, "sip": sip, "expiresInSeconds": int(sipProvisionLifetime.Seconds())})
}

func (a *app) serveLinphoneProvision(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("token")
	now := time.Now()
	a.mu.Lock()
	provision, ok := a.provisions[id]
	if !ok || !provision.expires.After(now) || provision.reads >= 20 {
		delete(a.provisions, id)
		ok = false
	} else {
		provision.reads++
		a.provisions[id] = provision
	}
	a.mu.Unlock()
	if !ok {
		http.NotFound(w, r)
		return
	}
	w.Header().Set("Content-Type", "application/xml; charset=utf-8")
	w.Header().Set("Cache-Control", "no-store")
	w.Header().Set("Content-Disposition", "inline; filename=linphone-provisioning.xml")
	_, _ = w.Write(provision.xml)
}

func (a *app) configuredSIPPassword(username string) (string, error) {
	content, err := os.ReadFile(filepath.Join(a.config, "endpoint.conf"))
	if err != nil {
		return "", err
	}
	section := ""
	values := map[string]string{}
	for _, line := range strings.Split(string(content), "\n") {
		line = strings.TrimSpace(line)
		if strings.HasPrefix(line, "[") && strings.HasSuffix(line, "]") {
			section = strings.TrimSpace(line[1 : len(line)-1])
			continue
		}
		if section != "linphone-auth" || line == "" || strings.HasPrefix(line, ";") || strings.HasPrefix(line, "#") {
			continue
		}
		key, value, found := strings.Cut(line, "=")
		if found {
			values[strings.ToLower(strings.TrimSpace(key))] = strings.TrimSpace(value)
		}
	}
	if values["username"] != username || !secretPattern.MatchString(values["password"]) {
		return "", errors.New("SIP credentials do not match the active account")
	}
	return values["password"], nil
}

func linphoneProvisionXML(username, password, host string) []byte {
	escape := func(s string) string {
		var b bytes.Buffer
		_ = xml.EscapeText(&b, []byte(s))
		return b.String()
	}
	return []byte(fmt.Sprintf(`<?xml version="1.0" encoding="UTF-8"?>
<config xmlns="http://www.linphone.org/xsds/lpconfig.xsd" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xsi:schemaLocation="http://www.linphone.org/xsds/lpconfig.xsd lpconfig.xsd">
  <section name="sip"><entry name="default_proxy" overwrite="true">0</entry></section>
  <section name="auth_info_0">
    <entry name="username" overwrite="true">%s</entry>
    <entry name="userid" overwrite="true">%s</entry>
    <entry name="passwd" overwrite="true">%s</entry>
  </section>
  <section name="proxy_0">
    <entry name="reg_proxy" overwrite="true">sip:%s:5060;transport=udp</entry>
    <entry name="reg_identity" overwrite="true">sip:%s@%s</entry>
    <entry name="reg_expires" overwrite="true">3600</entry>
    <entry name="reg_sendregister" overwrite="true">1</entry>
    <entry name="publish" overwrite="true">0</entry>
  </section>
</config>`, escape(username), escape(username), escape(password), escape(host), escape(username), escape(host)))
}

func (a *app) protect(h http.HandlerFunc) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		if !a.authorized(r) {
			fail(w, 401, "请先登录")
			return
		}
		h(w, r)
	}
}

func (a *app) login(w http.ResponseWriter, r *http.Request) {
	var in struct{ Admin, Password string }
	if !decode(w, r, &in) {
		return
	}
	a.authMu.Lock()
	defer a.authMu.Unlock()
	if time.Now().After(a.attemptUntil) {
		a.attempts = 0
		a.attemptUntil = time.Now().Add(time.Minute)
	}
	if a.attempts >= 10 {
		fail(w, 429, "请稍后再试")
		return
	}
	a.attempts++
	u, h, _, err := a.setting()
	salt, _, _ := strings.Cut(h, ":")
	if err != nil || !equal(passwordHash(in.Password, salt), h) || !equal(in.Admin, u) {
		fail(w, 401, "账号或密码错误")
		return
	}
	a.attempts = 0
	a.session(w)
	reply(w, 200, frame{"status": "ok"})
}

func configText(user, password string) []byte {
	return []byte(fmt.Sprintf(`[%[1]s]
type=endpoint
transport=lan
context=linphone-call
message_context=linphone-message
disallow=all
allow=alaw,ulaw
direct_media=no
rtp_symmetric=yes
force_rport=yes
rewrite_contact=yes
auth=linphone-auth
aors=%[1]s

[linphone-auth]
type=auth
auth_type=userpass
username=%[1]s
password=%[2]s

[%[1]s]
type=aor
max_contacts=1
remove_existing=yes
qualify_frequency=30
`, user, password))
}

func writeConfig(path string, b []byte) error {
	f, err := os.CreateTemp(filepath.Dir(path), ".config-")
	if err != nil {
		return err
	}
	defer os.Remove(f.Name())
	if _, err = f.Write(b); err != nil {
		f.Close()
		return err
	}
	if err = f.Close(); err != nil {
		return err
	}
	return os.Rename(f.Name(), path)
}

func (a *app) configure(w http.ResponseWriter, r *http.Request) {
	var in struct{ Admin, Password, SIP, SIPPassword string }
	if !decode(w, r, &in) {
		return
	}
	a.authMu.Lock()
	defer a.authMu.Unlock()
	u, h, _, err := a.setting()
	first := errors.Is(err, sql.ErrNoRows)
	if err != nil && !first {
		fail(w, 500, "无法读取配置")
		return
	}
	if r.Method == http.MethodPost && !first {
		fail(w, 409, "已完成初始化")
		return
	}
	if first {
		if !userPattern.MatchString(in.Admin) || len(in.Password) < 12 || len(in.Password) > 128 {
			fail(w, 400, "管理员账号无效，密码需为 12–128 字节")
			return
		}
		u, h = in.Admin, passwordHash(in.Password, token())
	}
	if !userPattern.MatchString(in.SIP) || !secretPattern.MatchString(in.SIPPassword) ||
		strings.Contains("|lan|linphone-auth|global|system|", "|"+strings.ToLower(in.SIP)+"|") {
		fail(w, 400, "SIP 用户名或密码格式不正确")
		return
	}
	paths := []string{filepath.Join(a.config, "endpoint.conf"), filepath.Join(a.config, "routes.conf")}
	next := [][]byte{configText(in.SIP, in.SIPPassword), []byte("[globals]\nGATEWAY_SIP_USER=" + in.SIP + "\n")}
	prev := make([][]byte, len(paths))
	for i, path := range paths {
		prev[i], err = os.ReadFile(path)
		if err != nil && !errors.Is(err, os.ErrNotExist) {
			fail(w, 500, "无法读取 SIP 配置")
			return
		}
	}
	reload := func() error {
		for _, module := range []string{"res_pjsip.so", "pbx_config.so"} {
			if _, e := a.ami.action(frame{"Action": "Reload", "Module": module}, ""); e != nil {
				return e
			}
		}
		return nil
	}
	rollback := func() {
		for i, path := range paths {
			if err := writeConfig(path, prev[i]); err != nil {
				log.Print(err)
			}
		}
		_ = reload()
	}
	for i, path := range paths {
		if err = writeConfig(path, next[i]); err != nil {
			rollback()
			fail(w, 500, "无法写入 SIP 配置卷")
			return
		}
	}
	if err = reload(); err == nil {
		var rows []frame
		rows, err = a.ami.action(frame{"Action": "PJSIPShowEndpoint", "Endpoint": in.SIP}, "EndpointDetailComplete")
		if err == nil && len(rows) == 0 {
			err = errors.New("endpoint missing")
		}
	}
	if err != nil {
		rollback()
		a.audit("Asterisk 未应用 SIP 配置")
		fail(w, 502, "Asterisk 未应用配置，请检查服务状态")
		return
	}
	if _, err = a.db.Exec("INSERT OR REPLACE INTO settings(id,admin,hash,sip) VALUES(1,?,?,?)", u, h, in.SIP); err != nil {
		rollback()
		fail(w, 500, "无法保存配置")
		return
	}
	a.audit("SIP 账号配置已应用")
	if first {
		a.session(w)
	}
	reply(w, 200, frame{"sip": in.SIP, "host": a.host})
}

func (a *app) device(w http.ResponseWriter, r *http.Request) {
	rows, err := a.ami.action(frame{"Action": "QuectelShowDevices", "Device": "quectel0"}, "QuectelShowDevicesComplete")
	if err != nil {
		fail(w, 502, "Asterisk 或 EC20 驱动不可用")
		return
	}
	d := frame{}
	for _, f := range rows {
		if f["event"] != "QuectelDeviceEntry" {
			continue
		}
		for _, k := range []string{"model", "firmware", "state", "datastate", "datasetting", "audiosetting", "gsmregistrationstatus", "rssi", "providername", "mode", "voice", "sms", "callschannels"} {
			d[k] = f[k]
		}
		if f["imsistate"] != "" {
			d["sim"] = "已识别"
		}
	}
	d["urcstatus"] = "unavailable"
	if strings.EqualFold(d["state"], "Free") && d["callschannels"] == "0" {
		if port, err := a.ami.urcPort(); err == nil {
			d["urcport"] = port
			d["urcstatus"] = "mismatch"
			if port == "usbat" {
				d["urcstatus"] = "ok"
			}
		}
	} else if d["callschannels"] != "" && d["callschannels"] != "0" {
		d["urcstatus"] = "busy"
	}
	_, _, sip, _ := a.setting()
	if sip != "" {
		if registered, e := a.registered(sip); e == nil {
			d["registered"] = "no"
			if registered {
				d["registered"] = "yes"
			}
		}
	}
	reply(w, 200, d)
}

func (a *app) registered(sip string) (bool, error) {
	contacts, err := a.ami.action(frame{"Action": "PJSIPShowContacts"}, "ContactListComplete")
	if err != nil {
		if strings.Contains(err.Error(), "No Contacts found") {
			return false, nil
		}
		return false, err
	}
	for _, f := range contacts {
		if f["endpoint"] == sip || strings.HasPrefix(f["objectname"], sip+"/") {
			return true, nil
		}
	}
	return false, nil
}

func (a *app) records(q string) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		rows, err := a.db.Query(q)
		if err != nil {
			fail(w, 500, "无法读取记录")
			return
		}
		defer rows.Close()
		cols, _ := rows.Columns()
		out := []map[string]any{}
		for rows.Next() {
			v, p := make([]any, len(cols)), make([]any, len(cols))
			for i := range v {
				p[i] = &v[i]
			}
			if rows.Scan(p...) != nil {
				fail(w, 500, "无法读取记录")
				return
			}
			f := map[string]any{}
			for i, k := range cols {
				f[k] = v[i]
			}
			out = append(out, f)
		}
		if rows.Err() != nil {
			fail(w, 500, "无法读取记录")
			return
		}
		reply(w, 200, out)
	}
}

func validateSMS(number, body string) bool {
	return numberPattern.MatchString(number) && utf8.ValidString(body) && strings.TrimSpace(body) != "" &&
		len(utf16.Encode([]rune(body))) <= 70 && strings.IndexFunc(body, func(r rune) bool { return unicode.IsControl(r) && r != '\n' && r != '\r' && r != '\t' || r > 0xffff }) < 0
}

func (a *app) sendSMS(number, body string) (string, string, error) {
	if !validateSMS(number, body) {
		return "", "", fmt.Errorf("请输入有效号码和 1–70 个可编码字符")
	}
	id := token()
	if _, err := a.db.Exec("INSERT INTO sms(id,direction,number,body,status) VALUES(?,'out',?,?,'queued')", id, number, body); err != nil {
		return "", "", fmt.Errorf("无法保存短信")
	}
	message := strings.NewReplacer(`\`, `\\`, "\n", `\n`, "\r", `\r`, "\t", `\t`).Replace(body)
	_, err := a.ami.action(frame{"Action": "QuectelSendSMS", "Device": "quectel0", "Number": number, "Message": message, "Validity": "1440", "Report": "no", "Payload": id}, "")
	status := "queued"
	if err != nil {
		status = "unknown"
		if strings.HasPrefix(err.Error(), "AMI QuectelSendSMS:") {
			status = "failed"
		}
		_, _ = a.db.Exec("UPDATE sms SET status=? WHERE id=? AND status='queued'", status, id)
		a.audit("短信提交未确认：" + status)
	}
	return id, status, nil
}

func (a *app) events() {
	for {
		c, r, err := a.ami.connect("on")
		if err == nil {
			a.audit("Asterisk 事件连接已建立")
			for {
				// AMI sends no heartbeat by default; TCP keepalive detects a dead peer.
				c.SetDeadline(time.Time{})
				f, e := readFrame(r)
				if e != nil {
					break
				}
				a.event(f)
			}
			c.Close()
			a.audit("Asterisk 事件连接中断")
		}
		time.Sleep(3 * time.Second)
	}
}

func (a *app) event(f frame) {
	switch f["event"] {
	case "UserEvent":
		if f["userevent"] == "GatewayInboundSMS" {
			a.receiveSMS(f)
			return
		}
		if f["userevent"] != "GatewaySMS" {
			return
		}
		body, e2 := base64.StdEncoding.DecodeString(f["bodyb64"])
		if e2 != nil {
			a.audit("SIP 短信编码无效")
			return
		}
		if _, _, err := a.sendSMS(f["number"], string(body)); err != nil {
			a.audit("SIP 短信未提交：" + err.Error())
		}
	case "QuectelReport":
		if f["device"] != "quectel0" || f["type"] != "0" || f["payload"] == "" {
			return
		}
		status := "failed"
		if f["success"] == "1" {
			status = "submitted"
		}
		if _, err := a.db.Exec("UPDATE sms SET status=? WHERE id=? AND direction='out'", status, f["payload"]); err != nil {
			log.Print(err)
		}
	case "Cdr":
		dir, num := "out", f["destination"]
		switch f["destinationcontext"] {
		case "linphone-call":
		case "cellular-in":
			dir, num = "in", f["source"]
		default:
			return
		}
		if f["uniqueid"] == "" {
			return
		}
		sec, _ := strconv.Atoi(f["billableseconds"])
		if _, err := a.db.Exec("INSERT OR IGNORE INTO calls(id,direction,number,status,seconds,created) VALUES(?,?,?,?,?,?)", f["uniqueid"], dir, num, f["disposition"], sec, f["starttime"]); err != nil {
			log.Print(err)
		}
	}
}

func (a *app) receiveSMS(f frame) {
	if f["device"] != "quectel0" {
		return
	}
	body, bodyErr := base64.StdEncoding.DecodeString(f["bodyb64"])
	from, fromErr := base64.StdEncoding.DecodeString(f["fromb64"])
	carrier, carrierErr := base64.StdEncoding.DecodeString(f["carrierb64"])
	if bodyErr != nil || fromErr != nil || carrierErr != nil || !utf8.Valid(body) || !utf8.Valid(from) {
		a.audit("收到无法解码的蜂窝短信")
		return
	}
	received := time.Now()
	if ts, err := strconv.ParseInt(f["received"], 10, 64); err == nil && ts > 0 {
		received = time.Unix(ts, 0)
	}
	id := token()
	if len(carrier) > 0 {
		key, _ := json.Marshal([4]string{f["device"], string(from), string(carrier), string(body)})
		id = fmt.Sprintf("rx-%x", sha256.Sum256(key))
	}
	if _, err := a.db.Exec("INSERT OR IGNORE INTO sms(id,direction,number,body,status,created) VALUES(?,'in',?,?,'pending',?)",
		id, string(from), string(body), received.UTC().Format(time.DateTime)); err != nil {
		log.Print(err)
	}
}

// Use the domestic form for mainland mobile numbers in SIP conversation addresses.
func smsPeerNumber(number string) string {
	domestic := strings.TrimPrefix(number, "+86")
	if domestic == number {
		domestic = strings.TrimPrefix(number, "0086")
	}
	if len(domestic) == 11 && domestic[0] == '1' && domestic[1] >= '3' && domestic[1] <= '9' &&
		numberPattern.MatchString(domestic) {
		return domestic
	}
	return number
}

func (a *app) deliverLoop() {
	for {
		a.deliverPending()
		_, _ = a.db.Exec("UPDATE sms SET status='unknown' WHERE direction='out' AND status='queued' AND created < datetime('now','-15 minutes')")
		time.Sleep(5 * time.Second)
	}
}

func (a *app) deliverPending() {
	_, _, sip, err := a.setting()
	if err != nil {
		return
	}
	if registered, e := a.registered(sip); e != nil || !registered {
		return
	}
	rows, err := a.db.Query("SELECT id,number,body,created FROM sms WHERE direction='in' AND status='pending' ORDER BY created,rowid")
	if err != nil {
		return
	}
	var pending [][4]string
	for len(pending) < 25 && rows.Next() {
		var x [4]string
		if rows.Scan(&x[0], &x[1], &x[2], &x[3]) == nil && !time.Now().Before(a.smsRetry[x[0]]) {
			pending = append(pending, x)
		}
	}
	rows.Close()
	for _, x := range pending {
		from := smsPeerNumber(x[1])
		if !senderPattern.MatchString(from) {
			from = "sms"
		}
		received, err := time.Parse(time.DateTime, x[3])
		if err != nil {
			log.Printf("invalid inbound SMS timestamp for %s: %v", x[0], err)
			continue
		}
		body := "【EC20 收到于 " + received.In(time.FixedZone("北京时间", 8*3600)).Format(time.DateTime) + " 北京时间】\n" + x[2]
		if len(body) > 8192 || strings.ContainsRune(body, 0) {
			log.Printf("SMS %s exceeds the SIP forwarding limits; retained in the inbox", x[0])
			continue
		}
		err = a.ami.deliverSMS(frame{
			"Action": "MessageSend", "Destination": "pjsip:" + sip, "To": "sip:" + sip + "@" + a.host,
			"From": "sip:" + from + "@" + a.host, "Base64Body": base64.StdEncoding.EncodeToString([]byte(body)),
		})
		if err != nil {
			if a.smsRetry == nil {
				a.smsRetry = make(map[string]time.Time)
			}
			a.smsRetry[x[0]] = time.Now().Add(30 * time.Second)
			log.Printf("SMS %s awaiting delivery: %v", x[0], err)
			if !errors.Is(err, errSMSRejected) {
				return
			}
			continue
		}
		if _, err = a.db.Exec("UPDATE sms SET status='delivered' WHERE id=? AND status='pending'", x[0]); err != nil {
			log.Print(err)
			return
		}
		delete(a.smsRetry, x[0])
	}
}
