"""Fetch the optional third-party codec directly from Cisco, not from the app bundle."""
import bz2
import hashlib
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import urlopen

URL = 'https://ciscobinary.openh264.org/openh264-2.7.0-win64.dll.bz2'
SHA = '7073fda55e904ac515f787d9728c4bcf9965ec7c91c9f84eae3f260ef9b9b37c'


def main():
    target = Path(__file__).resolve().parent / 'toolchain/deps-mingw/bin/openh264.dll'
    if not target.parent.is_dir():
        raise RuntimeError('Das archivierte Programm erst komplett entpacken.')
    with urlopen(URL, timeout=35) as response:
        if not response.url.startswith('https://ciscobinary.openh264.org/'):
            raise RuntimeError('Unerwartete Download-Adresse.')
        compressed = response.read(2_000_001)
    if hashlib.sha256(compressed).hexdigest() != SHA:
        raise RuntimeError('Cisco-Datei stimmt nicht mit der geprueften Version ueberein.')
    payload = bz2.decompress(compressed)
    if not payload.startswith(b'MZ'):
        raise RuntimeError('Keine Windows-DLL.')
    if target.exists():
        if target.read_bytes() != payload:
            raise RuntimeError('Am Ziel liegt bereits eine andere DLL. Sie wurde nicht ersetzt.')
        print('OpenH264 ist bereits vorhanden.')
        return
    with NamedTemporaryFile(dir=target.parent, delete=False) as tmp:
        path = Path(tmp.name)
        tmp.write(payload)
    try:
        path.rename(target)
    finally:
        path.unlink(missing_ok=True)
    print('OpenH264 Video Codec provided by Cisco Systems, Inc.')
    print('Fertig. Jetzt Country-Box starten und das Spiel vorbereiten.')


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        raise SystemExit(f'OpenH264 konnte nicht geladen werden: {exc}') from None
