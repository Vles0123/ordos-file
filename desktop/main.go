package main

import (
	"context"
	"errors"
	"flag"
	"fmt"
	"net"
	"net/http"
	"os"
	"os/signal"
	"runtime"
	"syscall"
	"time"
)

func main() {
	runtime.LockOSThread()
	noOpen := flag.Bool("no-open", false, "仅启动本机控制页，在终端显示临时地址")
	smoke := flag.Bool("smoke-test", false, "启动并核验本机桌面窗口，然后退出")
	version := flag.Bool("version", false, "显示版本")
	flag.Parse()
	if *version {
		fmt.Println("Nexus Desk 1.2 / 脉络桌面助手 1.2.0", runtime.GOOS, runtime.GOARCH)
		return
	}
	if err := run(*noOpen, *smoke); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}
func run(noOpen, smoke bool) error {
	dir, err := configurationDir()
	if err != nil {
		return err
	}
	l, err := net.Listen("tcp4", "127.0.0.1:0")
	if err != nil {
		return errors.New("本机控制页无法启动，请检查回环网络")
	}
	ctx, cancel := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer cancel()
	app := newApp(l.Addr().String(), dir, nativeWindow && !noOpen, cancel)
	app.manual = noOpen
	srv := &http.Server{Handler: app, ReadHeaderTimeout: 6 * time.Second, ReadTimeout: 15 * time.Second, IdleTimeout: 30 * time.Second, MaxHeaderBytes: 32 << 10,
		BaseContext: func(_ net.Listener) context.Context { return ctx }}
	done := make(chan error, 1)
	go func() {
		err := srv.Serve(l)
		if errors.Is(err, http.ErrServerClosed) {
			err = nil
		}
		done <- err
		cancel()
	}()
	if noOpen {
		fmt.Println("脉络桌面助手 1.2，仅限本机访问。请勿转发临时控制地址，按 Ctrl+C 退出。")
		fmt.Println(app.page())
		<-ctx.Done()
	} else {
		err = showWindow(ctx, app, smoke)
		cancel()
	}
	// Stop scanning, interrupt in-flight requests, and invalidate the login.
	app.cleanup()
	shutdown, stop := context.WithTimeout(context.Background(), 2*time.Second)
	defer stop()
	if srv.Shutdown(shutdown) != nil {
		_ = srv.Close()
	}
	return errors.Join(err, <-done)
}
