package main

import (
	"context"
	"crypto/rand"
	"crypto/subtle"
	"embed"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"mime"
	"net/http"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"sync"
	"sync/atomic"
	"time"
)

//go:embed ui/index.html ui/app.js ui/style.css ui/mark.svg
var assets embed.FS

type approval struct {
	entries []item
	folder  Folder
	project Project
	token   string
	expires time.Time
}

type localApp struct {
	mu           sync.Mutex
	host         string
	secret       string
	storage      string
	native       bool
	manual       bool
	cancel       context.CancelFunc
	lastActivity atomic.Int64

	client  *Client
	state   RemoteState
	pending *approval
	engine  *Engine
}

type localState struct {
	Manual     bool      `json:"manual"`
	Endpoint   string    `json:"endpoint"`
	User       *User     `json:"user,omitempty"`
	Projects   []Project `json:"projects"`
	Demo       bool      `json:"demo"`
	MaxFileMB  int64     `json:"max_file_mb"`
	Extensions []string  `json:"extensions"`
	Report     *Report   `json:"report,omitempty"`
	Native     bool      `json:"native"`
	Picker     bool      `json:"picker"`
	OS         string    `json:"os"`
}
type input struct {
	Query     string `json:"query"`
	Page      int    `json:"page"`
	Endpoint  string `json:"endpoint"`
	Username  string `json:"username"`
	Password  string `json:"password"`
	AllowLAN  bool   `json:"allow_lan"`
	ProjectID string `json:"project_id"`
	Path      string `json:"path"`
	Token     string `json:"token"`
	Confirmed bool   `json:"confirmed"`
	LimitKB   int64  `json:"kbps"`
	ID        string `json:"id"`
	Force     bool   `json:"force"`
}

func randomToken() string {
	var b [32]byte
	_, _ = rand.Read(b[:])
	return hex.EncodeToString(b[:])
}
func newApp(host, storage string, native bool, cancel context.CancelFunc) *localApp {
	a := &localApp{host: host, secret: randomToken(), storage: storage, native: native, cancel: cancel}
	a.lastActivity.Store(time.Now().Unix())
	return a
}
func (a *localApp) page() string { return "http://" + a.host + "/#" + a.secret }
func localJSON(w http.ResponseWriter, status int, data any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(data)
}
func localError(w http.ResponseWriter, status int, message string) {
	localJSON(w, status, map[string]string{"detail": message})
}
func (a *localApp) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	h := w.Header()
	h.Set("Cache-Control", "no-store")
	h.Set("X-Content-Type-Options", "nosniff")
	h.Set("X-Frame-Options", "DENY")
	h.Set("Referrer-Policy", "no-referrer")
	h.Set("Cross-Origin-Resource-Policy", "same-origin")
	h.Set("Cross-Origin-Opener-Policy", "same-origin")
	h.Set("Content-Security-Policy", "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; object-src 'none'")
	if r.Host != a.host || (r.Header.Get("Origin") != "" && r.Header.Get("Origin") != "http://"+a.host) || r.Header.Get("Sec-Fetch-Site") == "cross-site" {
		localError(w, 403, "仅允许从本机助手访问")
		return
	}
	route := r.URL.Path
	if !strings.HasPrefix(route, "/local/") {
		if r.Method != http.MethodGet {
			localError(w, 405, "请求方式无效")
			return
		}
		var file, kind string
		switch route {
		case "/":
			file, kind = "index.html", "text/html; charset=utf-8"
		case "/app.js":
			file, kind = "app.js", "text/javascript; charset=utf-8"
		case "/style.css":
			file, kind = "style.css", "text/css; charset=utf-8"
		case "/mark.svg":
			file, kind = "mark.svg", "image/svg+xml"
		default:
			http.NotFound(w, r)
			return
		}
		b, err := assets.ReadFile("ui/" + file)
		if err != nil {
			http.NotFound(w, r)
			return
		}
		h.Set("Content-Type", kind)
		_, _ = w.Write(b)
		return
	}
	if subtle.ConstantTimeCompare([]byte(r.Header.Get("Authorization")), []byte("Bearer "+a.secret)) != 1 {
		localError(w, 403, "请从桌面助手重新打开这个窗口")
		return
	}
	var in input
	if route == "/local/state" {
		if r.Method != http.MethodGet {
			localError(w, 405, "请求方式无效")
			return
		}
	} else {
		if r.Method != http.MethodPost {
			localError(w, 405, "请求方式无效")
			return
		}
		kind, _, err := mime.ParseMediaType(r.Header.Get("Content-Type"))
		if err != nil || kind != "application/json" {
			localError(w, 415, "请求格式无效")
			return
		}
		body := http.MaxBytesReader(w, r.Body, 32768)
		dec := json.NewDecoder(body)
		dec.DisallowUnknownFields()
		if dec.Decode(&in) != nil {
			localError(w, 400, "参数无效")
			return
		}
	}
	a.lastActivity.Store(time.Now().Unix())
	if route == "/local/quit" {
		localJSON(w, 200, struct{}{})
		if fl, ok := w.(http.Flusher); ok {
			fl.Flush()
		}
		a.cancel()
		return
	}
	if route == "/local/choose" {
		a.mu.Lock()
		canChoose := a.client != nil && a.engine == nil
		a.mu.Unlock()
		if !canChoose {
			localError(w, 409, "登录并停止现有任务后再选择目录")
			return
		}
		path, err := chooseDirectory(r.Context())
		if err != nil {
			localError(w, 400, err.Error())
			return
		}
		localJSON(w, 200, map[string]string{"path": path})
		return
	}
	data, err := a.command(r.Context(), strings.TrimPrefix(route, "/local/"), in)
	if err != nil {
		localError(w, 400, err.Error())
		return
	}
	localJSON(w, 200, data)
}

