#!/usr/bin/env python3
"""녹음 고르기: 소식마다 녹음을 2개씩 만들고, 둘 중 더 긴(끝까지 읽은) 것을 고릅니다.

녹음 엔진이 글을 끝까지 읽지 않고 '완료'를 돌려줄 때가 있어요(2026-12-10 첫 번째 소식이
마지막 문장 직전에 끊김). 끊긴 녹음은 같은 글로 만든 다른 녹음보다 몇 초 이상 짧아요.
두 개를 견주면 끊긴 것을 가려낼 수 있어요. 둘이 3초 넘게 차이 나면 짧은 쪽이 끊긴 거예요.

사용법:
  python3 scripts/check_audio.py 1번소식_가.mp3 1번소식_나.mp3 2번_가 2번_나 3번_가 3번_나
  (파일 경로나 https 주소. 소식 순서대로 두 개씩)
고른 주소를 소식 순서대로 마지막 줄에 JSON으로 적어요.
"""
import json, pathlib, subprocess, sys, tempfile, urllib.request

GAP = 3.0  # 초. 두 녹음이 이보다 더 차이 나면 짧은 쪽은 끊긴 것


def duration(src):
    if src.startswith("http"):
        tmp = pathlib.Path(tempfile.mkdtemp()) / "a.mp3"
        urllib.request.urlretrieve(src, tmp)
        src = str(tmp)
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", src],
                         capture_output=True, text=True, check=True).stdout
    return float(out.strip())


def main(srcs):
    if len(srcs) % 2:
        print("소식마다 녹음 두 개씩 넣어 주세요.")
        return 1
    picked = []
    for i in range(0, len(srcs), 2):
        a, b = srcs[i], srcs[i + 1]
        da, db = duration(a), duration(b)
        best, short = (a, b) if da >= db else (b, a)
        gap = abs(da - db)
        note = f" → 짧은 쪽은 끊겼어요({gap:.1f}초 차이). 긴 쪽을 써요" if gap > GAP else ""
        print(f"소식 {i // 2 + 1}: {da:.1f}초 / {db:.1f}초 → {max(da, db):.1f}초짜리 사용{note}")
        picked.append(best)
    print(json.dumps(picked, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    if not sys.argv[1:]:
        print(__doc__)
        sys.exit(1)
    sys.exit(main(sys.argv[1:]))
