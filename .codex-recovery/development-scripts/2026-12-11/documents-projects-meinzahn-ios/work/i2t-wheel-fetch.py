from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import time
from urllib.request import Request, urlopen

packages = [
    ('opencv-python-headless', '4.14.0.94', 'macosx_13_0_arm64'),
    ('numpy', '2.5.5', 'cp312-cp312-macosx_14_0_arm64'),
    ('pillow-heif', '1.8.1', 'cp312-cp312-macosx_11_0_arm64'),
    ('pydantic-core', '2.50.5', 'cp312-cp312-macosx_11_0_arm64'),
]
wheelhouse = Path(__file__).with_name('i2t-wheels')

def metadata(package):
    name, version, tag = package
    with urlopen(f'https://pypi.org/pypi/{name}/{version}/json', timeout=15) as response:
        return next(item for item in json.load(response)['urls'] if tag in item['filename'])

def download_section(item, start, end):
    for attempt in range(3):
        try:
            request = Request(item['url'], headers={'Range': f'bytes={start}-{end}'})
            with urlopen(request, timeout=24) as response:
                if response.status != 206:
                    raise RuntimeError('Expected a partial response')
                content = response.read()
                if len(content) != end - start + 1:
                    raise RuntimeError('Incomplete section')
                return content
        except (OSError, RuntimeError):
            if attempt == 2:
                raise
            time.sleep(1)

with ThreadPoolExecutor(max_workers=4) as pool:
    items = list(pool.map(metadata, packages))
with ThreadPoolExecutor(max_workers=64) as pool:
    wheel_parts = {}
    chunk_size = 1024 * 1024
    for item in items:
        wheel_parts[item['filename']] = [
            pool.submit(download_section, item, start, min(start + chunk_size, item['size']) - 1)
            for start in range(0, item['size'], chunk_size)
        ]
    for item in reversed(items):
        chunks = b''.join(part.result() for part in wheel_parts[item['filename']])
        assert sha256(chunks).hexdigest() == item['digests']['sha256'], item['filename']
        (wheelhouse / item['filename']).write_bytes(chunks)
        print(item['filename'], 'verified', flush=True)