func (a *localApp) snapshot() localState {
	s := localState{Manual: a.manual, Endpoint: defaultEndpoint, OS: runtime.GOOS, Native: a.native, Picker: hasPicker(), Extensions: extensions, Projects: []Project{}}
	if a.client != nil {
		user := a.state.User
		s.User = &user
		s.Endpoint = a.client.endpoint
		s.Projects = a.state.Projects
		s.Demo = a.state.Config.Demo
		s.MaxFileMB = a.state.Config.MaxFileMB
		if a.engine != nil {
			r := a.engine.report()
			s.Report = &r
		}
	}
	return s
}
func (a *localApp) refreshState(ctx context.Context) error {
	s, err := a.client.State(ctx)
	if err != nil {
		return err
	}
	if s.User.ID == "" || s.User.ID != a.state.User.ID {
		return errors.New("登录身份已变化，请退出后重新登录")
	}
	a.state = s
	return nil
}
func (a *localApp) target(id string) (Project, error) {
	for _, v := range a.state.Projects {
		if v.ID == id && id != "" {
			return v, nil
		}
	}
	return Project{}, errors.New("项目未授权或已归档，请刷新后重新选择")
}
func (a *localApp) disconnect() {
	if a.engine != nil {
		a.engine.pause()
		a.engine = nil
	}
	if a.client != nil {
		ctx, cancel := context.WithTimeout(context.Background(), 2*time.Second)
		a.client.Logout(ctx)
		cancel()
	}
	a.client = nil
	a.state = RemoteState{}
	a.pending = nil
}

type scopeResult struct {
	Count int         `json:"count"`
	Page  int         `json:"page"`
	Pages int         `json:"pages"`
	Files []candidate `json:"files"`
}

// Page the consent preview locally. The preview token becomes invalid as
// soon as the task starts, is disconnected, or expires.
func (p *approval) inspect(query string, page int) scopeResult {
	const perPage = 50
	page = max(1, min(page, maxEntries/perPage+1))
	r := scopeResult{Page: page, Files: []candidate{}}
	needle := strings.ToLower(strings.TrimSpace(query))
	for _, it := range p.entries {
		name := filepath.ToSlash(it.Rel)
		if needle != "" && !strings.Contains(strings.ToLower(name), needle) {
			continue
		}
		r.Count++
		if r.Count > (page-1)*perPage && len(r.Files) < perPage {
			r.Files = append(r.Files, candidate{Path: name, Size: it.Info.Size()})
		}
	}
	r.Pages = max(1, (r.Count+perPage-1)/perPage)
	return r
}

