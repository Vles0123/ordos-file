package main

import (
	"context"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"sync"
	"time"
)

type FileStatus struct {
	ID      string `json:"id"`
	Path    string `json:"path"`
	State   string `json:"state"`
	Detail  string `json:"detail"`
	Version int    `json:"version,omitempty"`
	Size    int64  `json:"size"`
	Sent    int64  `json:"sent"`
	Updated int64  `json:"updated"`
}
type flight struct {
	current         item
	status          FileStatus
	observed        time.Time
	retryAfter      time.Time
	failures        int
	pendingVersion  string
	acceptedVersion string
	pendingHash     string
	acceptedHash    string
}

func (f *flight) mark(state, detail string) {
	f.status.State = state
	f.status.Detail = detail
	f.status.Updated = time.Now().UnixMilli()
}

type Report struct {
	Project    Project      `json:"project"`
	Folder     string       `json:"folder"`
	Started    int64        `json:"started"`
	LastScan   int64        `json:"last_scan"`
	Paused     bool         `json:"paused"`
	Error      string       `json:"error"`
	LimitKB    int64        `json:"kbps"`
	Stats      Preview      `json:"stats"`
	Synced     int          `json:"synced"`
	Issues     int          `json:"issues"`
	Pending    int          `json:"pending"`
	SyncedSize int64        `json:"synced_size"`
	Listing    []FileStatus `json:"listing"`
}

type Engine struct {
	project  Project
	folder   Folder
	journal  Journal
	remote   Remote
	interval time.Duration
	settle   time.Duration
	started  time.Time
	wake     chan struct{}
	op       sync.Mutex
	cancel   context.CancelFunc
	done     chan struct{}
	mu       sync.Mutex
	paused   bool
	fault    string
	lastScan time.Time
	latest   Preview
	items    map[string]*flight
	limitKB  int64
}

func newEngine(p Project, folder Folder, j Journal, remote Remote, limitKB int64) *Engine {
	return &Engine{project: p, folder: folder, journal: j, remote: remote, interval: 3 * time.Second, settle: 5 * time.Second,
		started: time.Now(), paused: true, wake: make(chan struct{}, 1), items: make(map[string]*flight), limitKB: limitKB}
}
func validLimit(n int64) bool { return n == 0 || (n >= 64 && n <= 102400) }
func (e *Engine) setLimit(kbps int64) error {
	if !validLimit(kbps) {
		return errors.New("带宽应为不限速或每秒 64–102400 KiB")
	}
	e.mu.Lock()
	defer e.mu.Unlock()
	e.limitKB = kbps
	return nil
}
func (e *Engine) report() Report {
	e.mu.Lock()
	defer e.mu.Unlock()
	r := Report{Project: e.project, Folder: e.folder.Path, Started: e.started.UnixMilli(),
		Paused: e.paused, Error: e.fault, Stats: e.latest, LimitKB: e.limitKB,
		Listing: make([]FileStatus, 0, len(e.items))}
	if !e.lastScan.IsZero() {
		r.LastScan = e.lastScan.UnixMilli()
	}
	for _, f := range e.items {
		switch f.status.State {
		case "synced":
			r.Synced++
			r.SyncedSize += f.status.Size
		case "conflict", "error", "retry":
			r.Issues++
		default:
			r.Pending++
		}
		r.Listing = append(r.Listing, f.status)
	}
	rank := map[string]int{"uploading": 0, "checking": 1, "conflict": 2, "error": 3, "retry": 4, "waiting": 5, "synced": 6}
	sort.Slice(r.Listing, func(i, j int) bool {
		a, b := r.Listing[i], r.Listing[j]
		if a.State != b.State {
			return rank[a.State] < rank[b.State]
		}
		if a.Updated != b.Updated {
			return a.Updated > b.Updated
		}
		return a.Path < b.Path
	})
	if len(r.Listing) > 100 {
		r.Listing = r.Listing[:100]
	}
	return r
}
func (e *Engine) pausedNow() bool {
	e.mu.Lock()
	defer e.mu.Unlock()
	return e.paused
}
func (e *Engine) refresh() {
	select {
	case e.wake <- struct{}{}:
	default:
	}
}

