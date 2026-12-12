package main

import (
	"bufio"
	"database/sql"
	"encoding/base64"
	"encoding/json"
	"encoding/xml"
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"sync/atomic"
	"testing"
	"time"
)

func fakeAMI(t *testing.T, respond func(frame) []frame) ami {
	t.Helper()
	listener, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { listener.Close() })
	go func() {
		for {
			c, err := listener.Accept()
			if err != nil {
				return
			}
			func() {
				defer c.Close()
				c.SetDeadline(time.Now().Add(2 * time.Second))
				_, _ = c.Write([]byte("Asterisk Call Manager/11.0\r\n"))
				r := bufio.NewReader(c)
				login, err := readFrame(r)
				if err != nil || login["action"] != "Login" {
					return
				}
				_ = writeFrame(c, frame{"Response": "Success"})
				request, err := readFrame(r)
				if err != nil {
					return
				}
				for _, response := range respond(request) {
					_ = writeFrame(c, response)
				}
			}()
		}
	}()
	return ami{listener.Addr().String(), "test-secret-1234"}
}

func TestDeviceURCPortDetection(t *testing.T) {
	for _, tc := range []struct{ port, state, calls, want string }{
		{"usbat", "Free", "0", "ok"},
		{"uart1", "Free", "0", "mismatch"},
		{"usbmodem", "Free", "0", "mismatch"},
		{"unexpected", "Free", "0", "unavailable"},
		{"usbat", "Incoming", "1", "busy"},
		{"usbat", "Not connected", "0", "unavailable"},
	} {
		t.Run(tc.port+tc.state, func(t *testing.T) {
			var queries atomic.Int32
			manager := fakeAMI(t, func(f frame) []frame {
				if f["action"] == "Command" {
					queries.Add(1)
					if f["command"] != `quectel cmd quectel0 AT+QURCCFG=\"urcport\"` {
						t.Errorf("unexpected modem command: %q", f["command"])
					}
					return []frame{
						{"Response": "Follows", "Output": "AT command queued"},
						{"Event": "QuectelURCPort", "Device": "other", "Message": "uart1"},
						{"Event": "QuectelURCPort", "Device": "quectel0", "Message": tc.port},
					}
				}
				return []frame{
					{"Event": "QuectelDeviceEntry", "State": tc.state, "CallsChannels": tc.calls},
					{"Event": "QuectelShowDevicesComplete"},
				}
			})
			a := testApp(t, manager)
			w := httptest.NewRecorder()
			a.device(w, httptest.NewRequest("GET", "/api/device", nil))
			var result frame
			if err := json.Unmarshal(w.Body.Bytes(), &result); err != nil {
				t.Fatal(err)
			}
			if w.Code != 200 || result["urcstatus"] != tc.want {
				t.Fatalf("status %d, body %s", w.Code, w.Body.String())
			}
			wantQueries := int32(0)
			if tc.state == "Free" {
				wantQueries = 1
			}
			if queries.Load() != wantQueries {
				t.Fatal("queried modem while busy or disconnected")
			}
		})
	}
}

func TestURCPortQueryFailure(t *testing.T) {
	manager := fakeAMI(t, func(f frame) []frame {
		return []frame{{"Response": "Error", "Message": "Permission denied"}}
	})
	if _, err := manager.urcPort(); err == nil {
		t.Fatal("AMI rejection must not be reported as a successful detection")
	}
}

func testApp(t *testing.T, manager ami) *app {
	t.Helper()
	dir := t.TempDir()
	db, e := sql.Open("sqlite3", filepath.Join(dir, "test.sqlite"))
	if e != nil {
		t.Fatal(e)
	}
	t.Cleanup(func() { db.Close() })
	db.SetMaxOpenConns(1)
	if _, e = db.Exec(schema); e != nil {
		t.Fatal(e)
	}
	return &app{db: db, ami: manager, host: "192.168.1.20", config: dir, sessions: map[string]time.Time{}}
}

