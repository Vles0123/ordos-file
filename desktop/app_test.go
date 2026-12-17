package main

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"sync/atomic"
	"testing"
)

func TestEndpointRules(t *testing.T) {
	for _, tc := range []struct {
		url        string
		lan, valid bool
	}{
		{"http://127.0.0.1:18738", false, true},
		{"http://[::1]:18738", false, true},
		{"http://localhost", false, true},
		{"http://192.168.20.8:9999", false, false},
		{"http://192.168.20.8:9999", true, true},
		{"https://company.example.test/", false, true},
		{"http://company.example.test", true, false},
		{"ftp://localhost", true, false},
		{"https://name:password@company.example.test", false, false},
		{"https://company.example.test/api", false, false},
		{"https://company.example.test/#token", false, false},
		{"https://company.example.test/?foo=1", false, false},
		{"", false, false},
	} {
		_, err := parseEndpoint(tc.url, tc.lan)
		if (err == nil) != tc.valid {
			t.Errorf("%s: %v", tc.url, err)
		}
	}
}
func localRequest(a *localApp, method, path, auth, origin, body, typ string) *httptest.ResponseRecorder {
	r := httptest.NewRequest(method, "http://"+a.host+path, strings.NewReader(body))
	if auth != "" {
		r.Header.Set("Authorization", "Bearer "+auth)
	}
	if origin != "" {
		r.Header.Set("Origin", origin)
	}
	if typ != "" {
		r.Header.Set("Content-Type", typ)
	}
	w := httptest.NewRecorder()
	a.ServeHTTP(w, r)
	return w
}
func TestLocalBoundary(t *testing.T) {
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	a := newApp("127.0.0.1:8765", workdir(t), false, cancel)
	asset := localRequest(a, "GET", "/", "", "", "", "")
	if asset.Code != 200 || strings.Contains(asset.Body.String(), a.secret) || !strings.Contains(asset.Header().Get("Content-Security-Policy"), "frame-ancestors 'none'") || asset.Header().Get("Cache-Control") != "no-store" {
		t.Fatal("unsafe bootstrap")
	}
	for _, x := range []struct {
		method, path, auth, origin, ctype string
		code                              int
	}{
		{"GET", "/local/state", "", "", "", 403},
		{"GET", "/local/state", a.secret, "https://other.example.test", "", 403},
		{"GET", "/local/state", a.secret, "http://" + a.host, "", 200},
		{"GET", "/local/quit", a.secret, "", "", 405},
		{"POST", "/local/quit", "invalid", "", "application/json", 403},
		{"POST", "/local/quit", a.secret, "null", "application/json", 403},
		{"POST", "/local/quit", a.secret, "", "text/plain", 415},
	} {
		w := localRequest(a, x.method, x.path, x.auth, x.origin, "{}", x.ctype)
		if w.Code != x.code || w.Header().Get("Access-Control-Allow-Origin") != "" || ctx.Err() != nil {
			t.Fatalf("%s %s status %d", x.method, x.path, w.Code)
		}
	}
	r := httptest.NewRequest("GET", "http://localhost:8765/", nil)
	w := httptest.NewRecorder()
	a.ServeHTTP(w, r)
	if w.Code != 403 {
		t.Fatal("unexpected Host accepted")
	}
	w = localRequest(a, "POST", "/local/quit", a.secret, "", "{}", "application/json")
	if w.Code != 200 || ctx.Err() == nil {
		t.Fatal("quit did not stop server")
	}
}

