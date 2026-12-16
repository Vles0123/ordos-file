package main

import (
	"bytes"
	"context"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"
)

type mockRemote struct {
	mu           sync.Mutex
	head         RemoteFile
	spec         UploadSpec
	partial      []byte
	received     []int64
	begins       int
	checkErr     error
	failTransfer bool
	hold         bool
	started      chan struct{}
}

func (m *mockRemote) Check(ctx context.Context, p, k string) (RemoteFile, error) {
	m.mu.Lock()
	defer m.mu.Unlock()
	if m.checkErr != nil {
		return RemoteFile{}, m.checkErr
	}
	if k == "deskb11-idle" {
		return RemoteFile{}, nil
	}
	return m.head, nil
}
func (m *mockRemote) Begin(ctx context.Context, s UploadSpec) (RemoteFile, error) {
	m.mu.Lock()
	defer m.mu.Unlock()
	if s.LastVersionID != m.head.VersionID {
		return RemoteFile{}, &RemoteError{409, "版本冲突"}
	}
	if m.spec != s {
		m.partial = nil
	}
	m.spec = s
	m.begins++
	return RemoteFile{ID: "upload", Offset: int64(len(m.partial))}, nil
}
func (m *mockRemote) Chunk(ctx context.Context, id string, off int64, b []byte) (RemoteFile, error) {
	m.mu.Lock()
	if m.hold {
		m.hold = false
		close(m.started)
		m.mu.Unlock()
		<-ctx.Done()
		return RemoteFile{}, ctx.Err()
	}
	defer m.mu.Unlock()
	if off != int64(len(m.partial)) {
		return RemoteFile{}, errors.New("wrong offset")
	}
	m.received = append(m.received, off)
	m.partial = append(m.partial, b...)
	if m.failTransfer {
		m.failTransfer = false
		return RemoteFile{}, &RemoteError{0, "连接中断"}
	}
	return RemoteFile{ID: id, Offset: int64(len(m.partial))}, nil
}
func (m *mockRemote) Finish(ctx context.Context, id string) (RemoteFile, error) {
	m.mu.Lock()
	defer m.mu.Unlock()
	if m.spec.Size != int64(len(m.partial)) || m.spec.SHA256 != digest(m.partial) {
		return RemoteFile{}, errors.New("incorrect data")
	}
	if m.spec.LastVersionID != m.head.VersionID {
		return RemoteFile{}, &RemoteError{409, "版本冲突"}
	}
	m.update(m.partial)
	m.partial = nil
	return m.head, nil
}
func (m *mockRemote) update(b []byte) {
	v := m.head.Version + 1
	m.head = RemoteFile{ID: "doc", Exists: true, Version: v, VersionID: fmt.Sprintf("v%d", v), SHA256: digest(b), Complete: true}
}
func engineFixture(t *testing.T, b []byte) (*Engine, *mockRemote, string) {
	t.Helper()
	base, f := folderFixture(t, 5<<20)
	j, err := journalAt(filepath.Join(base, "storage"), "http://localhost:18736", "u", "p", f.Path)
	if err != nil {
		t.Fatal(err)
	}
	path := filepath.Join(f.Path, "资料.txt")
	write(t, path, b)
	m := &mockRemote{}
	e := newEngine(Project{ID: "p"}, f, j, m, 0)
	e.interval = 5 * time.Millisecond
	e.settle = 0
	return e, m, path
}
func observe(t *testing.T, e *Engine) []string {
	t.Helper()
	entries, p, err := e.folder.scan(t.Context())
	if err != nil {
		t.Fatal(err)
	}
	return e.observe(entries, p)
}
func syncItem(t *testing.T, e *Engine) string {
	t.Helper()
	observe(t, e)
	q := observe(t, e)
	if len(q) != 1 {
		t.Fatalf("queue=%v", q)
	}
	if err := e.syncOne(t.Context(), q[0]); err != nil {
		t.Fatal(err)
	}
	return q[0]
}
func TestStabilityDedupAndConflicts(t *testing.T) {
	e, m, path := engineFixture(t, []byte("v1"))
	e.settle = time.Minute
	if len(observe(t, e)) != 0 || len(observe(t, e)) != 0 {
		t.Fatal("unstable file in queue")
	}
	write(t, path, []byte("version-one"))
	if len(observe(t, e)) != 0 {
		t.Fatal("active file queued")
	}
	e.settle = 0
	id := syncItem(t, e)
	if m.head.Version != 1 || m.begins != 1 || e.report().Synced != 1 {
		t.Fatal("missing version 1")
	}
	e2 := newEngine(e.project, e.folder, e.journal, m, 0)
	e2.settle = 0
	syncItem(t, e2)
	if m.begins != 1 || e2.report().Synced != 1 {
		t.Fatal("duplicate transfer on relaunch")
	}
	write(t, path, []byte("version-two-longer"))
	syncItem(t, e)
	if m.head.Version != 2 || m.begins != 2 {
		t.Fatal("missing version 2")
	}
	m.update([]byte("someone else's v3"))
	write(t, path, []byte("version-four"))
	syncItem(t, e)
	if m.head.Version != 3 || e.report().Listing[0].State != "conflict" || e.report().Issues != 1 {
		t.Fatal("conflict missed")
	}
	if e.retry(id, false) == nil || e.retry(id, true) != nil {
		t.Fatal("conflict requires confirmation")
	}
	// A new remote revision after confirmation invalidates that confirmation.
	m.update([]byte("someone else's v4"))
	syncItem(t, e)
	if m.head.Version != 4 || e.report().Listing[0].State != "conflict" {
		t.Fatal("accepted stale consent")
	}
	if err := e.retry(id, true); err != nil {
		t.Fatal(err)
	}
	syncItem(t, e)
	if m.head.Version != 5 || m.head.SHA256 != digest([]byte("version-four")) {
		t.Fatal("did not append v5")
	}
	if err := os.Remove(path); err != nil {
		t.Fatal(err)
	}
	observe(t, e)
	if m.head.Version != 5 || e.report().Synced != 0 {
		t.Fatal("local deletion changed server")
	}
}
func TestInterruptedTransferResumes(t *testing.T) {
	data := bytes.Repeat([]byte("X"), (2<<20)+1000)
	e, m, _ := engineFixture(t, data)
	m.failTransfer = true
	observe(t, e)
	id := observe(t, e)[0]
	var offline offlineError
	if err := e.syncOne(t.Context(), id); !errors.As(err, &offline) || offline.wait <= 0 || e.report().Listing[0].State != "retry" {
		t.Fatal("missing retry")
	}
	if err := e.retry(id, false); err != nil {
		t.Fatal(err)
	}
	syncItem(t, e)
	if len(m.received) != 2 || m.received[0] != 0 || m.received[1] != (2<<20) || m.head.SHA256 != digest(data) {
		t.Fatalf("offsets: %v", m.received)
	}
}
func TestAccessLossAndManualLimits(t *testing.T) {
	for _, err := range []*RemoteError{{401, "登录过期"}, {403, "无权访问"}, {404, "项目不存在"}, {409, "所属项目已归档"}} {
		e, m, _ := engineFixture(t, []byte("sample"))
		m.checkErr = err
		if got := e.loop(t.Context()); got != err {
			t.Fatal(got)
		}
		if m.begins != 0 || !e.report().Paused || len(e.report().Listing) != 0 {
			t.Fatal("continued after access loss")
		}
	}
	e, _, _ := engineFixture(t, []byte("sample"))
	for _, limit := range []int64{1, 63, -1, 102401} {
		if e.setLimit(limit) == nil {
			t.Fatal("invalid limit")
		}
	}
	for _, limit := range []int64{0, 64, 1024, 102400} {
		if e.setLimit(limit) != nil || e.report().LimitKB != limit {
			t.Fatal("valid limit rejected")
		}
	}
}
func eventually(t *testing.T, fn func() bool) {
	t.Helper()
	deadline := time.Now().Add(3 * time.Second)
	for time.Now().Before(deadline) {
		if fn() {
			return
		}
		time.Sleep(time.Millisecond)
	}
	t.Fatal("condition not reached")
}
func TestPauseCancelsAndRechecks(t *testing.T) {
	e, m, _ := engineFixture(t, []byte("record"))
	m.hold = true
	m.started = make(chan struct{})
	e.resume()
	t.Cleanup(e.pause)
	select {
	case <-m.started:
	case <-time.After(time.Second * 3):
		t.Fatal("not started")
	}
	e.pause()
	if !e.pausedNow() || m.head.Exists || e.report().Listing[0].State != "waiting" {
		t.Fatal("pause did not drain")
	}
	e.resume()
	eventually(t, func() bool { return e.report().Synced == 1 })
	e.pause()
	if !m.head.Exists || m.head.Version != 1 {
		t.Fatal("resume failed")
	}
}
func TestNetworkWaitAndWake(t *testing.T) {
	e, m, _ := engineFixture(t, []byte("record"))
	m.checkErr = &RemoteError{0, "中断"}
	e.resume()
	t.Cleanup(e.pause)
	eventually(t, func() bool { return strings.Contains(e.report().Error, "自动重试") })
	m.mu.Lock()
	m.checkErr = nil
	m.mu.Unlock()
	e.refresh()
	eventually(t, func() bool { return e.report().Synced == 1 })
	if e.report().Error != "" {
		t.Fatal("offline banner remained")
	}
}
func TestPauseOnFolderMove(t *testing.T) {
	e, _, _ := engineFixture(t, []byte("record"))
	if err := os.Rename(e.folder.Path, e.folder.Path+"-new"); err != nil {
		t.Fatal(err)
	}
	e.resume()
	t.Cleanup(e.pause)
	eventually(t, func() bool { return e.report().Paused && e.report().Error == errUnavailable.Error() })
}
