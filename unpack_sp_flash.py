"""Build the Windows RC from pinned files. Do not expand the historical dual-slot set."""
import argparse
from pathlib import Path
from scripts.build_air6_spft import build

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out-dir', type=Path, default=Path(__file__).resolve().parent/'release_out')
    parser.add_argument('--no-open', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    out = args.out_dir.resolve()
    build(out, cached=True)
    print('Air6 r4 / air6-512-v1 only. Read README.txt in the ZIP. Output:', out)
