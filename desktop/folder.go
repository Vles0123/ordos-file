package main

import (
	"context"
	"crypto/hmac"
	"crypto/rand"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"runtime"
	"slices"
	"sort"
	"strings"
	"unicode"
	"unicode/utf8"
)

const (
	maxEntries = 15000
	maxDepth   = 16
)

var errChanged = errors.New("文件正在修改，等待保存结束")
var errUnavailable = errors.New("工作目录已移动、替换或不可访问，请停止后重新选择")
var errTooMany = errors.New("目录内条目超过 15,000 个或层级过深，请改选更小的项目子目录")

type item struct {
	Rel  string
	Info os.FileInfo
}

func (a item) equal(b item) bool {
	return a.Rel == b.Rel && a.Info.Size() == b.Info.Size() && a.Info.ModTime().Equal(b.Info.ModTime()) && os.SameFile(a.Info, b.Info)
}

type candidate struct {
	Path string `json:"path"`
	Size int64  `json:"size"`
}
type Preview struct {
	Path        string         `json:"path"`
	Files       int            `json:"files"`
	Size        int64          `json:"size"`
	Skipped     int            `json:"skipped"`
	SkipReasons map[string]int `json:"skip_reasons,omitempty"`
	Oversize    int            `json:"oversize"`
	Unreadable  int            `json:"unreadable"`
	Sample      []candidate    `json:"sample"`
	Token       string         `json:"token,omitempty"`
}
type Folder struct {
	Path     string
	FileInfo os.FileInfo
	Limit    int64
}

var extensions = strings.Fields(".doc .docx .odt .wps .xls .xlsx .ods .et .ppt .pptx .dps .pdf .ofd .csv .tsv .txt .md .rtf .png .jpg .jpeg .webp .bmp .heic .tiff .tif .gif")

