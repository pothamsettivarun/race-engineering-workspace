"""Offline, byte-verified Stint data backups. Uses only the Python standard library."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import stat
import tempfile

DEFAULT_DATA = Path(__file__).resolve().parent / 'data'
FORMAT = 'stint-data-v1'


def _regular(path):
    meta = path.lstat()
    # Reject name-surrogate reparse points (including junctions) without
    # excluding ordinary OneDrive files that happen to have a cloud tag.
    if stat.S_ISLNK(meta.st_mode) or getattr(meta, 'st_reparse_tag', 0) & 0x20000000:
        raise ValueError(f'Cannot include a linked file or directory: {path}')
    if not (stat.S_ISDIR(meta.st_mode) or stat.S_ISREG(meta.st_mode)):
        raise ValueError(f'Unsupported file type: {path}')
    return meta


def _scan(root):
    if not stat.S_ISDIR(_regular(root).st_mode):
        raise ValueError(f'Expected a directory: {root}')
    folders, files = [], {}

    def visit(path):
        for item in sorted(path.iterdir(), key=lambda item:item.name):
            meta = _regular(item)
            name = item.relative_to(root).as_posix()
            if stat.S_ISDIR(meta.st_mode):
                folders.append(name)
                visit(item)
            else:
                files[name] = (meta.st_size, meta.st_mtime_ns, meta.st_ino)

    visit(root)
    return folders, files


def _destination(source, destination):
    destination = Path(destination).expanduser()
    if os.path.lexists(destination):
        raise ValueError(f'Choose a new directory. Nothing was replaced at {destination}.')
    destination = destination.resolve()
    if destination.is_relative_to(source.resolve()):
        raise ValueError('The destination must be outside the source directory.')
    destination.parent.mkdir(parents=True, exist_ok=True)
    return destination


def _checksum(path):
    with path.open('rb') as file:
        return hashlib.file_digest(file, 'sha256').hexdigest()


def _check_tree(root, manifest):
    folders, files = _scan(root)
    expected = manifest['files']
    if folders != manifest['folders'] or set(files) != set(expected):
        raise ValueError('Backup contents changed. A file or directory was added, removed or renamed.')
    # Only use paths enumerated on disk, never a path supplied by the manifest.
    for name, (length, _, _) in files.items():
        info = expected[name]
        if (not isinstance(info, dict) or info.get('bytes') != length or
                info.get('sha256') != _checksum(root/name)):
            raise ValueError(f'Backup verification failed for {name}.')
    if (folders, files) != _scan(root):
        raise ValueError('Files changed during verification. Close Stint and retry.')


def _copy(source, target):
    before = _scan(source)
    folders, files = before
    target.mkdir()
    for name in folders:
        (target/name).mkdir()
    manifest = {'format':FORMAT,'created_utc':datetime.now(timezone.utc).isoformat(),
                'folders':folders,'files':{}}
    for name, (length, modified, _) in files.items():
        original, copy = source/name, target/name
        _regular(original)
        checksum = hashlib.sha256()
        with original.open('rb') as reader, copy.open('xb') as writer:
            for block in iter(lambda:reader.read(1024*1024), b''):
                checksum.update(block)
                writer.write(block)
        # Keep run/index timestamps in their original order.
        os.utime(copy, ns=(modified,modified))
        manifest['files'][name] = {'bytes':length, 'sha256':checksum.hexdigest()}
    if before != _scan(source):
        raise ValueError('Source changed during the copy. Close Stint and retry.')
    return manifest


def _publish(staged, destination):
    if os.path.lexists(destination):
        raise ValueError('Destination appeared during the copy. No files were replaced.')
    staged.rename(destination)


def create(source, destination):
    source = Path(source).expanduser()
    _regular(source)
    destination = _destination(source,destination)
    with tempfile.TemporaryDirectory(prefix='.stint-copy-',dir=destination.parent) as temp:
        staged = Path(temp)/'backup'
        staged.mkdir()
        manifest = _copy(source,staged/'data')
        (staged/'manifest.json').write_text(json.dumps(manifest,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
        verified = verify(staged)
        if manifest != verified:
            raise ValueError('Manifest changed during the backup.')
        _publish(staged,destination)
    return manifest


def verify(backup):
    backup = Path(backup).expanduser()
    _regular(backup)
    path = backup/'manifest.json'
    _regular(path)
    manifest = json.loads(path.read_text(encoding='utf-8'))
    if (not isinstance(manifest,dict) or manifest.get('format') != FORMAT or
            not isinstance(manifest.get('files'),dict) or not isinstance(manifest.get('folders'),list)):
        raise ValueError('Expected a Stint backup folder with its original manifest.')
    _check_tree(backup/'data',manifest)
    return manifest


def restore(backup, destination):
    backup = Path(backup).expanduser()
    expected = verify(backup)
    destination = _destination(backup,destination)
    with tempfile.TemporaryDirectory(prefix='.stint-restore-',dir=destination.parent) as temp:
        staged = Path(temp)/'data'
        _copy(backup/'data',staged)
        _check_tree(staged,expected)
        _publish(staged,destination)
    return expected


def main(argv=None):
    parser = argparse.ArgumentParser(description='Close Stint first. Keep these private, unencrypted backups outside Git.')
    commands = parser.add_subparsers(dest='command',required=True)
    new = commands.add_parser('create',help='Copy and verify the data folder to a new backup directory.')
    new.add_argument('backup',type=Path)
    new.add_argument('--source',type=Path,default=DEFAULT_DATA,help='Stint data directory to copy.')
    check = commands.add_parser('verify',help='Read and check every file in a backup.')
    check.add_argument('backup',type=Path)
    recover = commands.add_parser('restore',help='Recover a backup into a new data directory.')
    recover.add_argument('backup',type=Path)
    recover.add_argument('destination',type=Path,help='New data folder. Existing paths are never replaced.')
    args = parser.parse_args(argv)
    try:
        if args.command == 'create':
            manifest = create(args.source,args.backup)
        elif args.command == 'restore':
            manifest = restore(args.backup,args.destination)
        else:
            manifest = verify(args.backup)
    except (OSError,ValueError) as exc:
        parser.exit(1,f'Backup operation failed: {exc}\n')
    files = manifest['files']
    print(f"Verified {len(files):,} files, {sum(entry['bytes'] for entry in files.values()):,} bytes.")
    if args.command == 'restore':
        print(f'Restored to {args.destination}. Review remote access settings before starting Stint.')
    elif args.command == 'create':
        print(f'Created {args.backup}. Keep this private backup outside Git.')
    return 0


if __name__=='__main__':
    raise SystemExit(main())
