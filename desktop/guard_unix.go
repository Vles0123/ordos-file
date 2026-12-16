//go:build !windows

package main

import (
	"os"
	"syscall"
)

func sameDevice(root, fi os.FileInfo) bool {
	a, aok := root.Sys().(*syscall.Stat_t)
	b, bok := fi.Sys().(*syscall.Stat_t)
	return aok && bok && a.Dev == b.Dev
}
func blockedLink(fi os.FileInfo) bool {
	stat, ok := fi.Sys().(*syscall.Stat_t)
	return fi.Mode()&os.ModeSymlink != 0 || !ok || (!fi.IsDir() && stat.Nlink > 1)
}

// On Unix the count is already available in FileInfo and checked by blockedLink.
func singleFile(f *os.File) bool { return true }