func restrictedDirectory(name string) bool {
	name = strings.ToLower(name)
	switch name {
	case "node_modules", "__pycache__", "venv", "target", "vendor", "packages", "windows", "system32", "program files", "program files (x86)", "$recycle.bin", "system volume information", "programdata", "appdata", "library", "applications", "android", "windows.old", "keychains", "passwords", "private keys", "credentials", "密码", "密钥", "私钥", "缓存", "cache", "backup", "backups", "nexusdesk", "nexusdeskb", "nexusdesk12", "nexusfiles12", "nexusdesk13", "nexusfiles13", "nexusfiles", "nexus data", "系统文件", "备份", "wxid_", "xwechat_files", "wechat files":
		return true
	}
	return strings.HasPrefix(name, "wxid_") || strings.HasSuffix(name, ".app") || strings.HasSuffix(name, ".photoslibrary") || strings.HasSuffix(name, ".bundle")
}
func hidden(name string) bool {
	return strings.HasPrefix(name, ".") || strings.HasPrefix(name, "~") || strings.HasPrefix(name, "$") || strings.HasSuffix(name, "~")
}
func sensitiveFile(name string) bool {
	n := strings.ToLower(name)
	for _, s := range []string{"password", "secret", "private_key", "private-key", "credential", "id_rsa", "id_ed25519", "recovery_codes", "access_token", "私钥", "助记词", "账户密码", "账号密码", "密码", "身份证", "验证码", "秘钥", "密钥", "涉密", "机密", "绝密", "保密资料"} {
		if strings.Contains(n, s) {
			return true
		}
	}
	return false
}
func disruptiveName(name string) bool {
	for _, r := range name {
		if unicode.IsControl(r) || unicode.Is(unicode.Cf, r) {
			return true
		}
	}
	return false
}
func allowedFile(name string) bool {
	if !utf8.ValidString(name) || disruptiveName(name) || len(name) > 240 || hidden(name) || sensitiveFile(name) || strings.ContainsAny(name, "/\\\r\n\t") {
		return false
	}
	return slices.Contains(extensions, strings.ToLower(filepath.Ext(name)))
}
func portableParts(path string) []string {
	p := strings.TrimPrefix(path, filepath.VolumeName(path))
	return strings.FieldsFunc(p, func(c rune) bool { return c == '/' || c == '\\' })
}
func safeFolder(path string, limit int64) (Folder, error) {
	var f Folder
	if path == "" || !filepath.IsAbs(path) || disruptiveName(path) || strings.TrimSpace(path) != path {
		return f, errors.New("请指定独立项目文件夹的完整本机路径")
	}
	path = filepath.Clean(path)
	if runtime.GOOS == "windows" && strings.HasPrefix(path, `\\`) {
		return f, errors.New("归集目录应位于本机，请勿选择共享盘或设备路径")
	}
	fi, err := os.Lstat(path)
	if err != nil || !fi.IsDir() {
		return f, errors.New("无法访问这个文件夹，请检查路径和读取权限")
	}
	if blockedLink(fi) {
		return f, errors.New("请直接选择真实项目目录，不能使用链接或系统目录")
	}
	orig := path
	path, err = filepath.EvalSymlinks(path)
	if err != nil {
		return f, errors.New("无法确认这个文件夹的位置")
	}
	if filepath.Clean(orig) != filepath.Clean(path) && !(runtime.GOOS == "windows" && strings.EqualFold(orig, path)) && !(runtime.GOOS == "darwin" && strings.HasPrefix(orig, "/tmp/") && path == "/private"+orig) {
		return f, errors.New("目录路径中包含链接，请选择真实项目目录")
	}
	fi, err = os.Lstat(path)
	if err != nil || !fi.IsDir() || blockedLink(fi) {
		return f, errors.New("无法确认这个文件夹的位置")
	}
	parts := portableParts(path)
	denied := errors.New("请选项目专属子目录，请勿选择磁盘、个人主目录、桌面、下载目录、系统或敏感路径")
	if len(parts) < 2 {
		return f, denied
	}
	first := strings.ToLower(parts[0])
	if (first == "users" || first == "home" || first == "volumes" || first == "media") && len(parts) < 3 {
		return f, denied
	}
	switch first {
	case "dev", "proc", "sys", "etc", "system", "bin", "usr", "boot", "sbin", "run", "opt", "var", "root", "library":
		return f, denied
	case "private":
		if len(parts) < 3 || strings.ToLower(parts[1]) != "tmp" {
			return f, denied
		}
	}
	if home, e := os.UserHomeDir(); e == nil {
		if rel, e := filepath.Rel(path, home); e == nil && (rel == "." || filepath.IsLocal(rel)) {
			return f, denied
		}
	}
	for _, part := range parts {
		if hidden(part) || restrictedDirectory(part) || sensitiveFile(part) {
			return f, denied
		}
	}
	switch strings.ToLower(parts[len(parts)-1]) {
	case "downloads", "documents", "desktop", "pictures", "music", "videos", "movies", "onedrive", "桌面", "文稿", "我的文档", "文档", "下载", "图片", "照片", "电影", "public", "共享", "工作", "工作区", "users", "home":
		return f, denied
	}
	return Folder{Path: path, FileInfo: fi, Limit: limit}, nil
}
func (f Folder) root() (*os.Root, error) {
	st, err := os.Lstat(f.Path)
	if err != nil || blockedLink(st) || !os.SameFile(st, f.FileInfo) {
		return nil, errUnavailable
	}
	root, err := os.OpenRoot(f.Path)
	if err != nil {
		return nil, errUnavailable
	}
	fi, err := root.Stat(".")
	if err != nil || !os.SameFile(fi, f.FileInfo) {
		root.Close()
		return nil, errUnavailable
	}
	return root, nil
}
func (f Folder) scan(ctx context.Context) ([]item, Preview, error) {
	var entries []item
	p := Preview{Path: f.Path, Sample: []candidate{}, SkipReasons: make(map[string]int)}
	skip := func(reason string) { p.Skipped++; p.SkipReasons[reason]++ }
	root, err := f.root()
	if err != nil {
		return nil, p, err
	}
	defer root.Close()
	visited := 0
	var walk func(string, int) error
	walk = func(path string, depth int) error {
		if depth > maxDepth {
			return errTooMany
		}
		dir, err := root.Open(path)
		if err != nil {
			if depth == 0 {
				return errUnavailable
			}
			p.Unreadable++
			return nil
		}
		defer dir.Close()
		for {
			names, err := dir.Readdirnames(128)
			if err != nil && err != io.EOF {
				if depth == 0 {
					return errUnavailable
				}
				p.Unreadable++
				return nil
			}
			for _, name := range names {
				visited++
				if visited > maxEntries {
					return errTooMany
				}
				if ctx.Err() != nil {
					return ctx.Err()
				}
				if hidden(name) || disruptiveName(name) || !utf8.ValidString(name) || strings.ContainsAny(name, "\t\n\r\\") {
					skip("隐藏、临时或名称异常")
					continue
				}
				rel := filepath.Join(path, name)
				st, e := root.Lstat(rel)
				if e != nil {
					p.Unreadable++
					continue
				}
				if blockedLink(st) || !sameDevice(f.FileInfo, st) {
					skip("链接、系统项或其他磁盘")
					continue
				}
				if st.IsDir() {
					if restrictedDirectory(name) || sensitiveFile(name) {
						skip("排除的目录")
						continue
					}
					if err := walk(rel, depth+1); err != nil {
						return err
					}
					continue
				}
				if sensitiveFile(name) {
					skip("敏感名称")
					continue
				}
				if st.Size() <= 0 {
					skip("空文件")
					continue
				}
				if !allowedFile(name) || !st.Mode().IsRegular() {
					skip("非支持类型或异常文件名")
					continue
				}
				if st.Size() > f.Limit {
					p.Oversize++
					continue
				}
				entries = append(entries, item{Rel: rel, Info: st})
				p.Size += st.Size()
			}
			if err == io.EOF {
				break
			}
		}
		return nil
	}
	if err := walk(".", 0); err != nil {
		return nil, p, err
	}
	sort.Slice(entries, func(i, j int) bool { return entries[i].Rel < entries[j].Rel })
	p.Files = len(entries)
	for _, v := range entries[:min(8, len(entries))] {
		p.Sample = append(p.Sample, candidate{Path: filepath.ToSlash(v.Rel), Size: v.Info.Size()})
	}
	return entries, p, nil
}