func TestLoginAuthorizationAndScope(t *testing.T) {
	base, f := folderFixture(t, 1<<20)
	write(t, filepath.Join(f.Path, "资料.txt"), []byte("sample"))
	const stateJSON = `{"user":{"id":"u","name":"小李","role":"sales"},"config":{"demo":true,"max_file_mb":1},"customers":[{"id":"c","name":"青禾"},{"id":"arc","name":"已归档","archived":true}],"opportunities":[{"id":"o"},{"id":"old","archived":true}],"projects":[{"id":"p","customer_id":"c","opportunity_id":"o","title":"冬储"},{"id":"p1","customer_id":"arc","opportunity_id":"o"},{"id":"p2","customer_id":"c","opportunity_id":"old"},{"id":"p3","customer_id":"c","opportunity_id":"o","archived":true}]}`
	var writes, logouts atomic.Int32
	s := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		if r.Method == "POST" && r.Header.Get("X-Nexus") != "1" {
			t.Error("missing write header")
		}
		if r.URL.Path == "/api/health" {
			fmt.Fprint(w, `{"ok":true,"app":"nexus","version":"1.3.0"}`)
			return
		}
		if r.URL.Path == "/api/login" {
			var v map[string]string
			if json.NewDecoder(r.Body).Decode(&v) != nil || v["username"] != "sales" || v["password"] != "demo-only" {
				t.Error("invalid credential payload")
			}
			http.SetCookie(w, &http.Cookie{Name: "nexus_research13_session", Value: "fixture", HttpOnly: true, Path: "/"})
			fmt.Fprint(w, `{"user":{"id":"u"}}`)
			return
		}
		if c, err := r.Cookie("nexus_research13_session"); err != nil || c.Value != "fixture" {
			t.Error("no session")
			w.WriteHeader(401)
			return
		}
		switch r.URL.Path {
		case "/api/state":
			fmt.Fprint(w, stateJSON)
		case "/api/logout":
			logouts.Add(1)
			fmt.Fprint(w, `{}`)
		case "/api/sync/status":
			fmt.Fprint(w, `{"exists":false}`)
		default:
			writes.Add(1)
			http.NotFound(w, r)
		}
	}))
	defer s.Close()
	ctx := t.Context()
	a := newApp("127.0.0.1:18765", filepath.Join(base, "device"), false, func() {})
	defer a.cleanup()
	if _, err := a.command(ctx, "preview", input{Path: f.Path, ProjectID: "p"}); err == nil {
		t.Fatal("preview before login")
	}
	login, err := a.command(ctx, "login", input{Endpoint: s.URL, Username: "sales", Password: "demo-only"})
	if err != nil {
		t.Fatal(err)
	}
	snap := login.(localState)
	if len(snap.Projects) != 1 || snap.Projects[0].Customer != "青禾" || snap.MaxFileMB != 1 || snap.User.ID != "u" || !snap.Demo {
		t.Fatalf("bad scope: %+v", snap)
	}
	b, _ := json.Marshal(snap)
	if bytes.Contains(b, []byte("demo-only")) || bytes.Contains(b, []byte("fixture")) {
		t.Fatal("credential in local response")
	}
	if _, err := a.command(ctx, "preview", input{Path: f.Path, ProjectID: "p2"}); err == nil {
		t.Fatal("archived scope")
	}
	response, err := a.command(ctx, "preview", input{Path: f.Path, ProjectID: "p"})
	if err != nil {
		t.Fatal(err)
	}
	p := response.(Preview)
	if p.Files != 1 || p.Token == "" || writes.Load() != 0 {
		t.Fatal("preview transferred content")
	}
	if _, err := a.command(ctx, "inspect", input{Token: "wrong"}); err == nil {
		t.Fatal("wrong preview accepted")
	}
	inspect, err := a.command(ctx, "inspect", input{Token: p.Token, Query: "资料", Page: 1})
	if err != nil || inspect.(scopeResult).Count != 1 || inspect.(scopeResult).Files[0].Path != "资料.txt" {
		t.Fatal("cannot inspect preview")
	}
	if _, err := os.Stat(a.storage); !os.IsNotExist(err) {
		t.Fatal("created journal before approval")
	}
	for _, bad := range []input{
		{Path: p.Path, ProjectID: "p", Token: p.Token},
		{Confirmed: true, Path: p.Path, ProjectID: "p", Token: "bad"},
		{Confirmed: true, Path: base, ProjectID: "p", Token: p.Token},
		{Confirmed: true, Path: p.Path, ProjectID: "p2", Token: p.Token},
		{Confirmed: true, Path: p.Path, ProjectID: "p", Token: p.Token, LimitKB: 1},
	} {
		if _, err := a.command(ctx, "start", bad); err == nil {
			t.Fatal("accepted unapproved change")
		}
	}
	approved := input{Confirmed: true, Path: p.Path, ProjectID: "p", Token: p.Token, LimitKB: 2048}
	if _, err := a.command(ctx, "start", approved); err != nil {
		t.Fatal(err)
	}
	if _, err := a.command(ctx, "inspect", input{Token: p.Token}); err == nil {
		t.Fatal("preview survived start")
	}
	if a.trayStatus() != 1 || a.pending != nil {
		t.Fatal("task did not start")
	}
	if _, err := a.command(ctx, "start", approved); err == nil {
		t.Fatal("reused grant")
	}
	if _, err := a.command(ctx, "pause", input{}); err != nil || a.trayStatus() != 2 {
		t.Fatal("pause failed")
	}
	a.trayToggle()
	if a.trayStatus() != 1 {
		t.Fatal("resume failed")
	}
	if _, err := a.command(ctx, "stop", input{}); err != nil || a.trayStatus() != 0 {
		t.Fatal("stop failed")
	}
	if _, err := a.command(ctx, "start", approved); err == nil {
		t.Fatal("grant survived stop")
	}
	if _, err := a.command(ctx, "logout", input{}); err != nil || logouts.Load() != 1 || a.client != nil || writes.Load() != 0 {
		t.Fatal("logout failed")
	}
}
func TestResumableWireProtocol(t *testing.T) {
	data := []byte("sample-中文")
	hash := digest(data)
	spec := UploadSpec{ProjectID: "p", SyncKey: "deskb11-id", Name: "样本.md", Size: int64(len(data)), SHA256: hash, LastVersionID: "v1"}
	var calls atomic.Int32
	s := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Header.Get("X-Nexus") != "1" {
			t.Error("missing write header")
		}
		switch calls.Add(1) {
		case 1:
			if r.URL.Query().Get("project_id") != "p" || r.URL.Query().Get("sync_key") != "deskb11-id" {
				t.Error("invalid status query")
			}
			fmt.Fprint(w, `{"exists":true,"version_id":"v1","version":1}`)
		case 2:
			var got UploadSpec
			if json.NewDecoder(r.Body).Decode(&got) != nil || got != spec {
				t.Error("invalid upload metadata")
			}
			fmt.Fprint(w, `{"id":"abc","offset":3,"complete":false}`)
		case 3:
			payload, _ := io.ReadAll(r.Body)
			if r.URL.RequestURI() != "/api/sync/abc/chunk?offset=3" || r.Header.Get("Content-Type") != "application/octet-stream" || !bytes.Equal(data[3:], payload) {
				t.Error("invalid chunk")
			}
			fmt.Fprintf(w, `{"id":"abc","offset":%d,"complete":false}`, len(data))
		case 4:
			if r.URL.Path != "/api/sync/abc/finish" || r.Header.Get("Content-Type") != "application/json" {
				t.Error("invalid finish")
			}
			fmt.Fprintf(w, `{"id":"doc","complete":true,"version_id":"v2","version":2,"sha256":"%s"}`, hash)
		default:
			t.Error("unexpected request")
		}
	}))
	defer s.Close()
	c := newClient(s.URL)
	ctx := t.Context()
	if head, err := c.Check(ctx, "p", "deskb11-id"); err != nil || head.VersionID != "v1" {
		t.Fatal(err)
	}
	b, err := c.Begin(ctx, spec)
	if err != nil || b.Offset != 3 {
		t.Fatal(err)
	}
	q, err := c.Chunk(ctx, b.ID, b.Offset, data[3:])
	if err != nil || q.Offset != int64(len(data)) {
		t.Fatal(err)
	}
	result, err := c.Finish(ctx, b.ID)
	if err != nil || !result.Complete || result.SHA256 != hash {
		t.Fatal(err)
	}
	if _, err := c.Finish(ctx, "bad/id"); err == nil {
		t.Fatal("invalid upload id")
	}
}