func request(h http.Handler, method, path, body string, cookie *http.Cookie) *httptest.ResponseRecorder {
	r := httptest.NewRequest(method, path, strings.NewReader(body))
	r.Header.Set("Content-Type", "application/json")
	if cookie != nil {
		r.AddCookie(cookie)
	}
	w := httptest.NewRecorder()
	h.ServeHTTP(w, r)
	return w
}

func TestSetupSessionAndRollback(t *testing.T) {
	var reject atomic.Bool
	manager := fakeAMI(t, func(f frame) []frame {
		switch f["action"] {
		case "Reload":
			return []frame{{"Response": "Success"}}
		case "PJSIPShowEndpoint":
			if !reject.Load() {
				return []frame{{"Response": "Success"}, {"Event": "EndpointDetail"}, {"Event": "EndpointDetailComplete"}}
			}
		}
		return []frame{{"Response": "Error", "Message": "Not found"}}
	})
	a := testApp(t, manager)
	h := a.routes(http.NotFoundHandler())
	if w := request(h, "GET", "/api/sms", "", nil); w.Code != 401 {
		t.Fatal(w.Code)
	}
	if w := request(h, "GET", "/api/setup/device", "", nil); w.Code == 403 {
		t.Fatal("device check should not require a deployment token")
	}
	setup := `{"admin":"admin","password":"admin-password-123","sip":"1001","sipPassword":"sip-password-123"}`
	w := request(h, "POST", "/api/setup", setup, nil)
	if w.Code != 200 {
		t.Fatalf("%d %s", w.Code, w.Body)
	}
	session := w.Result().Cookies()[0]
	if !session.HttpOnly || session.SameSite != http.SameSiteStrictMode {
		t.Fatal("unsafe cookie")
	}
	if w = request(h, "GET", "/api/sms", "", session); w.Code != 200 || strings.TrimSpace(w.Body.String()) != "[]" {
		t.Fatal(w.Code, w.Body)
	}
	if w = request(h, "POST", "/api/setup", setup, nil); w.Code != 409 {
		t.Fatal(w.Code)
	}
	if w = request(h, "GET", "/api/setup/device", "", nil); w.Code != 403 {
		t.Fatal("device setup endpoint remained open after initialization:", w.Code)
	}
	reject.Store(true)
	w = request(h, "PUT", "/api/settings", `{"sip":"1002","sipPassword":"other-password-123"}`, session)
	if w.Code != 502 {
		t.Fatal(w.Code, w.Body)
	}
	b, e := os.ReadFile(filepath.Join(a.config, "routes.conf"))
	if e != nil || !strings.Contains(string(b), "USER=1001") {
		t.Fatal(string(b), e)
	}
	w = request(h, "POST", "/api/login", `{"admin":"admin","password":"admin-password-123"}`, nil)
	if w.Code != 200 {
		t.Fatal(w.Code)
	}
	if w = request(h, "POST", "/api/logout", "", session); w.Code != 200 {
		t.Fatal(w.Code)
	}
	if w = request(h, "GET", "/api/sms", "", session); w.Code != 401 {
		t.Fatal(w.Code)
	}
}

