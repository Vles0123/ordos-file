//go:build ignore

// Build an AMD64 resource-only COFF object for the existing Go linker.
// Only the app icon and asInvoker manifest are embedded. No external package
// or Windows SDK is required. -verify checks every linked image byte and RVA.
package main

import (
	"bytes"
	"debug/pe"
	"encoding/binary"
	"flag"
	"fmt"
	"os"
	"path/filepath"
)

const manifest = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<assembly manifestVersion="1.0" xmlns="urn:schemas-microsoft-com:asm.v1">
 <assemblyIdentity type="win32" name="Nexus.Desk.V13" version="1.3.0.0" processorArchitecture="amd64"/>
 <description>Nexus Desk 1.3</description>
 <trustInfo xmlns="urn:schemas-microsoft-com:asm.v3"><security><requestedPrivileges>
  <requestedExecutionLevel level="asInvoker" uiAccess="false"/>
 </requestedPrivileges></security></trustInfo>
 <compatibility xmlns="urn:schemas-microsoft-com:compatibility.v1"><application><supportedOS Id="{8e0f7a12-bfb3-4fe8-b9a5-48fd50a15a9a}"/></application></compatibility>
 <application xmlns="urn:schemas-microsoft-com:asm.v3"><windowsSettings>
  <longPathAware xmlns="http://schemas.microsoft.com/SMI/2016/WindowsSettings">true</longPathAware>
  <dpiAware xmlns="http://schemas.microsoft.com/SMI/2005/WindowsSettings">true</dpiAware>
 </windowsSettings></application>
</assembly>`

type tree struct {
	id       uint32
	children []tree
	data     []byte
}

func fail(err error) {
	if err != nil {
		panic(err)
	}
}
func binaryWrite(b *bytes.Buffer, v any) { fail(binary.Write(b, binary.LittleEndian, v)) }
func resources(dir string) ([]byte, []uint32) {
	icons := tree{id: 3}
	group := new(bytes.Buffer)
	sizes := []int{16, 24, 32, 48, 64, 128, 256}
	binaryWrite(group, []uint16{0, 1, uint16(len(sizes))})
	for i, px := range sizes {
		body, err := os.ReadFile(filepath.Join(dir, fmt.Sprintf("win-%d.png", px)))
		fail(err)
		group.Write([]byte{byte(px), byte(px), 0, 0})
		binaryWrite(group, []uint16{1, 32})
		binaryWrite(group, uint32(len(body)))
		binaryWrite(group, uint16(i+1))
		icons.children = append(icons.children, tree{id: uint32(i + 1), children: []tree{{id: 0, data: body}}})
	}
	root := tree{children: []tree{
		icons,
		{id: 14, children: []tree{{id: 1, children: []tree{{id: 0, data: group.Bytes()}}}}},
		{id: 24, children: []tree{{id: 1, children: []tree{{id: 0, data: []byte(manifest)}}}}},
	}}
	var buf bytes.Buffer
	var fixups []uint32
	var build func(v tree)
	build = func(v tree) {
		if v.data != nil {
			fixups = append(fixups, uint32(buf.Len()))
			binaryWrite(&buf, []uint32{uint32(buf.Len() + 16), uint32(len(v.data)), 0, 0})
			buf.Write(v.data)
			for buf.Len()%4 != 0 {
				buf.WriteByte(0)
			}
			return
		}
		binaryWrite(&buf, []uint32{0, 0, 0, uint32(len(v.children)) << 16})
		base := buf.Len()
		buf.Write(make([]byte, len(v.children)*8))
		for n, sub := range v.children {
			offset := uint32(buf.Len())
			if sub.data == nil {
				offset |= 0x80000000
			}
			binary.LittleEndian.PutUint32(buf.Bytes()[base+8*n:], sub.id)
			binary.LittleEndian.PutUint32(buf.Bytes()[base+8*n+4:], offset)
			build(sub)
		}
	}
	build(root)
	return buf.Bytes(), fixups
}
func main() {
	icons := flag.String("icons", "", "folder containing win-N.png")
	out := flag.String("out", "", "output .syso")
	verify := flag.String("verify", "", "check resource data in linked .exe")
	flag.Parse()
	data, fixups := resources(*icons)
	if *verify != "" {
		f, err := pe.Open(*verify)
		fail(err)
		defer f.Close()
		section := f.Section(".rsrc")
		if section == nil || f.FileHeader.Machine != pe.IMAGE_FILE_MACHINE_AMD64 {
			panic("missing amd64 resources")
		}
		actual, err := section.Data()
		fail(err)
		for _, off := range fixups {
			p := data[off:]
			binary.LittleEndian.PutUint32(p, binary.LittleEndian.Uint32(p)+section.VirtualAddress)
		}
		if !bytes.HasPrefix(actual, data) {
			panic("unexpected icon data or resource relocation")
		}
		fmt.Println("Windows icon and manifest verified")
		return
	}
	var buf bytes.Buffer
	name := [8]byte{'.', 'r', 's', 'r', 'c'}
	relocStart := 60 + uint32(len(data))
	header := pe.FileHeader{Machine: pe.IMAGE_FILE_MACHINE_AMD64, NumberOfSections: 1, PointerToSymbolTable: relocStart + 10*uint32(len(fixups)), NumberOfSymbols: 1}
	section := pe.SectionHeader32{Name: name, SizeOfRawData: uint32(len(data)), PointerToRawData: 60, PointerToRelocations: relocStart, NumberOfRelocations: uint16(len(fixups)), Characteristics: 0x40300040}
	binaryWrite(&buf, header)
	binaryWrite(&buf, section)
	buf.Write(data)
	for _, off := range fixups {
		binaryWrite(&buf, pe.Reloc{VirtualAddress: off, SymbolTableIndex: 0, Type: 3})
	}
	binaryWrite(&buf, pe.COFFSymbol{Name: name, SectionNumber: 1, StorageClass: 3})
	binaryWrite(&buf, uint32(4))
	fail(os.WriteFile(*out, buf.Bytes(), 0644))
}
