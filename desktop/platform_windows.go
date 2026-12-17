//go:build windows

package main

import (
	"context"
	"errors"
	"runtime"
	"sync/atomic"
	"syscall"
	"unsafe"
)

// The Windows client uses only built-in APIs. The browser tab is a control
// surface; the tray icon remains visible while an authorized task runs.
var (
	shell    = syscall.NewLazyDLL("shell32.dll")
	user32   = syscall.NewLazyDLL("user32.dll")
	kernel32 = syscall.NewLazyDLL("kernel32.dll")
	ole      = syscall.NewLazyDLL("ole32.dll")

	shellExecute = shell.NewProc("ShellExecuteW")
	notify       = shell.NewProc("Shell_NotifyIconW")
	browse       = shell.NewProc("SHBrowseForFolderW")
	getPath      = shell.NewProc("SHGetPathFromIDListW")
	coInit       = ole.NewProc("CoInitializeEx")
	coRelease    = ole.NewProc("CoUninitialize")
	freePIDL     = ole.NewProc("CoTaskMemFree")
)

func ws(s string) *uint16 { p, _ := syscall.UTF16PtrFromString(s); return p }
func notice(s string) {
	user32.NewProc("MessageBoxW").Call(0, uintptr(unsafe.Pointer(ws(s))), uintptr(unsafe.Pointer(ws("脉络桌面助手 1.3"))), 0x30)
}
func openBrowser(url string) error {
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	result, _, _ := coInit.Call(0, 2)
	if int32(result) >= 0 {
		defer coRelease.Call()
	}
	v, _, _ := shellExecute.Call(0, uintptr(unsafe.Pointer(ws("open"))), uintptr(unsafe.Pointer(ws(url))), 0, 0, 1)
	if v <= 32 {
		notice("无法打开默认浏览器，请检查系统设置。")
		return errors.New("无法打开默认浏览器")
	}
	return nil
}
func hasPicker() bool { return true }

type browseInfo struct {
	Owner, Root     uintptr
	Display, Title  *uint16
	Flags           uint32
	Callback, Param uintptr
	Image           int32
}

func chooseDirectory(ctx context.Context) (string, error) {
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	result, _, _ := coInit.Call(0, 2)
	if int32(result) < 0 {
		return "", errors.New("无法调用系统对话框，请直接粘贴文件夹路径")
	}
	defer coRelease.Call()
	if ctx.Err() != nil {
		return "", ctx.Err()
	}
	var name, path [260]uint16
	info := browseInfo{Display: &name[0], Title: ws("选择企业授权的项目文件夹"), Flags: 0x51}
	pidl, _, _ := browse.Call(uintptr(unsafe.Pointer(&info)))
	runtime.KeepAlive(info)
	if pidl == 0 {
		return "", nil
	}
	defer freePIDL.Call(pidl)
	ok, _, _ := getPath.Call(pidl, uintptr(unsafe.Pointer(&path[0])))
	if ok == 0 {
		return "", errors.New("无法确认本机路径，请直接粘贴文件夹路径")
	}
	return syscall.UTF16ToString(path[:]), nil
}
func hasTray() bool { return true }

type point struct{ X, Y int32 }
type windowClass struct {
	Size, Style                        uint32
	Callback                           uintptr
	ClassExtra, WindowExtra            int32
	Instance, Icon, Cursor, Background uintptr
	Menu, Name                         *uint16
	SmallIcon                          uintptr
}
type message struct {
	Window  uintptr
	Code    uint32
	W, L    uintptr
	Time    uint32
	Point   point
	Private uint32
}
type trayData struct {
	Size                uint32
	Window              uintptr
	ID, Flags, Callback uint32
	Icon                uintptr
	Tooltip             [128]uint16
	State, Mask         uint32
	Info                [256]uint16
	Timeout             uint32
	Title               [64]uint16
	InfoFlags           uint32
	Guid                [16]byte
	Balloon             uintptr
}

const wmTray = 0x8000 + 76
const wmTimer = 0x0113
const wmClose = 0x10
const wmDestroy = 2

var runningWindows atomic.Pointer[localApp]
var tray trayData
var taskbarMessage uintptr
var lastPhase int = -1

