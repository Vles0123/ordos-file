//go:build windows

package main

import (
	"os"
	"syscall"
)

// Windows directory junctions and cloud placeholders are reparse points.
func sameDevice(root, fi os.FileInfo) bool { return true }
func blockedLink(fi os.FileInfo) bool {
	stat, ok := fi.Sys().(*syscall.Win32FileAttributeData)
	return !ok || fi.Mode()&os.ModeSymlink != 0 || stat.FileAttributes&(syscall.FILE_ATTRIBUTE_REPARSE_POINT|syscall.FILE_ATTRIBUTE_SYSTEM|syscall.FILE_ATTRIBUTE_HIDDEN) != 0
}

// Windows FileInfo does not expose the hard-link count; check the actual
// opened handle as well, before reading any content.
func singleFile(f *os.File) bool {
	var info syscall.ByHandleFileInformation
	return syscall.GetFileInformationByHandle(syscall.Handle(f.Fd()), &info) == nil && info.NumberOfLinks == 1
}
