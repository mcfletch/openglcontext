"""Fetch the MakeHuman data the people spike reads, from MPFB's repository.

Only the data directories are checked out: the targets, the base mesh, the rigs and the
mesh metadata, with the licence files. The data is CC0 1.0 (``LICENSE.md``
section C in the checkout); MPFB's Python is GPL-3.0 and is not read or run
by anything here.

    python fetch_data.py [DIRECTORY]

DIRECTORY defaults to the user's cache directory. The checkout is about 75 MB.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from bodyshape import default_data_dir

REPOSITORY = 'https://github.com/makehumancommunity/mpfb2.git'
SPARSE = ('src/mpfb/data/targets', 'src/mpfb/data/3dobjs', 'src/mpfb/data/mesh_metadata',
          'src/mpfb/data/rigs')


def fetch(into: Path) -> Path:
    """Check the data out under ``into`` and return the directory the spike reads."""
    if not (into / '.git').exists():
        into.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(['git', 'clone', '--depth', '1', '--filter=blob:none', '--sparse',
                        REPOSITORY, str(into)], check=True)
    subprocess.run(['git', '-C', str(into), 'sparse-checkout', 'set', *SPARSE], check=True)
    return into / 'src' / 'mpfb' / 'data'


def main(argv: list[str]) -> int:
    into = Path(argv[0]) if argv else default_data_dir().parents[2]
    data = fetch(into)
    print('data in', data)
    notice = (into / 'LICENSE.md').read_text(encoding='utf-8').rsplit('C. The license', 1)[1]
    print('licence of the data, from LICENSE.md:', notice[:520])
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
