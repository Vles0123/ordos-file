// The desktop service is a logged-in client, not a privileged import path.
// All file writes are authorized by the business server for every request.
package main

import (
	"bytes"
	"context"
	"crypto/tls"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/http/cookiejar"
	"net/url"
	"regexp"
	"strings"
	"time"
)

const defaultEndpoint = "http://127.0.0.1:18738"

type User struct {
	ID   string `json:"id"`
	Name string `json:"name"`
	Role string `json:"role"`
}
type Project struct {
	ID            string `json:"id"`
	Title         string `json:"title"`
	CustomerID    string `json:"customer_id"`
	OpportunityID string `json:"opportunity_id"`
	Customer      string `json:"customer"`
	Archived      bool   `json:"archived"`
	Status        string `json:"status"`
}
type RemoteState struct {
	User      User      `json:"user"`
	Projects  []Project `json:"projects"`
	Customers []struct {
		ID       string `json:"id"`
		Name     string `json:"name"`
		Archived bool   `json:"archived"`
	} `json:"customers"`
	Opportunities []struct {
		ID       string `json:"id"`
		Archived bool   `json:"archived"`
	} `json:"opportunities"`
	Config struct {
		MaxFileMB int64 `json:"max_file_mb"`
		Demo      bool  `json:"demo"`
	} `json:"config"`
}
type RemoteFile struct {
	ID        string `json:"id"`
	Exists    bool   `json:"exists"`
	Version   int    `json:"version"`
	VersionID string `json:"version_id"`
	SHA256    string `json:"sha256"`
	Complete  bool   `json:"complete"`
	Offset    int64  `json:"offset"`
}
type UploadSpec struct {
	ProjectID     string `json:"project_id"`
	SyncKey       string `json:"sync_key"`
	Name          string `json:"name"`
	Size          int64  `json:"size"`
	SHA256        string `json:"sha256"`
	LastVersionID string `json:"last_version_id"`
}
type Remote interface {
	Check(ctx context.Context, projectID, key string) (RemoteFile, error)
	Begin(ctx context.Context, s UploadSpec) (RemoteFile, error)
	Chunk(ctx context.Context, id string, offset int64, data []byte) (RemoteFile, error)
	Finish(ctx context.Context, id string) (RemoteFile, error)
}
type RemoteError struct {
	Code   int
	Detail string
}

func (e *RemoteError) Error() string { return e.Detail }

type Client struct {
	endpoint string
	h        *http.Client
}

func parseEndpoint(raw string, allowLAN bool) (string, error) {
	u, err := url.Parse(strings.TrimSpace(raw))
	if err != nil || u.User != nil || u.Host == "" || u.Hostname() == "" || u.RawQuery != "" || u.Fragment != "" || (u.Path != "" && u.Path != "/") || u.ForceQuery {
		return "", errors.New("请输入服务根地址，如 http://127.0.0.1:18738，不能附带登录信息、路径或参数")
	}
	if u.Scheme != "http" && u.Scheme != "https" {
		return "", errors.New("仅支持 HTTPS 或受信任的内网 HTTP 地址")
	}
	ip := net.ParseIP(u.Hostname())
	if u.Scheme == "http" && !ip.IsLoopback() && strings.ToLower(u.Hostname()) != "localhost" {
		if !ip.IsPrivate() {
			return "", errors.New("仅允许本机或内网 IP 使用 HTTP，其他地址请使用 HTTPS")
		}
		if !allowLAN {
			return "", errors.New("内网 HTTP 传输未加密，建议使用 HTTPS，或先确认网络可信")
		}
	}
	return u.Scheme + "://" + strings.ToLower(u.Host), nil
}

