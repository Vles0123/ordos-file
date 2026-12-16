//go:build !windows && (!darwin || !cgo)

package main

import (
	"context"
	"errors"
	"os/exec"
	"runtime"
	"strings"
)

func openBrowser(address string) error {
	program := "xdg-open"
	if runtime.GOOS == "darwin" {
		program = "open"
	}
	c := exec.Command(program, address)
	if err := c.Start(); err != nil {
		return errors.New("无法调用本机浏览器，请从终端使用 --no-open")
	}
	go c.Wait()
	return nil
}
func hasPicker() bool {
	if _, err := exec.LookPath("zenity"); err == nil {
		return true
	}
	_, err := exec.LookPath("kdialog")
	return err == nil
}
func chooseDirectory(ctx context.Context) (string, error) {
	var cmd *exec.Cmd
	if _, err := exec.LookPath("zenity"); err == nil {
		cmd = exec.CommandContext(ctx, "zenity", "--file-selection", "--directory", "--title=选择企业授权的项目文件夹")
	} else if _, err := exec.LookPath("kdialog"); err == nil {
		cmd = exec.CommandContext(ctx, "kdialog", "--getexistingdirectory", ".", "--title", "选择企业授权的项目文件夹")
	} else {
		return "", errors.New("当前系统未提供图形目录选择器，请粘贴文件夹绝对路径")
	}
	b, err := cmd.Output()
	if err != nil {
		return "", nil
	}
	return strings.TrimSuffix(string(b), "\n"), nil
}
func hasTray() bool                                { return false }
func browserTray(context.Context, *localApp) error { return nil }