func TestSMSRoutesAndOutcomes(t *testing.T) {
	requests := make(chan frame, 10)
	manager := fakeAMI(t, func(f frame) []frame {
		requests <- f
		if f["action"] == "PJSIPShowContacts" {
			return []frame{{"Response": "Success"}, {"Event": "ContactList", "ObjectName": "1001/contact"}, {"Event": "ContactListComplete"}}
		}
		if f["action"] == "MessageSend" {
			return []frame{{"Response": "Success"}, {"Event": "GatewaySMSDelivery", "DeliveryID": f["actionid"], "SIPCode": "202"}}
		}
		return []frame{{"Response": "Success"}}
	})
	a := testApp(t, manager)
	_, _ = a.db.Exec("INSERT INTO settings VALUES(1,'admin','hash','1001')")
	body := "你好,\r\nAction: Reload \\"
	a.event(frame{"event": "UserEvent", "userevent": "GatewaySMS", "number": "+8613800000000", "bodyb64": base64.StdEncoding.EncodeToString([]byte(body))})
	f := <-requests
	if f["action"] != "QuectelSendSMS" || f["number"] != "+8613800000000" || f["message"] != `你好,\r\nAction: Reload \\` {
		t.Fatalf("%#v", f)
	}
	a.event(frame{"event": "QuectelReport", "device": "quectel0", "type": "0", "success": "1", "payload": f["payload"]})
	a.event(frame{"event": "UserEvent", "userevent": "GatewayInboundSMS", "device": "quectel0", "fromb64": "MTAwODY=",
		"bodyb64": base64.StdEncoding.EncodeToString([]byte(body)), "received": "1767225600"})
	a.deliverPending()
	if (<-requests)["action"] != "PJSIPShowContacts" {
		t.Fatal("missing contact lookup")
	}
	f = <-requests
	if f["action"] != "MessageSend" || f["destination"] != "pjsip:1001" || f["from"] != "sip:10086@192.168.1.20" ||
		f["base64body"] != base64.StdEncoding.EncodeToString([]byte("【EC20 收到于 2026-01-01 08:00:00 北京时间】\n"+body)) {
		t.Fatal(f)
	}
	for direction, want := range map[string]string{"in": "delivered", "out": "submitted"} {
		var status string
		if e := a.db.QueryRow("SELECT status FROM sms WHERE direction=?", direction).Scan(&status); e != nil || status != want {
			t.Fatal(direction, status, e)
		}
	}
	if _, _, e := a.sendSMS("12\r\nAction: Reload", "x"); e == nil {
		t.Fatal("accepted invalid number")
	}
	if _, _, e := a.sendSMS("10086", strings.Repeat("中", 71)); e == nil {
		t.Fatal("accepted multipart body")
	}
}

func TestOfflineSMSReplayRequiresMatchingReceiptAndKeepsFirstTimestamp(t *testing.T) {
	var online, confirm atomic.Bool
	var attempts atomic.Int32
	manager := fakeAMI(t, func(f frame) []frame {
		switch f["action"] {
		case "PJSIPShowContacts":
			if online.Load() {
				return []frame{{"Event": "ContactList", "Endpoint": "1001"}, {"Event": "ContactListComplete"}}
			}
			return []frame{{"Event": "ContactListComplete"}}
		case "MessageSend":
			if f["from"] != "sip:13800000000@192.168.1.20" {
				t.Errorf("unexpected SMS conversation sender: %q", f["from"])
			}
			attempts.Add(1)
			ack := frame{"Response": "Success", "ActionID": f["actionid"]}
			if !confirm.Load() {
				return []frame{ack, {"Event": "GatewaySMSDelivery", "DeliveryID": "different", "SIPCode": "200"}}
			}
			return []frame{{"Event": "GatewaySMSDelivery", "DeliveryID": f["actionid"], "SIPCode": "200"}, ack}
		default:
			return []frame{{"Response": "Error"}}
		}
	})
	a := testApp(t, manager)
	if _, err := a.db.Exec("INSERT INTO settings VALUES(1,'admin','hash','1001')"); err != nil {
		t.Fatal(err)
	}
	f := frame{"event": "UserEvent", "userevent": "GatewayInboundSMS", "device": "quectel0",
		"fromb64": base64.StdEncoding.EncodeToString([]byte("+8613800000000")), "bodyb64": "aGk=", "carrierb64": "dGltZTE=", "received": "1767225600"}
	a.event(f)
	f["received"] = "1767225700"
	a.event(f)
	a.deliverPending()
	if attempts.Load() != 0 {
		t.Fatal("sent while offline")
	}
	online.Store(true)
	a.deliverPending()
	var id, status, created string
	if err := a.db.QueryRow("SELECT id,status,created FROM sms").Scan(&id, &status, &created); err != nil || status != "pending" || created != "2026-01-01 00:00:00" {
		t.Fatal(status, created, err)
	}
	delete(a.smsRetry, id)
	confirm.Store(true)
	a.deliverPending()
	a.event(f)
	a.deliverPending()
	if err := a.db.QueryRow("SELECT status FROM sms WHERE id=?", id).Scan(&status); err != nil || status != "delivered" || attempts.Load() != 2 {
		t.Fatal(status, attempts.Load(), err)
	}
	f["carrierb64"] = "dGltZTI="
	a.event(f)
	var count int
	if err := a.db.QueryRow("SELECT count(*) FROM sms").Scan(&count); err != nil || count != 2 {
		t.Fatal(count, err)
	}
}

