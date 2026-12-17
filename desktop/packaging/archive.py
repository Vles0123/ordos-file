"""Archive app bundles with Unicode names, Unix modes and no host metadata."""
import gzip
import io
import sys
import tarfile
import zipfile
from pathlib import Path

root, dest = [Path(s) for s in sys.argv[1:]]
members = {}
for source in sorted(root.rglob('*')):
    if source.is_symlink():
        raise ValueError('unexpected link in release')
    if not source.is_file():
        continue
    rel=source.relative_to(root.parent)
    if any(p.startswith('.') for p in rel.parts):
        raise ValueError('unexpected hidden file in release')
    is_program = source.name in {'NexusDesk13', 'NexusDesk13.exe', 'nexus-desk-13'}
    members[rel.as_posix()] = (source.read_bytes(), 0o755 if is_program else 0o644)

sample = root.name + '/示例工作目录/青禾牧场到货计划.docx'
assert sample in members
if dest.name.endswith('.zip'):
    with zipfile.ZipFile(dest,'x') as archive:
        for name,(data,mode) in members.items():
            entry=zipfile.ZipInfo(name,(2026,12,16,12,0,0))
            entry.create_system=3
            entry.external_attr=(0o100000|mode)<<16
            archive.writestr(entry,data,compress_type=zipfile.ZIP_DEFLATED,compresslevel=8)
    with zipfile.ZipFile(dest) as archive:
        assert archive.testzip() is None
        assert set(archive.namelist())==set(members)
        for entry in archive.infolist():
            data, mode = members[entry.filename]
            if not entry.filename.isascii():
                assert entry.flag_bits&0x800
            assert entry.external_attr>>16&0o777 == mode
            assert archive.read(entry)==data
elif dest.name.endswith('.tar.gz'):
    with gzip.GzipFile(filename=str(dest),mode='xb',mtime=0) as raw:
        with tarfile.open(fileobj=raw,mode='w',format=tarfile.PAX_FORMAT) as archive:
            for name,(data,mode) in members.items():
                entry=tarfile.TarInfo(name)
                entry.mode=mode
                entry.size=len(data)
                entry.mtime=1797422400
                archive.addfile(entry,io.BytesIO(data))
    with tarfile.open(dest,'r:gz') as archive:
        assert set(archive.getnames())==set(members)
        for entry in archive.getmembers():
            data, mode = members[entry.name]
            assert entry.mode == mode
            assert archive.extractfile(entry).read()==data
else:
    raise ValueError('unsupported archive')
print('Checked UTF-8 paths, executable modes and file contents',dest.name)
