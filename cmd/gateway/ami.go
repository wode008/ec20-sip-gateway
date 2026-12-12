package main

import (
	"bufio"
	"errors"
	"fmt"
	"net"
	"strconv"
	"strings"
	"time"
)

var errSMSRejected = errors.New("SIP MESSAGE rejected")

type frame map[string]string

func readFrame(r *bufio.Reader) (frame, error) {
	f := frame{}
	for i := 0; i < 256; i++ {
		raw, err := r.ReadSlice('\n')
		if err != nil {
			return nil, err
		}
		line := strings.TrimRight(string(raw), "\r\n")
		if line == "" {
			if len(f) > 0 {
				return f, nil
			}
			continue
		}
		if k, v, ok := strings.Cut(line, ": "); ok {
			f[strings.ToLower(k)] = v
		}
	}
	return nil, fmt.Errorf("AMI frame too large")
}

func writeFrame(c net.Conn, f frame) error {
	var b strings.Builder
	for k, v := range f {
		if strings.ContainsAny(k+v, "\r\n\x00") {
			return fmt.Errorf("invalid AMI field")
		}
		fmt.Fprintf(&b, "%s: %s\r\n", k, v)
	}
	b.WriteString("\r\n")
	_, err := c.Write([]byte(b.String()))
	return err
}

type ami struct{ address, secret string }

func (a ami) deliverSMS(f frame) error {
	c, r, err := a.connect("user")
	if err != nil {
		return err
	}
	defer c.Close()
	if err = c.SetDeadline(time.Now().Add(40 * time.Second)); err != nil {
		return err
	}
	id := token()
	f["ActionID"] = id
	f["Variable"] = "X-EC20-Delivery-ID=" + id
	if err = writeFrame(c, f); err != nil {
		return err
	}
	for {
		out, err := readFrame(r)
		if err != nil {
			return err
		}
		if out["actionid"] == id && out["response"] == "Error" {
			return fmt.Errorf("%w: %s", errSMSRejected, out["message"])
		}
		if out["event"] != "GatewaySMSDelivery" || out["deliveryid"] != id {
			continue
		}
		code, _ := strconv.Atoi(out["sipcode"])
		if code >= 200 && code < 300 {
			return nil
		}
		return fmt.Errorf("%w: status %d", errSMSRejected, code)
	}
}

func (a ami) connect(events string) (net.Conn, *bufio.Reader, error) {
	c, err := net.DialTimeout("tcp", a.address, 2*time.Second)
	if err != nil {
		return nil, nil, err
	}
	c.SetDeadline(time.Now().Add(4 * time.Second))
	r := bufio.NewReaderSize(c, 16384)
	if _, err = r.ReadSlice('\n'); err == nil {
		err = writeFrame(c, frame{"Action": "Login", "Username": "gateway", "Secret": a.secret, "Events": events})
	}
	if err == nil {
		var f frame
		f, err = readFrame(r)
		if err == nil && f["response"] != "Success" {
			err = fmt.Errorf("AMI authentication failed")
		}
	}
	if err != nil {
		c.Close()
		return nil, nil, err
	}
	return c, r, nil
}

func (a ami) action(f frame, complete string) ([]frame, error) {
	c, r, err := a.connect("off")
	if err != nil {
		return nil, err
	}
	defer c.Close()
	if err = writeFrame(c, f); err != nil {
		return nil, err
	}
	var list []frame
	for {
		out, err := readFrame(r)
		if err != nil {
			return nil, err
		}
		if out["response"] == "Error" {
			return nil, fmt.Errorf("AMI %s: %s", f["Action"], out["message"])
		}
		if complete == "" && out["response"] != "" || strings.EqualFold(out["event"], complete) && complete != "" {
			return list, nil
		}
		if out["event"] != "" {
			list = append(list, out)
		}
	}
}

// urcPort subscribes before queueing the read-only command so a fast modem
// response cannot arrive before the listener is ready.
func (a ami) urcPort() (string, error) {
	c, r, err := a.connect("call")
	if err != nil {
		return "", err
	}
	defer c.Close()
	err = writeFrame(c, frame{"Action": "Command", "Command": `quectel cmd quectel0 AT+QURCCFG=\"urcport\"`})
	if err != nil {
		return "", err
	}
	for {
		f, err := readFrame(r)
		if err != nil {
			return "", err
		}
		if f["response"] == "Error" {
			return "", fmt.Errorf("URC query rejected")
		}
		if f["event"] == "QuectelURCPort" && f["device"] == "quectel0" {
			port := f["message"]
			if port != "usbat" && port != "usbmodem" && port != "uart1" {
				return "", fmt.Errorf("unknown URC port")
			}
			return port, nil
		}
	}
}
