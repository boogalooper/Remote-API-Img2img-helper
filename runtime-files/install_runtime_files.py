"""Install the Remote API runtime payload without replacing user-edited cards."""
from pathlib import Path
import hashlib
import json
import os
import sys
import tempfile

FILES = ('api-img2img.pyw', 'install_runtime_files.py')
DIRECTORIES = ('state', 'tmp/generation')
MANIFEST = 'card-defaults.json'
MIGRATION = 'runtime-data-migrated.json'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def write_checked(destination, data):
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix='.' + destination.name + '.', suffix='.new', dir=destination.parent)
    staged = Path(name)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data)
        if staged.read_bytes() != data:
            raise OSError(f'Copy verification failed: {destination}')
        os.replace(staged, destination)
    finally:
        staged.unlink(missing_ok=True)


def copy_checked(source, destination):
    if source.resolve() != destination.resolve():
        write_checked(destination, source.read_bytes())


def card_files(folder):
    return sorted(p for p in folder.rglob('*.json') if p.is_file())


def install_cards(payload, root):
    source, target = payload / 'cards', root / 'cards'
    if source.resolve() == target.resolve():
        return
    for name in ('providers', 'models'):
        if not card_files(source / name):
            raise ValueError(f'Incomplete card payload: {source / name}')
    files = card_files(source)
    # Validate the entire incoming payload before writing any file.
    incoming = {}
    for path in files:
        data = path.read_bytes()
        if not isinstance(json.loads(data.decode('utf-8-sig')), dict):
            raise ValueError(f'Invalid bundled card: {path}')
        incoming[path.relative_to(source).as_posix()] = data
    manifest = root / MANIFEST
    previous = json.loads(manifest.read_text(encoding='utf-8')) if manifest.is_file() else {}
    if not isinstance(previous, dict):
        raise ValueError(f'Invalid card manifest: {manifest}')
    current = dict(previous)
    for name, data in incoming.items():
        dest = target / name
        new_hash = digest(data)
        if not dest.exists() or digest(dest.read_bytes()) in (previous.get(name), new_hash):
            write_checked(dest, data)
            current[name] = new_hash
        else:
            print(f'Keeping customized card: {name}')
    write_checked(manifest, (json.dumps(current, indent=2, sort_keys=True) + '\n').encode('utf-8'))


def migrate_preferences(root):
    for name in DIRECTORIES:
        (root / name).mkdir(parents=True, exist_ok=True)
    marker = root / MIGRATION
    if marker.is_file():
        return
    local = os.environ.get('LOCALAPPDATA')
    if local:
        legacy = Path(local) / 'JazzyScripts' / 'Remote API img2img helper' / 'state' / 'translation.json'
        target = root / 'state' / 'translation.json'
        if legacy.is_file() and not target.exists():
            copy_checked(legacy, target)
            print('Preserved translation preferences.')
    write_checked(marker, b'{"completed": true}\n')


def restore_legacy_venv(root):
    legacy = root.parent / 'venv.legacy'
    if not legacy.is_dir():
        return
    for name in (MANIFEST, MIGRATION, 'state/translation.json', 'remote-api-img2img.log',
                 'remote-api-img2img.log.1', 'remote-api-img2img.log.2'):
        source = legacy / name
        if source.is_file():
            copy_checked(source, root / name)
    for source in (legacy / 'cards').rglob('*'):
        if source.is_file():
            copy_checked(source, root / source.relative_to(legacy))
    print(f'Preserved provider and model cards and translation preferences from: {legacy}')


def install(payload, root, installer):
    for name in FILES:
        if not (payload / name).is_file():
            raise FileNotFoundError(payload / name)
    root.mkdir(parents=True, exist_ok=True)
    restore_legacy_venv(root)
    install_cards(payload, root)
    migrate_preferences(root)
    for name in FILES:
        copy_checked(payload / name, root / name)
    copy_checked(installer, root / 'install_runtime.bat')
    for source in (payload / 'README.md', payload.parent / 'README.md'):
        if source.is_file():
            copy_checked(source, root / 'README.md')
            break
    print(f'Runtime code installed: {root}')


def self_test(root):
    for name in FILES:
        path = root / name
        compile(path.read_bytes(), str(path), 'exec')
    for name in ('providers', 'models'):
        if not card_files(root / 'cards' / name):
            raise ValueError(f'Missing cards: {name}')
    for name in DIRECTORIES:
        if not (root / name).is_dir():
            raise FileNotFoundError(root / name)
    print('OK - runtime sources and provider/model card folders')


if __name__ == '__main__':
    try:
        if len(sys.argv) == 3 and sys.argv[1] == '--self-test':
            self_test(Path(sys.argv[2]))
        elif len(sys.argv) == 4:
            install(*(Path(value) for value in sys.argv[1:]))
        else:
            raise ValueError('Expected payload, venv and installer paths.')
    except Exception as exc:
        print(f'[ERROR] {exc}', file=sys.stderr)
        raise SystemExit(1)