func (a *localApp) command(ctx context.Context, action string, in input) (any, error) {
	a.mu.Lock()
	defer a.mu.Unlock()
	if a.pending != nil && time.Now().After(a.pending.expires) {
		a.pending = nil
	}
	switch action {
	case "state":
		return a.snapshot(), nil
	case "login":
		if a.client != nil {
			return nil, errors.New("请先退出当前账号")
		}
		endpoint, err := parseEndpoint(in.Endpoint, in.AllowLAN)
		if err != nil {
			return nil, err
		}
		c := newClient(endpoint)
		ctx, cancel := context.WithTimeout(ctx, 15*time.Second)
		defer cancel()
		state, err := c.Login(ctx, strings.TrimSpace(in.Username), in.Password)
		if err != nil {
			c.h.CloseIdleConnections()
			if errors.Is(err, context.DeadlineExceeded) {
				return nil, errors.New("登录超时，请检查服务是否启动")
			}
			return nil, err
		}
		a.client, a.state = c, state
		return a.snapshot(), nil
	case "logout":
		a.disconnect()
		return a.snapshot(), nil
	}
	if a.client == nil {
		return nil, errors.New("请先登录")
	}
	switch action {
	case "inspect":
		if a.pending == nil || in.Token != a.pending.token {
			return nil, errors.New("请重新预览归集范围")
		}
		return a.pending.inspect(in.Query, in.Page), nil
	case "projects", "preview", "start":
		if a.engine != nil {
			return nil, errors.New("请先停止当前任务再更换目录或项目")
		}
		if err := a.refreshState(ctx); err != nil {
			return nil, err
		}
		switch action {
		case "projects":
			a.pending = nil
		case "preview":
			a.pending = nil
			p, err := a.target(in.ProjectID)
			if err != nil {
				return nil, err
			}
			f, err := safeFolder(in.Path, a.state.Config.MaxFileMB<<20)
			if err != nil {
				return nil, err
			}
			entries, preview, err := f.scan(ctx)
			if err != nil {
				return nil, err
			}
			preview.Token = randomToken()
			a.pending = &approval{entries: entries, folder: f, project: p, token: preview.Token, expires: time.Now().Add(10 * time.Minute)}
			return preview, nil
		case "start":
			pending := a.pending
			if !in.Confirmed || pending == nil || in.Token == "" || pending.token != in.Token || time.Now().After(pending.expires) || pending.project.ID != in.ProjectID || pending.folder.Path != in.Path {
				return nil, errors.New("请重新预览并确认这个项目与文件夹")
			}
			p, err := a.target(in.ProjectID)
			if err != nil {
				return nil, err
			}
			f := pending.folder
			if p != pending.project || f.Limit != a.state.Config.MaxFileMB<<20 {
				return nil, errors.New("服务端项目或限制已变更，请重新预览")
			}
			if !validLimit(in.LimitKB) {
				return nil, errors.New("请设置有效的上传限速")
			}
			root, err := f.root()
			if err != nil {
				return nil, err
			}
			root.Close()
			j, err := journalAt(a.storage, a.client.endpoint, a.state.User.ID, p.ID, f.Path)
			if err != nil {
				return nil, err
			}
			a.engine = newEngine(p, f, j, a.client, in.LimitKB)
			a.pending = nil
			a.engine.resume()
		}
	case "stop":
		if a.engine != nil {
			a.engine.pause()
			a.engine = nil
		}
		a.pending = nil
	default:
		e := a.engine
		if e == nil {
			return nil, errors.New("暂无归集任务")
		}
		switch action {
		case "pause":
			e.pause()
		case "resume":
			e.resume()
		case "refresh":
			e.refresh()
		case "limit":
			if err := e.setLimit(in.LimitKB); err != nil {
				return nil, err
			}
		case "retry":
			if err := e.retry(in.ID, in.Force); err != nil {
				return nil, err
			}
		default:
			return nil, errors.New("未知操作")
		}
	}
	return a.snapshot(), nil
}
func (a *localApp) cleanup() { a.mu.Lock(); defer a.mu.Unlock(); a.disconnect() }
func (a *localApp) trayStatus() int {
	if !a.mu.TryLock() {
		return -1
	}
	defer a.mu.Unlock()
	if a.engine == nil {
		return 0
	}
	if a.engine.pausedNow() {
		return 2
	}
	return 1
}
func (a *localApp) trayToggle() {
	a.mu.Lock()
	defer a.mu.Unlock()
	if a.engine != nil {
		if a.engine.pausedNow() {
			a.engine.resume()
		} else {
			a.engine.pause()
		}
	}
}

func configurationDir() (string, error) {
	if override := os.Getenv("NEXUS_DESK_12_HOME"); override != "" && filepath.IsAbs(override) {
		return override, nil
	}
	d, err := os.UserConfigDir()
	if err != nil {
		return "", fmt.Errorf("无法打开本机设置目录: %w", err)
	}
	return filepath.Join(d, "NexusDesk12"), nil
}
