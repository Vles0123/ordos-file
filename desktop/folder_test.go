package main

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"testing"
)

func workdir(t *testing.T) string {
	t.Helper()
	base := os.TempDir()
	if runtime.GOOS == "darwin" && (strings.HasPrefix(base, "/private/var/") || strings.HasPrefix(base, "/var/")) {
		base = "/tmp"
	}
	d, err := os.MkdirTemp(base, "nexus-desk-test-")
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { os.RemoveAll(d) })
	return d
}
func folderFixture(t *testing.T, limit int64) (string, Folder) {
	t.Helper()
	base := workdir(t)
	path := filepath.Join(base, "青禾项目")
	if err := os.Mkdir(path, 0700); err != nil {
		t.Fatal(err)
	}
	f, err := safeFolder(path, limit)
	if err != nil {
		t.Fatal(err)
	}
	return base, f
}
func write(t *testing.T, p string, b []byte) {
	t.Helper()
	if err := os.MkdirAll(filepath.Dir(p), 0700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(p, b, 0600); err != nil {
		t.Fatal(err)
	}
}
func digest(b []byte) string { d := sha256.Sum256(b); return hex.EncodeToString(d[:]) }

func TestFolderLimitAndLinks(t *testing.T) {
	base, f := folderFixture(t, 100)
	for _, p := range []string{"说明.md", "出货/合同.DOCX", "~$合同.docx", "空白.xlsx", "cache/图片.png", "passwords/文件.txt", "密钥/文件.txt", "用户密码.xlsx", ".env", ".hidden/说明.txt", "主程序.exe", "凭证.pem", "临时文档.txt.tmp", "超限.pdf"} {
		b := []byte("fixtures")
		if p == "空白.xlsx" {
			b = nil
		}
		if p == "超限.pdf" {
			b = make([]byte, 101)
		}
		write(t, filepath.Join(f.Path, p), b)
	}
	outer := filepath.Join(base, "outside.txt")
	write(t, outer, []byte("forbidden"))
	if runtime.GOOS != "windows" {
		if err := os.Symlink(outer, filepath.Join(f.Path, "链接.txt")); err != nil {
			t.Fatal(err)
		}
		if err := os.Link(outer, filepath.Join(f.Path, "副本.txt")); err != nil {
			t.Fatal(err)
		}
		if err := os.Symlink(base, filepath.Join(f.Path, "循环目录")); err != nil {
			t.Fatal(err)
		}
	}
	entries, preview, err := f.scan(t.Context())
	if err != nil {
		t.Fatal(err)
	}
	if preview.Files != 2 || preview.Size != 16 || preview.Oversize != 1 || preview.Unreadable != 0 || len(entries) != 2 || preview.Skipped < 11 {
		t.Fatalf("unexpected scope: %+v", preview)
	}
	for _, it := range entries {
		file, err := f.open(it)
		if err != nil {
			t.Fatal(err)
		}
		hash, err := fileSHA(t.Context(), file, it)
		file.Close()
		if err != nil || hash != digest([]byte("fixtures")) {
			t.Fatalf("hash %v %s", err, hash)
		}
	}
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	if _, _, e := f.scan(ctx); !errors.Is(e, context.Canceled) {
		t.Fatalf("expected cancellation, got %v", e)
	}
}

func TestDeniedScopes(t *testing.T) {
	base, f := folderFixture(t, 100)
	for _, name := range []string{".hidden", "Documents", "Desktop", "Downloads", "密码", "AppData", "xwechat_files", "备份", "Wechat Files", ".ssh", "secret-key", "应用.app"} {
		candidate := filepath.Join(base, name)
		if err := os.Mkdir(candidate, 0700); err != nil {
			t.Fatal(err)
		}
		if _, err := safeFolder(candidate, 100); err == nil {
			t.Errorf("accepted %s", name)
		}
	}
	for _, path := range []string{"", "relative", string(filepath.Separator), f.Path + "\x00"} {
		if _, err := safeFolder(path, 100); err == nil {
			t.Errorf("accepted %q", path)
		}
	}
	for _, name := range []string{"~$a.xls", "a.pdf.tmp", ".隐藏.txt", "认证\n记录.md", "a\u202eb.pdf", "a\\b.md", "账户密码.xlsx", strings.Repeat("分", 80) + ".md", "安装包.exe", "客户.pdf~"} {
		if allowedFile(name) {
			t.Errorf("accepted %q", name)
		}
	}
	if runtime.GOOS == "windows" {
		return
	}
	indirect := filepath.Join(base, "indir")
	if err := os.Symlink(f.Path, indirect); err != nil {
		t.Fatal(err)
	}
	if err := os.Mkdir(filepath.Join(f.Path, "sub"), 0700); err != nil {
		t.Fatal(err)
	}
	for _, candidate := range []string{indirect, filepath.Join(indirect, "sub")} {
		if _, err := safeFolder(candidate, 100); err == nil {
			t.Errorf("accepted symlink path %s", candidate)
		}
	}
}

func TestReplacedFileOrFolder(t *testing.T) {
	_, f := folderFixture(t, 100)
	full := filepath.Join(f.Path, "资料.txt")
	write(t, full, []byte("old"))
	entries, _, err := f.scan(t.Context())
	if err != nil || len(entries) != 1 {
		t.Fatal(err)
	}
	if err := os.Rename(full, full+".old"); err != nil {
		t.Fatal(err)
	}
	write(t, full, []byte("new"))
	if _, e := f.open(entries[0]); !errors.Is(e, errChanged) {
		t.Fatalf("opened replacement: %v", e)
	}
	if err := os.Rename(f.Path, f.Path+"-old"); err != nil {
		t.Fatal(err)
	}
	write(t, full, []byte("unrelated"))
	if _, _, e := f.scan(t.Context()); !errors.Is(e, errUnavailable) {
		t.Fatalf("directory swap accepted: %v", e)
	}
}

func TestDepthAndJournal(t *testing.T) {
	base, f := folderFixture(t, 100)
	write(t, filepath.Join(f.Path, strings.Repeat("sub/", maxDepth+1), "a.txt"), []byte("a"))
	if _, _, e := f.scan(t.Context()); !errors.Is(e, errTooMany) {
		t.Fatalf("deep tree accepted: %v", e)
	}
	dir := filepath.Join(base, "storage")
	open := func(u, p, root string) Journal {
		j, err := journalAt(dir, "http://localhost:18736", u, p, root)
		if err != nil {
			t.Fatal(err)
		}
		return j
	}
	j := open("u1", "p1", f.Path)
	k := j.key("子目录/资料.md")
	if !idPattern.MatchString(k) || strings.Contains(k, "资料") {
		t.Fatal("bad key")
	}
	want := Record{Version: "v2", Digest: digest([]byte("text"))}
	if err := j.write(k, want); err != nil {
		t.Fatal(err)
	}
	reloaded := open("u1", "p1", f.Path)
	r, err := reloaded.read(k)
	if err != nil || r != want || k != reloaded.key("子目录/资料.md") {
		t.Fatal("journal unavailable across runs")
	}
	for _, other := range []Journal{open("u2", "p1", f.Path), open("u1", "p2", f.Path), open("u1", "p1", "other")} {
		if other.key("子目录/资料.md") == k {
			t.Fatal("scope collision")
		}
	}
	if j.key("资料.md") == k {
		t.Fatal("path collision")
	}
	raw, _ := os.ReadFile(filepath.Join(j.dir, k+".json"))
	if strings.Contains(string(raw), f.Path) || strings.Contains(string(raw), "资料") || strings.Contains(string(raw), "localhost") {
		t.Fatal("path or endpoint leaked")
	}
	write(t, filepath.Join(j.dir, k+".json"), []byte("{"))
	if _, err := j.read(k); err == nil {
		t.Fatal("accepted corrupt index")
	}
}