func TestCallRecordDeduplication(t *testing.T) {
	a := testApp(t, ami{})
	f := frame{"event": "Cdr", "destinationcontext": "cellular-in", "source": "13800000000", "uniqueid": "test.1", "disposition": "ANSWERED", "billableseconds": "25", "starttime": "2026-11-09 01:02:03"}
	a.event(f)
	a.event(f)
	var count int
	if e := a.db.QueryRow("SELECT COUNT(*) FROM calls WHERE direction='in' AND seconds=25").Scan(&count); e != nil || count != 1 {
		t.Fatal(count, e)
	}
}

func TestDialplanUsesSharedLockAndLiveDriverReadiness(t *testing.T) {
	content, err := os.ReadFile(filepath.Join("..", "..", "deploy", "asterisk", "extensions.conf"))
	if err != nil {
		t.Fatal(err)
	}
	text := string(content)
	start := strings.Index(text, "[linphone-call]")
	end := strings.Index(text[start+1:], "\n[")
	if start < 0 || end < 0 {
		t.Fatal("missing linphone-call context")
	}
	context := text[start : start+1+end]
	lock := strings.Index(context, "TRYLOCK(ec20-call)")
	dial := strings.Index(context, "Dial(Quectel/quectel0/${NUMBER},60,I)")
	if lock < 0 || dial <= lock || !strings.Contains(context[lock:dial], "?dial:busy") ||
		strings.Contains(context, "DEVICE_STATE(") || !strings.Contains(context, "n(busy),Busy(1)") {
		t.Fatalf("outbound calls must acquire the shared lock and let the driver check readiness with a bounded Dial timeout:\n%s", context)
	}
}

func TestCDREventsRemainWritableAfterMultideviceRollback(t *testing.T) {
	a := testApp(t, ami{})
	if _, err := a.db.Exec("ALTER TABLE calls ADD COLUMN line TEXT NOT NULL DEFAULT 'quectel0'"); err != nil {
		t.Fatal(err)
	}
	for _, f := range []frame{
		{"event": "Cdr", "destinationcontext": "cellular-in", "source": "13800000000", "uniqueid": "incoming-cancel", "disposition": "NO ANSWER", "billableseconds": "0", "starttime": "2026-11-19 09:03:59"},
		{"event": "Cdr", "destinationcontext": "linphone-call", "destination": "10086", "uniqueid": "outgoing-ended", "disposition": "ANSWERED", "billableseconds": "12", "starttime": "2026-11-19 09:04:59"},
	} {
		a.event(f)
		a.event(f)
		var direction, number, status, line string
		var seconds int
		err := a.db.QueryRow("SELECT direction,number,status,seconds,line FROM calls WHERE id=?", f["uniqueid"]).Scan(&direction, &number, &status, &seconds, &line)
		if err != nil {
			t.Fatal("CDR must still be saved with the additional line column:", err)
		}
		wantDirection, wantNumber, wantSeconds := "out", f["destination"], 12
		if f["destinationcontext"] == "cellular-in" {
			wantDirection, wantNumber, wantSeconds = "in", f["source"], 0
		}
		if direction != wantDirection || number != wantNumber || status != f["disposition"] || seconds != wantSeconds || line != "quectel0" {
			t.Fatalf("unexpected CDR: %s %s %s %d %s", direction, number, status, seconds, line)
		}
	}
	var count int
	if err := a.db.QueryRow("SELECT count(*) FROM calls").Scan(&count); err != nil || count != 2 {
		t.Fatal("duplicate CDRs must be ignored", count, err)
	}
}

