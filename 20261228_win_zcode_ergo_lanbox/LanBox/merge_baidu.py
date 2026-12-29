import shutil
import sys
from pathlib import Path

BASE = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(r'D:\work\Download\baidu')
SRC = Path(sys.argv[2]) if len(sys.argv) > 2 else BASE / 'a'


def unique(dst):
    if not dst.exists():
        return dst
    stem, suffix = dst.stem, dst.suffix
    i = 2
    while True:
        cand = dst.with_name(f'{stem} {i}{suffix}')
        if not cand.exists():
            return cand
        i += 1


def main():
    BASE.mkdir(parents=True, exist_ok=True)
    SRC.mkdir(parents=True, exist_ok=True)
    moved = 0
    for path in sorted(SRC.rglob('*')):
        if not path.is_file():
            continue
        rel = path.relative_to(SRC)
        dst = unique(BASE / rel)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(path), str(dst))
        moved += 1
    print(f'merged {moved} files into {BASE}')


if __name__ == '__main__':
    main()