// All lifecycle changes are serialized. A pause waits for any request to stop.
// Closing a window never grants permission for a new path.
func (e *Engine) pause() {
	e.op.Lock()
	defer e.op.Unlock()
	e.halt()
}
func (e *Engine) halt() {
	if e.cancel != nil {
		e.cancel()
		<-e.done
		e.cancel = nil
	}
	e.mu.Lock()
	e.paused = true
	e.mu.Unlock()
}
func (e *Engine) resume() {
	e.op.Lock()
	defer e.op.Unlock()
	if !e.pausedNow() {
		return
	}
	e.halt()
	ctx, cancel := context.WithCancel(context.Background())
	e.cancel = cancel
	e.done = make(chan struct{})
	e.mu.Lock()
	e.paused = false
	e.fault = ""
	e.mu.Unlock()
	go func(done chan struct{}) {
		defer close(done)
		defer func() {
			e.mu.Lock()
			defer e.mu.Unlock()
			e.paused = true
			for _, f := range e.items {
				if f.status.State == "uploading" || f.status.State == "checking" {
					f.mark("waiting", "恢复后将重新核对进度")
					f.observed = time.Now()
				}
			}
		}()
		if err := e.loop(ctx); err != nil && ctx.Err() == nil {
			e.mu.Lock()
			e.fault = err.Error()
			e.mu.Unlock()
		}
	}(e.done)
}
func (e *Engine) retry(id string, force bool) error {
	e.mu.Lock()
	defer e.mu.Unlock()
	f, ok := e.items[id]
	if !ok {
		return errors.New("该文件已变化，请刷新列表")
	}
	switch f.status.State {
	case "conflict":
		if !force || f.pendingHash == "" || f.pendingVersion == "" {
			return errors.New("请先确认要把当前文件归集为新版本")
		}
		f.acceptedVersion = f.pendingVersion
		f.acceptedHash = f.pendingHash
	case "retry", "error":
	default:
		return errors.New("文件不处于可重试状态")
	}
	f.retryAfter = time.Time{}
	f.mark("waiting", "等待重新检查")
	e.refresh()
	return nil
}

type offlineError struct {
	wait   time.Duration
	reason string
}

func (e offlineError) Error() string { return e.reason }

func authorizationError(err error) bool {
	var re *RemoteError
	if !errors.As(err, &re) {
		return false
	}
	return re.Code == 401 || re.Code == 403 || re.Code == 404 || (re.Code == 409 && strings.Contains(re.Detail, "归档"))
}
func retryable(err error) bool {
	var re *RemoteError
	if !errors.As(err, &re) {
		return false
	}
	switch re.Code {
	case 0, 408, 423, 425, 429, 500, 502, 503, 504:
		return true
	}
	return false
}
func (e *Engine) loop(ctx context.Context) error {
	// A low-frequency authorization check also covers an idle or empty folder.
	var authorizationDue time.Time
	var missed int
	for {
		var offline offlineError
		if !time.Now().Before(authorizationDue) {
			_, err := e.remote.Check(ctx, e.project.ID, "deskb11-idle")
			if err != nil {
				if authorizationError(err) || !retryable(err) {
					return err
				}
				missed++
				wait := min(120, 3<<min(6, missed))
				offline = offlineError{time.Duration(wait) * time.Second, fmt.Sprintf("%s，%d 秒后自动重试", err, wait)}
			} else {
				missed = 0
				authorizationDue = time.Now().Add(time.Minute)
				e.mu.Lock()
				e.fault = ""
				e.mu.Unlock()
			}
		}
		if offline.wait == 0 {
			entries, preview, err := e.folder.scan(ctx)
			if err != nil {
				return err
			}
			queue := e.observe(entries, preview)
			for _, key := range queue {
				if ctx.Err() != nil {
					return ctx.Err()
				}
				if err = e.syncOne(ctx, key); err != nil {
					if errors.As(err, &offline) {
						break
					}
					return err
				}
			}
		}
		wait := e.interval
		if offline.wait > 0 {
			e.mu.Lock()
			e.fault = offline.Error()
			e.mu.Unlock()
			wait = offline.wait
			authorizationDue = time.Time{}
		}
		select {
		case <-ctx.Done():
			return ctx.Err()
		case <-time.After(wait):
		case <-e.wake:
			// Manual refresh may recover earlier than the automatic retry deadline.
			if offline.wait > 0 {
				e.mu.Lock()
				for _, f := range e.items {
					if f.status.State == "retry" {
						f.retryAfter = time.Time{}
					}
				}
				e.mu.Unlock()
			}
		}
	}
}
func (e *Engine) observe(entries []item, p Preview) []string {
	e.mu.Lock()
	defer e.mu.Unlock()
	now := time.Now()
	e.lastScan = now
	e.latest = p
	var queue []string
	fresh := make(map[string]*flight, len(entries))
	for _, it := range entries {
		key := e.journal.key(it.Rel)
		f, exists := e.items[key]
		if !exists || !it.equal(f.current) {
			f = &flight{current: it, observed: now, status: FileStatus{
				ID: key, Path: filepath.ToSlash(it.Rel), Size: it.Info.Size(),
			}}
			f.mark("waiting", "等待文件保存完成")
		} else {
			switch f.status.State {
			case "waiting", "retry":
				if now.Sub(f.observed) >= e.settle && !now.Before(f.retryAfter) {
					queue = append(queue, key)
				}
			}
		}
		fresh[key] = f
	}
	e.items = fresh
	return queue
}