func TestEditionIsolation(t *testing.T) {
	base := workdir(t)
	oldHome := filepath.Join(base, "NexusDesk")
	t.Setenv("NEXUS_DESK_HOME", oldHome)
	t.Setenv("NEXUS_DESK_13_HOME", "")
	t.Setenv("HOME", base)
	t.Setenv("AppData", base)
	t.Setenv("XDG_CONFIG_HOME", base)
	dir, err := configurationDir()
	if err != nil || filepath.Base(dir) != "NexusDesk13" || !strings.HasPrefix(dir, base+string(os.PathSeparator)) {
		t.Fatal("B has not selected its own local settings directory")
	}
	t.Setenv("NEXUS_DESK_13_HOME", filepath.Join(base, "fixture-b"))
	if path, err := configurationDir(); err != nil || path != filepath.Join(base, "fixture-b") {
		t.Fatal("B override did not isolate the test directory")
	}
	if !restrictedDirectory("NexusDesk") || !restrictedDirectory("NexusDesk13") || !restrictedDirectory("NexusFiles") {
		t.Fatal("application directories must not be collected")
	}
	app := newApp("127.0.0.1:49241", dir, false, func() {})
	html := localRequest(app, "GET", "/", "", "", "", "").Body.String()
	if defaultEndpoint != "http://127.0.0.1:18738" || app.snapshot().Endpoint != defaultEndpoint ||
		!strings.Contains(html, `value="`+defaultEndpoint+`"`) || strings.Contains(html, "127.0.0.1:8731") {
		t.Fatal("wrong B default in the server, initial state or embedded page")
	}
	j, err := journalAt(dir, defaultEndpoint, "sales", "p-qinghe", filepath.Join(base, "synthetic"))
	if err != nil || !strings.HasPrefix(j.key("sample.csv"), "deskb11-") {
		t.Fatal("B index collision")
	}
	if _, err := os.Stat(oldHome); !os.IsNotExist(err) {
		t.Fatal("A settings directory was touched")
	}
}

func TestCheckEditionBeforeCredentials(t *testing.T) {
	for _, status := range []string{
		`{"ok":true,"app":"nexus","version":"1.0.0"}`,
		`{"ok":true,"app":"nexus","version":"1.10.0"}`,
		`{"ok":false,"app":"nexus","version":"1.3.0"}`,
		`{"ok":true,"app":"unrelated","version":"1.3.0"}`,
		"not json",
	} {
		var count atomic.Int32
		server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			count.Add(1)
			if r.URL.Path != "/api/health" || r.Method != http.MethodGet || r.Header.Get("Cookie") != "" ||
				r.Header.Get("User-Agent") != "NexusDesk13/1.3.0" || r.ContentLength > 0 {
				t.Error("unexpected request to an incompatible service")
			}
			fmt.Fprint(w, status)
		}))
		client := newClient(server.URL)
		_, err := client.Login(t.Context(), "sales", "synthetic-password")
		client.h.CloseIdleConnections()
		server.Close()
		if err == nil || count.Load() != 1 {
			t.Fatal("wrong edition accepted")
		}
	}
}