func setTip(s string) {
	b, _ := syscall.UTF16FromString(s)
	copy(tray.Tooltip[:], b)
}
func winProc(hwnd, code, w, l uintptr) uintptr {
	a := runningWindows.Load()
	if a != nil {
		switch code {
		case wmTray:
			switch l {
			case 0x0203:
				go openBrowser(a.page())
			case 0x0205, 0x0202, 0x007B:
				popup(hwnd, a)
			}
			return 0
		case wmClose:
			user32.NewProc("DestroyWindow").Call(hwnd)
			return 0
		case wmDestroy:
			user32.NewProc("PostQuitMessage").Call(0)
			return 0
		case wmTimer:
			status := a.trayStatus()
			if status >= 0 && status != lastPhase {
				lastPhase = status
				setTip([]string{"脉络桌面助手 1.3", "脉络 1.3 · 已开启归集", "脉络 1.3 · 已暂停归集"}[status])
				notify.Call(1, uintptr(unsafe.Pointer(&tray)))
			}
			return 0
		}
		if taskbarMessage != 0 && code == taskbarMessage {
			notify.Call(0, uintptr(unsafe.Pointer(&tray)))
			return 0
		}
	}
	v, _, _ := user32.NewProc("DefWindowProcW").Call(hwnd, code, w, l)
	return v
}
func popup(hwnd uintptr, a *localApp) {
	menu, _, _ := user32.NewProc("CreatePopupMenu").Call()
	if menu == 0 {
		return
	}
	defer user32.NewProc("DestroyMenu").Call(menu)
	appendMenu := user32.NewProc("AppendMenuW")
	appendMenu.Call(menu, 0, 1, uintptr(unsafe.Pointer(ws("打开脉络桌面助手 1.3"))))
	s := a.trayStatus()
	if s == 1 || s == 2 {
		text := "暂停归集"
		if s == 2 {
			text = "继续归集"
		}
		appendMenu.Call(menu, 0, 2, uintptr(unsafe.Pointer(ws(text))))
	}
	appendMenu.Call(menu, 0x800, 0, 0)
	appendMenu.Call(menu, 0, 3, uintptr(unsafe.Pointer(ws("退出助手并停止归集"))))
	var pt point
	user32.NewProc("GetCursorPos").Call(uintptr(unsafe.Pointer(&pt)))
	user32.NewProc("SetForegroundWindow").Call(hwnd)
	id, _, _ := user32.NewProc("TrackPopupMenu").Call(menu, 0x0102, uintptr(pt.X), uintptr(pt.Y), 0, hwnd, 0)
	user32.NewProc("PostMessageW").Call(hwnd, 0, 0, 0)
	switch id {
	case 1:
		go openBrowser(a.page())
	case 2:
		go a.trayToggle()
	case 3:
		a.cancel()
	}
}
func browserTray(ctx context.Context, a *localApp) error {
	// main locked its OS thread before creating this Win32 message queue.
	failure := errors.New("无法显示系统托盘图标，为避免无界面运行，已退出助手")
	runningWindows.Store(a)
	defer runningWindows.Store(nil)
	instance, _, _ := kernel32.NewProc("GetModuleHandleW").Call(0)
	class := windowClass{Name: ws("NexusDesk13TrayV13"), Instance: instance, Callback: syscall.NewCallback(winProc)}
	class.Size = uint32(unsafe.Sizeof(class))
	atom, _, _ := user32.NewProc("RegisterClassExW").Call(uintptr(unsafe.Pointer(&class)))
	if atom == 0 {
		notice(failure.Error())
		return failure
	}
	defer user32.NewProc("UnregisterClassW").Call(atom, instance)
	hwnd, _, _ := user32.NewProc("CreateWindowExW").Call(0, atom, uintptr(unsafe.Pointer(ws("脉络桌面助手 1.3"))), 0, 0, 0, 0, 0, 0, 0, instance, 0)
	if hwnd == 0 {
		notice(failure.Error())
		return failure
	}
	icon, _, _ := user32.NewProc("LoadIconW").Call(instance, 1)
	if icon == 0 {
		icon, _, _ = user32.NewProc("LoadIconW").Call(0, 32512)
	}
	taskbarMessage, _, _ = user32.NewProc("RegisterWindowMessageW").Call(uintptr(unsafe.Pointer(ws("TaskbarCreated"))))
	tray = trayData{Window: hwnd, ID: 1, Flags: 7, Callback: wmTray, Icon: icon}
	tray.Size = uint32(unsafe.Sizeof(tray))
	setTip("脉络桌面助手 1.3")
	ok, _, _ := notify.Call(0, uintptr(unsafe.Pointer(&tray)))
	if ok == 0 {
		notice(failure.Error())
		return failure
	}
	defer notify.Call(2, uintptr(unsafe.Pointer(&tray)))
	user32.NewProc("SetTimer").Call(hwnd, 1, 1000, 0)
	go func() { <-ctx.Done(); user32.NewProc("PostMessageW").Call(hwnd, wmClose, 0, 0) }()
	var msg message
	get := user32.NewProc("GetMessageW")
	translate := user32.NewProc("TranslateMessage")
	dispatch := user32.NewProc("DispatchMessageW")
	for {
		rc, _, _ := get.Call(uintptr(unsafe.Pointer(&msg)), 0, 0, 0)
		if int32(rc) <= 0 {
			return nil
		}
		translate.Call(uintptr(unsafe.Pointer(&msg)))
		dispatch.Call(uintptr(unsafe.Pointer(&msg)))
	}
}