type conflictError struct {
	remote RemoteFile
	sha    string
}

func (c conflictError) Error() string {
	return fmt.Sprintf("项目已有其他版本 V%d，请核对后再归集", c.remote.Version)
}

func (e *Engine) syncOne(ctx context.Context, key string) error {
	e.mu.Lock()
	f := e.items[key]
	if f == nil {
		e.mu.Unlock()
		return nil
	}
	f.mark("checking", "校验内容并查找已归集版本")
	it, approved, approvedSHA := f.current, f.acceptedVersion, f.acceptedHash
	e.mu.Unlock()

	r, err := e.transfer(ctx, key, it, approved, approvedSHA)
	if ctx.Err() != nil {
		return ctx.Err()
	}
	e.mu.Lock()
	defer e.mu.Unlock()
	if err == nil {
		f.status.Sent = f.status.Size
		f.status.Version = r.Version
		f.failures = 0
		f.acceptedVersion = ""
		f.acceptedHash = ""
		f.mark("synced", fmt.Sprintf("项目版本 V%d", r.Version))
		return nil
	}
	if errors.Is(err, errUnavailable) {
		return err
	}
	if errors.Is(err, errChanged) {
		f.mark("waiting", err.Error())
		f.observed = time.Now()
		f.acceptedVersion = ""
		f.acceptedHash = ""
		return nil
	}
	var conflict conflictError
	if errors.As(err, &conflict) {
		f.pendingVersion = conflict.remote.VersionID
		f.pendingHash = conflict.sha
		f.mark("conflict", err.Error())
		return nil
	}
	if authorizationError(err) {
		f.mark("waiting", "等待重新授权")
		return fmt.Errorf("已暂停。%s，请核对项目权限或退出后重新登录", err)
	}
	var serverErr *RemoteError
	if retryable(err) || (errors.As(err, &serverErr) && serverErr.Code == 409) {
		f.failures++
		delay := min(120, 3<<min(f.failures, 6))
		f.retryAfter = time.Now().Add(time.Duration(delay) * time.Second)
		f.mark("retry", fmt.Sprintf("%s，%d 秒后重试", err, delay))
		if retryable(err) {
			return offlineError{time.Duration(delay) * time.Second, f.status.Detail}
		}
		return nil
	}
	f.mark("error", err.Error())
	return nil
}