func TestDialplanUsesPhoneNumbersForCallIdentity(t *testing.T) {
	content, err := os.ReadFile(filepath.Join("..", "..", "deploy", "asterisk", "extensions.conf"))
	if err != nil {
		t.Fatal(err)
	}
	dialplan := string(content)
	if !strings.Contains(dialplan, "Set(CONNECTEDLINE(num,i)=${NUMBER})\n same => n,Dial(Quectel/quectel0/${NUMBER},60,I)") {
		t.Fatal("outgoing call must preserve the dialed number as the connected identity")
	}
	if !strings.Contains(dialplan, "Set(CALLERID(name)=${CALLERID(num)})\n same => n,Dial(PJSIP/${GATEWAY_SIP_USER},30)") {
		t.Fatal("incoming call must present the caller number in place of the device name")
	}
}

func TestQuectelDriverPatchFailsClosedUntilCLCCConfirmsIdle(t *testing.T) {
	patch, err := os.ReadFile(filepath.Join("..", "..", "deploy", "asterisk", "patch_quectel.py"))
	if err != nil {
		t.Fatal(err)
	}
	patchText := string(patch)
	if strings.Count(patchText, "PVT_STATE(pvt, chan_count[CALL_STATE_INCOMING]) ||") != 2 {
		t.Fatal("incoming calls must use both the short monitor wait and the call-list poll")
	}
	for _, required := range []string{
		"pvt->clcc_pending = 1",
		"pvt->residual_call = pvt->clcc_seen",
		"pvt->clcc_pending = 0",
		"pvt->clcc_seen = 1",
		"pvt->initialized = 1",
		"!pvt->initialized",
		"request_clcc(pvt)",
		"pvt->clcc_pending)",
		"if (cmd->cmd == CMD_AT_CLCC)",
		"if (!pvt->clcc_seen &&",
		"task->cmds[0].cmd == CMD_AT_CHUP || task->cmds[0].cmd == CMD_AT_CHLD_1x",
		"task->cpvt != &pvt->sys_chan && !task->cpvt->channel",
		"PVT_STATE(pvt, chansno) == 1",
		"pvt->dialing = 0;",
		"change_channel_state(finished_call, CALL_STATE_RELEASED, 0)",
		"!cpvt && dir == CALL_DIR_OUTGOING",
		"pvt->last_dialed_cpvt->channel",
		"pvt->last_dialed_cpvt->state == CALL_STATE_INIT",
		"cpvt->call_idx = call_idx",
		"pvt->initialized && (pvt->dialing ||",
		"PVT_STATE(pvt, chan_count[CALL_STATE_ACTIVE]) ||",
		"(!pvt->has_voice && pvt->voice_retry_attempts < 3)) ? 1000 : pvt->timeout",
		"if (!pvt->clcc_seen && PVT_STATE(pvt, chansno) == 1",
		"if (pvt->clcc_missing_once)",
		"finished_call = AST_LIST_FIRST(&pvt->chans)",
		"pvt->clcc_missing_once = !finished_call",
		"pvt->clcc_missing_once = 0",
		"at_enqueue_clcc(&pvt->sys_chan)",
		"if (at_queue_timeout(pvt) > 0)",
	} {
		if !strings.Contains(patchText, required) {
			t.Fatalf("driver patch is missing modem-call guard behavior %q", required)
		}
	}
}

