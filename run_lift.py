"""Produce a version-locked PCRecomp build from a local Windows game disc."""
import argparse
import hashlib
import io
from importlib.util import find_spec
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parent
PROFILE = json.loads((ROOT / 'profile.json').read_text(encoding='utf-8'))
PIN = 'a21419f672449b719a658c2edcc6c2bac198eaab'
ARCHIVE = '6e5dd443c589c2decff9e7ad4af66bdfbf7ba33141d1779d86fddfe236ae7d61'
URL = 'https://codeload.github.com/sp00nznet/pcrecomp/zip/' + PIN


def fail(message):
    raise SystemExit(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def dump(path, obj):
    path.write_text(json.dumps(obj, indent=2, sort_keys=True) + '\n', encoding='utf-8')


def external(path):
    path = path.expanduser().resolve()
    if path.is_relative_to(ROOT) or any((p / '.git').exists() for p in (path, *path.parents)):
        fail('Choose a private work directory outside all Git checkouts.')
    return path


def get_toolkit(work, archive):
    # Unpack only this exact public toolkit. Never retrieve a game.
    if archive:
        data = archive.read_bytes()
    else:
        print('Fetching sp00nznet/pcrecomp ' + PIN, flush=True)
        with urllib.request.urlopen(URL, timeout=45) as response:
            data = response.read(32 * 1024 * 1024)
    if digest(data) != ARCHIVE:
        fail('Unexpected PCRecomp archive checksum. Check the pinned commit and ZIP.')
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        z.extractall(work)
    return work / ('pcrecomp-' + PIN)


def read_disc(stream):
    import pycdlib
    iso = pycdlib.PyCdlib()
    iso.open_fp(stream)
    try:
        name = '/SETUP/' + PROFILE['exe'].upper() + ';1'
        if iso.get_record(iso_path=name).data_length != PROFILE['size']:
            fail('Disc contains a different executable size.')
        out = io.BytesIO()
        iso.get_file_from_iso_fp(out, iso_path=name)
        return out.getvalue()
    finally:
        iso.close()


def get_input(source, work):
    if source.is_dir():
        source = next((p for p in [source / 'setup' / PROFILE['exe'], source / PROFILE['exe']]
                       if p.is_file()), source)
    ext = source.suffix.lower()
    if ext == '.zip':
        with zipfile.ZipFile(source) as z:
            images = [i for i in z.infolist() if i.filename.lower().endswith('.iso')]
            if len(images) != 1 or images[0].file_size > 900 * 1024**2:
                fail('Supply a single CD image, or a ZIP containing one CD image.')
            with tempfile.TemporaryFile(dir=work) as disc, z.open(images[0]) as f:
                shutil.copyfileobj(f, disc, 1024 * 1024)
                disc.seek(0)
                data = read_disc(disc)
    elif ext == '.iso':
        with source.open('rb') as f:
            data = read_disc(f)
    elif ext == '.exe':
        with source.open('rb') as f:
            data = f.read(PROFILE['size'] + 1)
    else:
        fail('Supply the original game EXE, disc folder, ISO, or zipped ISO.')
    if len(data) != PROFILE['size'] or digest(data) != PROFILE['sha256']:
        fail('Wrong game or unsupported revision. Expected ' + PROFILE['sha256'])
    return data


def generate(gen, entries, pe):
    def write(name, data):
        (gen / name).write_text(data, encoding='ascii', newline='\n')
    write('recomp_funcs.h', '#pragma once\n#include <stdint.h>\n' +
          ''.join(f'void sub_{va:08X}(void);\n' for va in entries))
    write('recomp_dispatch.c',
          '#include "recomp_types.h"\n#include "recomp_funcs.h"\n'
          'const recomp_dispatch_entry_t recomp_dispatch_table[] = {\n' +
          ''.join(f'    {{0x{va:08X}u, sub_{va:08X}}},\n' for va in entries) +
          '};\nconst uint32_t recomp_dispatch_count = %du;\n' % len(entries))
    p = PROFILE
    smk = [i.name.decode('ascii') for dll in pe.DIRECTORY_ENTRY_IMPORT
           if dll.dll.lower() == b'smackw32.dll' for i in dll.imports]
    if not smk or not all(s.startswith('_Smack') and s.replace('@','').replace('_','').isalnum()
                          for s in smk):
        fail('Unexpected video imports.')
    header = ['#pragma once', '#define GAME_ID "%s"' % p['id'],
              '#define GAME_FILE "input\\\\%s"' % p['exe'],
              '#define GAME_SHA "%s"' % p['sha256'],
              '#define IMAGE_BASE 0x%08Xu' % pe.OPTIONAL_HEADER.ImageBase,
              '#define NUM_ENTRIES %du' % len(entries)]
    for key in ('entry', 'winmain', 'dirty', 'rows', 'flag'):
        header.append(f'#define GAME_{key.upper()} 0x{p[key]:X}u')
    header.append('static const uint32_t probes[] = {' +
                  ', '.join(f'0x{x:X}u' for x in p['probes']) + '};')
    header.append('static native32_shim_t video_imports[] = {')
    header += ['    {"%s", video_unavailable, 0},' % s for s in smk]
    write('profile.h', '\n'.join(header + ['};', '']))


def lift(work, kit, exe):
    import pefile
    from capstone import __version__ as cap_version
    sys.path[:0] = [str(kit / 'tools' / d) for d in ('lift', 'pe')]
    from drive32 import lift_image
    pe = pefile.PE(str(exe))
    opt = pe.OPTIONAL_HEADER
    if pe.FILE_HEADER.Machine != 0x14c or opt.ImageBase + opt.AddressOfEntryPoint != PROFILE['entry']:
        fail('Unexpected architecture or entry point.')
    catalog = work / 'catalog.json'
    seeds = work / 'rtti-seeds.json'
    for script, args in [('cpp/rtti.py', ['-o', work / 'rtti.json', '--seeds', seeds]),
                         ('disasm/disasm32.py', ['-o', catalog, '--seed-functions', seeds])]:
        if script.startswith('disasm/'):
            rtti = json.loads(seeds.read_text(encoding='utf-8'))
            dispatch_seeds = work / 'seeds.json'
            dump(dispatch_seeds, sorted(set(rtti + PROFILE['startup_seeds'])))
            args[-1] = dispatch_seeds
        subprocess.run([sys.executable, kit / 'tools' / script, exe, *args],
                       check=True, cwd=work, timeout=240)
    gen = work / 'gen'
    gen.mkdir()
    roots = [PROFILE['entry'], PROFILE['winmain'], *PROFILE['probes'], *PROFILE['startup_seeds']]
    # drive32 owns only this never-used child of a newly created work tree.
    dest = gen / 'chunks'
    if dest.exists() or dest.is_symlink():
        fail('Expected a fresh output path.')
    stats, entries = lift_image(str(exe), str(catalog), str(dest), seeds=roots)
    info = json.loads(catalog.read_text(encoding='utf-8'))
    result = dict(game=PROFILE['id'], sha256=PROFILE['sha256'], pcrecomp=PIN,
                  capstone=cap_version, pefile=pefile.__version__,
                  imports=info['iat_count'], catalog=info['stats'],
                  dispatch=len(entries), lift=stats)
    dump(work / 'lift.json', result)
    if (stats['errors'] or any(stats['unimplemented'].values()) or stats['no_terminator']
            or entries != sorted(set(entries)) or not set(roots).issubset(entries)):
        fail('Incomplete lift. Inspect the private lift.json.')
    boundary = 'RECOMP_ENTER(0x%08Xu);' % PROFILE['winmain']
    if not any(boundary in f.read_text(encoding='utf-8') for f in dest.glob('recomp_*.c')):
        fail('Missing WinMain entry instrumentation. Refusing to build.')
    generate(gen, entries, pe)
    print(json.dumps(result), flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('source', type=Path)
    ap.add_argument('--work', required=True, type=Path, help='new external directory')
    ap.add_argument('--toolkit-zip', type=Path, help='offline copy of the pinned GitHub ZIP')
    ap.add_argument('--lift-only', action='store_true', help='skip MSVC build and conformance')
    args = ap.parse_args()
    required = ['capstone', 'pefile', 'pycdlib']
    if not args.lift_only:
        required.append('unicorn')
    missing = [name for name in required if find_spec(name) is None]
    if missing:
        fail('Missing ' + ', '.join(missing) +
             '. Run Play.cmd for automatic setup or install requirements.txt in your virtual environment.')
    work = external(args.work)
    if work.exists():
        fail('Work path already exists. Choose a new directory.')
    work.mkdir(parents=True)
    data = get_input(args.source.resolve(strict=True), work)
    exe = work / 'input' / PROFILE['exe']
    exe.parent.mkdir()
    exe.write_bytes(data)
    kit = get_toolkit(work, args.toolkit_zip)
    lift(work, kit, exe)
    if not args.lift_only:
        subprocess.run([str(ROOT / 'build.cmd'), str(kit), str(work / 'gen'),
                        str(work / 'build'), PROFILE['id']], cwd=work, check=True, timeout=900)
        subprocess.run([sys.executable, ROOT / 'tools' / 'conformance.py', work],
                       check=True, cwd=work, timeout=90)


if __name__ == '__main__':
    main()