func (e *Engine) transfer(ctx context.Context, key string, it item, approved, approvedSHA string) (RemoteFile, error) {
	file, err := e.folder.open(it)
	if err != nil {
		return RemoteFile{}, err
	}
	defer file.Close()
	digest, err := fileSHA(ctx, file, it)
	if err != nil {
		return RemoteFile{}, err
	}
	known, err := e.journal.read(key)
	if err != nil {
		return RemoteFile{}, err
	}
	status, err := e.remote.Check(ctx, e.project.ID, key)
	if err != nil {
		return RemoteFile{}, err
	}
	if status.Exists && status.SHA256 == digest {
		if known.Version != status.VersionID || known.Digest != digest {
			err = e.journal.write(key, Record{Version: status.VersionID, Digest: digest})
		}
		return status, err
	}
	if status.Exists && status.VersionID != known.Version && !(status.VersionID == approved && digest == approvedSHA) {
		return RemoteFile{}, conflictError{status, digest}
	}
	spec := UploadSpec{ProjectID: e.project.ID, SyncKey: key, Name: filepath.Base(it.Rel), Size: it.Info.Size(), SHA256: digest, LastVersionID: status.VersionID}
	begin, err := e.remote.Begin(ctx, spec)
	if err != nil {
		return RemoteFile{}, err
	}
	result := begin
	if !begin.Complete {
		if begin.Offset < 0 || begin.Offset > spec.Size {
			return result, errors.New("服务器返回的续传位置异常")
		}
		if err = e.send(ctx, key, file, it, begin); err != nil {
			return result, err
		}
		if err = unchanged(file, it); err != nil {
			return result, err
		}
		// The working path may have been replaced by an editor's atomic save.
		// Check the current path as well as the existing descriptor.
		current, err := e.folder.open(it)
		if err != nil {
			return result, err
		}
		current.Close()
		result, err = e.remote.Finish(ctx, begin.ID)
		if err != nil {
			return result, err
		}
	}
	if !result.Complete || result.SHA256 != digest || result.VersionID == "" || result.Version < 1 {
		return result, errors.New("服务器核验不一致，请检查项目中的文件")
	}
	return result, e.journal.write(key, Record{Version: result.VersionID, Digest: digest})
}
func unchanged(file *os.File, it item) error {
	st, err := file.Stat()
	if err != nil || !it.equal(item{it.Rel, st}) || blockedLink(st) {
		return errChanged
	}
	return nil
}
func (e *Engine) send(ctx context.Context, key string, file *os.File, it item, begin RemoteFile) error {
	buf := make([]byte, 2<<20)
	offset := begin.Offset
	for offset < it.Info.Size() {
		if ctx.Err() != nil {
			return ctx.Err()
		}
		e.mu.Lock()
		f := e.items[key]
		f.status.Sent = offset
		if begin.Offset > 0 {
			f.mark("uploading", "正在断点续传")
		} else {
			f.mark("uploading", "正在归集")
		}
		perSecond := e.limitKB * 1024
		e.mu.Unlock()
		chunk := min(it.Info.Size()-offset, int64(len(buf)))
		if perSecond > 0 {
			// Smooth the average rate with bounded bursts. Every read also
			// checks for cancellation so a pause need not wait for this timer.
			chunk = min(chunk, max(perSecond/2, int64(64<<10)))
			wait := time.Duration(chunk) * time.Second / time.Duration(perSecond)
			select {
			case <-ctx.Done():
				return ctx.Err()
			case <-time.After(wait):
			}
		}
		if err := unchanged(file, it); err != nil {
			return err
		}
		if _, err := file.ReadAt(buf[:chunk], offset); err != nil {
			if errors.Is(err, io.EOF) {
				return errChanged
			}
			return errors.New("读取文件中断")
		}
		result, err := e.remote.Chunk(ctx, begin.ID, offset, buf[:chunk])
		if err != nil {
			return err
		}
		if result.Offset != offset+chunk {
			return errors.New("服务器续传进度与本机不一致")
		}
		offset = result.Offset
		e.mu.Lock()
		f.status.Sent = offset
		e.mu.Unlock()
	}
	return nil
}