func TestLinphoneQRRequiresLoginAndServesShortLivedProvisioning(t *testing.T) {
	a := testApp(t, ami{})
	if _, err := a.db.Exec("INSERT INTO settings VALUES(1,'admin','hash','1002')"); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(a.config, "endpoint.conf"), configText("1002", "sip-password-123"), 0600); err != nil {
		t.Fatal(err)
	}
	a.sessions["authorized-session"] = time.Now().Add(time.Hour)
	h := a.routes(http.NotFoundHandler())
	if w := request(h, "POST", "/api/linphone-qr", "", nil); w.Code != http.StatusUnauthorized {
		t.Fatal("QR creation must require an admin login:", w.Code)
	}
	cookie := &http.Cookie{Name: "ec20_session", Value: "authorized-session"}
	w := request(h, "POST", "/api/linphone-qr", "", cookie)
	if w.Code != http.StatusCreated {
		t.Fatalf("%d %s", w.Code, w.Body)
	}
	var response struct {
		URL              string `json:"url"`
		SIP              string `json:"sip"`
		ExpiresInSeconds int    `json:"expiresInSeconds"`
	}
	if err := json.Unmarshal(w.Body.Bytes(), &response); err != nil {
		t.Fatal(err)
	}
	if response.SIP != "1002" || response.ExpiresInSeconds != int(sipProvisionLifetime.Seconds()) || strings.Contains(w.Body.String(), "sip-password-123") {
		t.Fatalf("unexpected QR response: %s", w.Body)
	}
	parts := strings.Split(response.URL, "/")
	if len(parts) == 0 {
		t.Fatal("missing provisioning token")
	}
	provisionURL := parts[len(parts)-1]
	w = request(h, "GET", "/api/linphone-provision/"+provisionURL, "", nil)
	if w.Code != http.StatusOK || w.Header().Get("Content-Type") != "application/xml; charset=utf-8" || w.Header().Get("Cache-Control") != "no-store" {
		t.Fatalf("%d %s headers=%v", w.Code, w.Body, w.Header())
	}
	for _, want := range []string{"sip:1002@192.168.1.20", "sip:192.168.1.20:5060;transport=udp", "sip-password-123"} {
		if !strings.Contains(w.Body.String(), want) {
			t.Fatalf("provisioning XML missing %q", want)
		}
	}
	decoder := xml.NewDecoder(strings.NewReader(w.Body.String()))
	for {
		if _, err := decoder.Token(); err == io.EOF {
			break
		} else if err != nil {
			t.Fatal("invalid provisioning XML:", err)
		}
	}
	a.mu.Lock()
	provision := a.provisions[provisionURL]
	provision.expires = time.Now().Add(-time.Second)
	a.provisions[provisionURL] = provision
	a.mu.Unlock()
	if w = request(h, "GET", "/api/linphone-provision/"+provisionURL, "", nil); w.Code != http.StatusNotFound {
		t.Fatal("expired QR token remained usable:", w.Code)
	}
}

func TestSMSPeerNumber(t *testing.T) {
	for input, want := range map[string]string{
		"+8613800000000":  "13800000000",
		"008613800000000": "13800000000",
		"13800000000":     "13800000000",
		"+861012345678":   "+861012345678",
		"+12025550123":    "+12025550123",
		"10086":           "10086",
		"Example-86":      "Example-86",
	} {
		if got := smsPeerNumber(input); got != want {
			t.Errorf("smsPeerNumber(%q) = %q, want %q", input, got, want)
		}
	}
}

func TestBootstrapServicePorts(t *testing.T) {
	a := testApp(t, ami{})
	a.sessions["service-info"] = time.Now().Add(time.Hour)
	h := a.routes(http.NotFoundHandler())
	for _, port := range []string{"", "9080"} {
		t.Setenv("WEB_PORT", port)
		public := request(h, "GET", "/api/bootstrap", "", nil)
		if strings.Contains(public.Body.String(), `"services"`) {
			t.Fatal("service details exposed before login")
		}
		w := request(h, "GET", "/api/bootstrap", "", &http.Cookie{Name: "ec20_session", Value: "service-info"})
		var body struct {
			Services struct {
				WebPort                   string
				SipPort, RtpStart, RtpEnd int
			}
		}
		if err := json.Unmarshal(w.Body.Bytes(), &body); err != nil {
			t.Fatal(err)
		}
		want := port
		if want == "" {
			want = "8080"
		}
		if body.Services.WebPort != want || body.Services.SipPort != 5060 || body.Services.RtpStart != 10000 || body.Services.RtpEnd != 10049 {
			t.Fatalf("unexpected service listeners: %s", w.Body.String())
		}
	}
}
