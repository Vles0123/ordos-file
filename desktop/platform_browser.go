//go:build !darwin || !cgo

package main

import (
	"context"
	"errors"
	"fmt"
	"time"
)

const nativeWindow = false

func showWindow(ctx context.Context, app *localApp, smoke bool) error {
	if smoke {
		return errors.New("此平台可用 --no-open 进行浏览器联调")
	}
	// Only the loopback control URL is passed to an OS browser launcher.
	if err := openBrowser(app.page()); err != nil {
		return err
	}
	if hasTray() {
		return browserTray(ctx, app)
	}
	fmt.Println("脉络桌面助手 1.2 正在运行。按 Ctrl+C 或页面的“退出助手”结束。")
	ticker := time.NewTicker(15 * time.Second)
	defer ticker.Stop()
	for {
		select {
		case <-ctx.Done():
			return nil
		case <-ticker.C:
			// No tray on this desktop: closing the only control surface also stops
			// the assistant, even if the browser exits abruptly.
			if time.Now().Unix()-app.lastActivity.Load() > 180 {
				return nil
			}
		}
	}
}