func newClient(endpoint string) *Client {
	jar, _ := cookiejar.New(nil)
	// Do not send local company material to a system HTTP proxy or a redirect.
	transport := &http.Transport{
		DialContext:           (&net.Dialer{Timeout: 6 * time.Second, KeepAlive: 30 * time.Second}).DialContext,
		TLSClientConfig:       &tls.Config{MinVersion: tls.VersionTLS12},
		TLSHandshakeTimeout:   8 * time.Second,
		ResponseHeaderTimeout: 60 * time.Second,
		IdleConnTimeout:       90 * time.Second,
		MaxIdleConns:          4, MaxIdleConnsPerHost: 2,
	}
	return &Client{endpoint, &http.Client{
		Jar: jar, Timeout: 100 * time.Second, Transport: transport,
		CheckRedirect: func(r *http.Request, via []*http.Request) error { return http.ErrUseLastResponse },
	}}
}
func (c *Client) request(ctx context.Context, method, path string, body any, out any) error {
	var reader io.Reader
	ctype := "application/json"
	if data, ok := body.([]byte); ok {
		reader = bytes.NewReader(data)
		ctype = "application/octet-stream"
	} else if body != nil {
		b, err := json.Marshal(body)
		if err != nil {
			return err
		}
		reader = bytes.NewReader(b)
	}
	req, err := http.NewRequestWithContext(ctx, method, c.endpoint+"/api"+path, reader)
	if err != nil {
		return errors.New("无效的服务地址")
	}
	req.Header.Set("Accept", "application/json")
	req.Header.Set("X-Nexus", "1")
	req.Header.Set("User-Agent", "NexusDesk13/1.3.0")
	if reader != nil {
		req.Header.Set("Content-Type", ctype)
	}
	r, err := c.h.Do(req)
	if err != nil {
		if ctx.Err() != nil {
			return ctx.Err()
		}
		var ce *tls.CertificateVerificationError
		if errors.As(err, &ce) {
			return &RemoteError{496, "无法验证服务证书，请联系管理员"}
		}
		return &RemoteError{0, "连接不到脉络服务，请确认地址和网络"}
	}
	defer r.Body.Close()
	if r.StatusCode < 200 || r.StatusCode >= 300 {
		detail := fmt.Sprintf("服务器返回 %d", r.StatusCode)
		var envelope struct {
			Detail string `json:"detail"`
		}
		if json.NewDecoder(io.LimitReader(r.Body, 8192)).Decode(&envelope) == nil && len(envelope.Detail) > 0 && len(envelope.Detail) <= 600 {
			detail = envelope.Detail
		} else {
			switch r.StatusCode {
			case 401:
				detail = "登录已过期，请重新登录"
			case 403:
				detail = "无权在此项目中归集文件"
			case 409:
				detail = "项目中的文件版本已更改"
			case 413:
				detail = "文件或分块超出服务端限制"
			}
		}
		return &RemoteError{r.StatusCode, detail}
	}
	if out == nil {
		io.Copy(io.Discard, io.LimitReader(r.Body, 2048))
		return nil
	}
	if err = json.NewDecoder(io.LimitReader(r.Body, 32<<20)).Decode(out); err != nil {
		return &RemoteError{502, "服务返回格式异常，请核对地址和版本"}
	}
	return nil
}
func (c *Client) Login(ctx context.Context, username, password string) (RemoteState, error) {
	var login struct {
		User User `json:"user"`
	}
	if username == "" || password == "" {
		return RemoteState{}, errors.New("请填写账号与密码")
	}
	// 1.3 has its own data and session cookie. Reject a mistaken A address
	// before sending the account name, password or any project material.
	var health struct {
		App     string `json:"app"`
		Version string `json:"version"`
		OK      bool   `json:"ok"`
	}
	if err := c.request(ctx, http.MethodGet, "/health", nil, &health); err != nil {
		return RemoteState{}, err
	}
	if !health.OK || health.App != "nexus" || !strings.HasPrefix(health.Version, "1.3.") {
		return RemoteState{}, errors.New("请连接脉络 1.3 版业务服务，本机默认端口 18738")
	}
	if err := c.request(ctx, http.MethodPost, "/login", map[string]string{"username": username, "password": password}, &login); err != nil {
		return RemoteState{}, err
	}
	s, err := c.State(ctx)
	if err == nil && (s.User.ID == "" || login.User.ID != s.User.ID) {
		err = errors.New("服务登录身份不一致，请重新登录")
	}
	if err != nil {
		cleanup, cancel := context.WithTimeout(context.Background(), 2*time.Second)
		c.Logout(cleanup)
		cancel()
		return RemoteState{}, err
	}
	return s, nil
}
func (c *Client) State(ctx context.Context) (s RemoteState, err error) {
	err = c.request(ctx, http.MethodGet, "/state", nil, &s)
	if err != nil {
		return
	}
	allowed := make(map[string]string)
	for _, v := range s.Customers {
		if !v.Archived {
			allowed[v.ID] = v.Name
		}
	}
	opportunities := make(map[string]bool)
	for _, v := range s.Opportunities {
		opportunities[v.ID] = !v.Archived
	}
	projects := make([]Project, 0, len(s.Projects))
	for _, v := range s.Projects {
		if v.Archived || (v.OpportunityID != "" && !opportunities[v.OpportunityID]) {
			continue
		}
		if name, ok := allowed[v.CustomerID]; ok {
			v.Customer = name
			projects = append(projects, v)
		}
	}
	s.Projects = projects
	if s.Config.MaxFileMB <= 0 {
		s.Config.MaxFileMB = 1024
	}
	return
}
func (c *Client) Logout(ctx context.Context) {
	c.request(ctx, http.MethodPost, "/logout", struct{}{}, nil)
	c.h.CloseIdleConnections()
}

var idPattern = regexp.MustCompile("^[A-Za-z0-9_-]{1,180}$")

func (c *Client) Check(ctx context.Context, projectID, key string) (r RemoteFile, err error) {
	q := url.Values{"project_id": {projectID}, "sync_key": {key}}
	err = c.request(ctx, http.MethodGet, "/sync/status?"+q.Encode(), nil, &r)
	if err == nil && r.Exists && r.VersionID == "" {
		err = &RemoteError{502, "无法核对项目中的文件版本"}
	}
	return
}
func (c *Client) Begin(ctx context.Context, s UploadSpec) (r RemoteFile, err error) {
	err = c.request(ctx, http.MethodPost, "/sync/begin", s, &r)
	if err == nil && !r.Complete && !idPattern.MatchString(r.ID) {
		err = &RemoteError{502, "服务返回无效上传标识"}
	}
	return
}
func (c *Client) Chunk(ctx context.Context, id string, offset int64, data []byte) (r RemoteFile, err error) {
	if !idPattern.MatchString(id) {
		return r, errors.New("无效上传标识")
	}
	err = c.request(ctx, http.MethodPost, fmt.Sprintf("/sync/%s/chunk?offset=%d", id, offset), data, &r)
	return
}
func (c *Client) Finish(ctx context.Context, id string) (r RemoteFile, err error) {
	if !idPattern.MatchString(id) {
		return r, errors.New("无效上传标识")
	}
	err = c.request(ctx, http.MethodPost, "/sync/"+id+"/finish", struct{}{}, &r)
	return
}