func (f Folder) open(it item) (*os.File, error) {
	if !filepath.IsLocal(it.Rel) || !allowedFile(filepath.Base(it.Rel)) {
		return nil, errChanged
	}
	root, err := f.root()
	if err != nil {
		return nil, err
	}
	defer root.Close()
	path := "."
	for _, part := range portableParts(it.Rel) {
		path = filepath.Join(path, part)
		st, e := root.Lstat(path)
		if e != nil || blockedLink(st) || !sameDevice(f.FileInfo, st) {
			return nil, errChanged
		}
	}
	file, err := root.Open(it.Rel)
	if err != nil {
		return nil, errors.New("无法读取文件，请检查访问权限或稍后重试")
	}
	st, err := file.Stat()
	if err != nil || blockedLink(st) || !singleFile(file) || !st.Mode().IsRegular() || !it.equal(item{it.Rel, st}) {
		file.Close()
		return nil, errChanged
	}
	return file, nil
}

func fileSHA(ctx context.Context, file *os.File, it item) (string, error) {
	hash := sha256.New()
	buf := make([]byte, 256<<10)
	var n int64
	for {
		if ctx.Err() != nil {
			return "", ctx.Err()
		}
		count, err := file.Read(buf)
		if count > 0 {
			hash.Write(buf[:count])
			n += int64(count)
		}
		if n > it.Info.Size() {
			return "", errChanged
		}
		if err == io.EOF {
			break
		}
		if err != nil {
			return "", errors.New("读取中断，请稍后重试")
		}
	}
	st, err := file.Stat()
	if err != nil || n != it.Info.Size() || !it.equal(item{it.Rel, st}) {
		return "", errChanged
	}
	return hex.EncodeToString(hash.Sum(nil)), nil
}

// The mapping persisted between runs contains opaque identifiers and hashes only.
// No password, session cookie, absolute file path or raw document is stored here.
type Journal struct {
	dir    string
	secret []byte
	scope  string
}
type Record struct {
	Version string `json:"v"`
	Digest  string `json:"hash"`
}

func journalAt(dir, endpoint, userID, projectID, base string) (Journal, error) {
	var j Journal
	if err := os.MkdirAll(filepath.Join(dir, "index"), 0700); err != nil {
		return j, errors.New("无法创建本机归集索引")
	}
	keypath := filepath.Join(dir, "device.key")
	secret, err := os.ReadFile(keypath)
	if os.IsNotExist(err) {
		secret = make([]byte, 32)
		if _, err = rand.Read(secret); err != nil {
			return j, err
		}
		keyfile, err := os.OpenFile(keypath, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0600)
		if err != nil {
			return j, errors.New("无法创建本机设备标识")
		}
		_, err = keyfile.Write(secret)
		endErr := keyfile.Close()
		if err != nil || endErr != nil {
			return j, errors.New("无法写入本机设备标识")
		}
	} else if err != nil || len(secret) != 32 {
		return j, errors.New("无法读取本机设备标识")
	}
	return Journal{
		dir:    filepath.Join(dir, "index"),
		secret: secret,
		scope:  strings.Join([]string{"v1.3", endpoint, userID, projectID, base, ""}, "\x00"),
	}, nil
}
func (j Journal) key(rel string) string {
	m := hmac.New(sha256.New, j.secret)
	fmt.Fprint(m, j.scope, filepath.ToSlash(rel))
	return "deskb11-" + hex.EncodeToString(m.Sum(nil))
}
func (j Journal) read(key string) (Record, error) {
	var r Record
	b, e := os.ReadFile(filepath.Join(j.dir, key+".json"))
	if os.IsNotExist(e) {
		return Record{}, nil
	}
	if e != nil || json.Unmarshal(b, &r) != nil || r.Version == "" || len(r.Digest) != 64 {
		return r, errors.New("本机索引无法读取，已停止更新这个文件")
	}
	return r, nil
}
func (j Journal) write(key string, r Record) error {
	f, err := os.CreateTemp(j.dir, ".nexus-*")
	msg := errors.New("文件已归集，本地索引写入失败，请检查磁盘后重试")
	if err != nil {
		return msg
	}
	defer os.Remove(f.Name())
	err = json.NewEncoder(f).Encode(r)
	if err == nil {
		err = f.Sync()
	}
	endErr := f.Close()
	if err != nil || endErr != nil || os.Rename(f.Name(), filepath.Join(j.dir, key+".json")) != nil {
		return msg
	}
	return nil
}
