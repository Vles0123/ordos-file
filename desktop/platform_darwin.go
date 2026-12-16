//go:build darwin && cgo

package main

/*
#cgo CFLAGS: -mmacosx-version-min=13.0
#cgo LDFLAGS: -framework Cocoa -framework WebKit -mmacosx-version-min=13.0
#include <stdlib.h>
int nexusDeskMain(const char *url, int probe);
char *nexusPick(void);
*/
import "C"

import (
	"context"
	"errors"
	"sync/atomic"
	"unsafe"
)

const nativeWindow = true

type macRuntime struct {
	app *localApp
	ctx context.Context
}

var activeMac atomic.Pointer[macRuntime]

func showWindow(ctx context.Context, app *localApp, probe bool) error {
	activeMac.Store(&macRuntime{app, ctx})
	defer activeMac.Store(nil)
	u := C.CString(app.page())
	defer C.free(unsafe.Pointer(u))
	var check C.int
	if probe {
		check = 1
	}
	if C.nexusDeskMain(u, check) != 0 {
		return errors.New("未能启动桌面窗口或页面未就绪")
	}
	return nil
}
func hasPicker() bool { return activeMac.Load() != nil }
func chooseDirectory(ctx context.Context) (string, error) {
	if ctx.Err() != nil || !hasPicker() {
		return "", errors.New("请粘贴本机文件夹路径")
	}
	result := C.nexusPick()
	if result == nil {
		return "", nil
	}
	defer C.free(unsafe.Pointer(result))
	return C.GoString(result), nil
}

//export NexusDeskStatus
func NexusDeskStatus() C.int {
	active := activeMac.Load()
	if active == nil || active.ctx.Err() != nil {
		return -2
	}
	return C.int(active.app.trayStatus())
}

//export NexusDeskToggle
func NexusDeskToggle() {
	if active := activeMac.Load(); active != nil {
		go active.app.trayToggle()
	}
}
