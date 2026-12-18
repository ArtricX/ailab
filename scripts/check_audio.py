#!/usr/bin/env python3
"""녹음 끝까지 읽기 검사: 녹음의 마지막 30초를 받아 적어서, 글의 마지막 문장이 들어 있는지 봅니다.

녹음 엔진이 글을 끝까지 읽지 않고 '완료'를 돌려줄 때가 있어요(2026-12-10 첫 번째 소식이
마지막 문장 직전에 끊김). 녹음은 소식마다 한 개만 만들고, 이 검사로 끊긴 것만 골라 다시 만들어요.

받아 적기는 무료 음성 인식(faster-whisper)으로 해요. 모델을 내려받아야 해서 GitHub Actions
('녹음 끝까지 읽기 검사', audio-check.yml)가 브랜치를 push할 때 저절로 돌려요.

사용법:
  python3 scripts/check_audio.py YYYY-MM-DD [YYYY-MM-DD ...]   그날 글의 data-audio 녹음을 검사
  python3 scripts/check_audio.py --full YYYY-MM-DD [...]       녹음 전체를 받아 적어 문장마다 글과 견줘요(발음이 뭉개진 곳 찾기)
  python3 scripts/check_audio.py --test                        끊긴 녹음·온전한 녹음으로 검사가 맞게 가려내는지 확인
문제가 하나라도 있으면 종료 코드 1. 결과는 GITHUB_STEP_SUMMARY가 있으면 거기에도 적어요.
필요한 것: ffmpeg, pip install faster-whisper
"""
import difflib, json, os, pathlib, re, subprocess, sys, tempfile, urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
TAIL_SEC = 30      # 녹음 끝에서 몇 초를 받아 적을지
PASS = 0.6         # 마지막 문장 글자의 이만큼이 받아 적은 끝부분에 있으면 통과
TAIL_MODEL = "small"
# 전체 받아 적기는 큰 모델로 해요. 작은 모델은 '서비스소스도'로 잘못 읽은 소리를 '서비스도'로
# 알아서 고쳐 적어 놓쳤고(2026-12-17 세 번째 소식), 멀쩡한 문장도 더 많이 틀리게 적었어요.
FULL_MODEL = "large-v3-turbo"
_models = {}


def hangul(s):
    return "".join(re.findall(r"[가-힣]", s))


def last_sentence(text):
    parts = [p for p in re.split(r"(?<=[.?!])\s+", text.strip()) if hangul(p)]
    return parts[-1] if parts else text


def local(src):
    if src.startswith("http"):
        tmp = pathlib.Path(tempfile.mkdtemp()) / "a.mp3"
        urllib.request.urlretrieve(src, tmp)
        return str(tmp)
    return src


def _load(name):
    if name not in _models:
        from faster_whisper import WhisperModel
        _models[name] = WhisperModel(name, device="cpu", compute_type="int8")
    return _models[name]


def transcribe_tail(path):
    import numpy as np
    # 소리는 ffmpeg로 직접 풀어서 넘겨요(faster-whisper의 파일 열기 부품과 버전이 엇갈려 멈추는 일을 피해요)
    raw = subprocess.run(["ffmpeg", "-v", "error", "-sseof", f"-{TAIL_SEC}", "-i", path, "-ac", "1", "-ar", "16000",
                          "-f", "s16le", "-"], capture_output=True, check=True).stdout
    audio = np.frombuffer(raw, np.int16).astype(np.float32) / 32768.0
    segs, _ = _load(TAIL_MODEL).transcribe(audio, language="ko", beam_size=5, vad_filter=False)
    return " ".join(s.text for s in segs)


def score(expected, heard):
    """마지막 문장(한글만)이 받아 적은 끝부분에 얼마나 들어 있는지 0~1."""
    e, h = hangul(expected), hangul(heard)
    if not e:
        return 1.0
    h = h[-(len(e) + 15):]
    m = difflib.SequenceMatcher(None, e, h, autojunk=False)
    return sum(b.size for b in m.get_matching_blocks()) / len(e)


def check_one(label, src, text):
    exp = last_sentence(text)
    heard = transcribe_tail(local(src))
    sc = score(exp, heard)
    ok = sc >= PASS
    line = (f"{'✓' if ok else '✗'} {label}: 마지막 문장 일치 {sc:.0%}"
            + ("" if ok else f" → 끝이 잘렸어요. 이 소식 녹음만 다시 만들어요")
            + f"\n    글의 마지막 문장: {exp}\n    녹음 끝 받아 적기: …{heard.strip()[-80:]}")
    return ok, line


FULL_PASS = 1.0    # 글자가 하나라도 다르면 표시해요(음성 인식도 틀릴 수 있어 사람이 들어 봐요)


def transcribe_full(path):
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-ac", "1", "-ar", "16000", "-f", "s16le", "-"],
                         capture_output=True, check=True).stdout
    audio = np.frombuffer(raw, np.int16).astype(np.float32) / 32768.0
    segs, _ = _load(FULL_MODEL).transcribe(audio, language="ko", beam_size=5, vad_filter=False)
    return " ".join(s.text for s in segs)


def _ae(s):
    """음성 인식이 자주 헷갈리는 ㅐ·ㅒ·ㅖ를 ㅔ로 맞춰요(제/재, 새/세, 예요/에요)."""
    out = []
    for ch in s:
        c = ord(ch) - 0xAC00
        if 0 <= c < 11172:
            jung = (c % 588) // 28
            if jung in (1, 3, 7):          # ㅐ ㅒ ㅖ → ㅔ
                c += (5 - jung) * 28
            ch = chr(0xAC00 + c)
        out.append(ch)
    return "".join(out)


def spoken(heard):
    """받아 적은 글의 숫자·영어(12월, AI)를 녹음 글과 같은 규칙으로 바꿔요."""
    sys.path.insert(0, str(ROOT / "scripts"))
    from tts_text import normalize
    return normalize(re.sub(r"\b[a-z]{1,6}\b", lambda m: m.group(0).upper(), heard))


def best_match(sentence, heard):
    """문장(한글만)과 가장 비슷한 받아 적기 구간을 찾아 (비슷한 정도 0~1, 구간, 다른 곳 목록)."""
    e, h = _ae(hangul(sentence)), _ae(hangul(heard))
    if not e:
        return 1.0, "", []
    best = (0.0, "", None)
    for i in range(0, max(1, len(h) - len(e) + 4)):
        for w in range(max(1, len(e) - 3), len(e) + 4):
            seg = h[i:i + w]
            m = difflib.SequenceMatcher(None, e, seg, autojunk=False)
            r = m.ratio()
            if r > best[0]:
                best = (r, seg, m)
    r, seg, m = best
    diffs = [] if m is None else [f"{e[a:b] or '∅'}→{seg[c:d] or '∅'}" for op, a, b, c, d in m.get_opcodes() if op != "equal"]
    return r, seg, diffs


def full(dates):
    """녹음 전체를 받아 적어 문장마다 견줘요. ✗ 문장은 하나도 그냥 넘기지 않아요(CLAUDE.md 5-2)."""
    lines, bad = [], 0
    for d in dates:
        for t, src in stories(d):
            label = f"{d} {t['anchor']}"
            if not src:
                lines.append(f"✗ {label}: 녹음이 없어요"); bad += 1; continue
            heard = spoken(transcribe_full(local(src)))
            sents = [p for p in re.split(r"(?<=[.?!])\s+", t["text"].strip()) if hangul(p)]
            low = []
            for s_ in sents:
                sc, where, diffs = best_match(s_, heard)
                if sc < FULL_PASS:
                    low.append(f"    ✗ {sc:.0%} 글: {s_}\n           들림: {where}  (다른 곳: {', '.join(diffs)})")
            bad += bool(low)
            lines.append(f"{'✗' if low else '✓'} {label}: 문장 {len(sents)}개 중 {len(low)}개가 글과 달라요" + ("\n" + "\n".join(low) if low else ""))
            lines.append(f"    전체 받아 적기: {heard.strip()}")
    out = "\n".join(lines) + f"\n전체 받아 적기 검사 끝: 다른 문장이 있는 녹음 {bad}개"
    print(out)
    summ = os.environ.get("GITHUB_STEP_SUMMARY")
    if summ:
        with open(summ, "a", encoding="utf-8") as f:
            f.write("## 녹음 전체 받아 적기 (문장마다 견주기)\n\n```\n" + out + "\n```\n")
    return 1 if bad else 0


def stories(date):
    texts = json.loads(subprocess.run([sys.executable, str(ROOT / "scripts/tts_text.py"), date],
                                      capture_output=True, text=True, check=True).stdout)
    html = (ROOT / "posts" / f"{date}.html").read_text(encoding="utf-8")
    for t in texts:
        m = re.search(r'id="%s"[^>]*data-audio="([^"]+)"' % re.escape(t["anchor"]), html)
        src = None
        if m:
            s = m.group(1)
            src = s if s.startswith("http") else str((ROOT / "posts" / s).resolve())
        yield t, src


def report(lines, bad):
    out = "\n".join(lines) + f"\n녹음 검사 끝: 문제 {bad}개"
    print(out)
    summ = os.environ.get("GITHUB_STEP_SUMMARY")
    if summ:
        with open(summ, "a", encoding="utf-8") as f:
            f.write("## 녹음 끝까지 읽기 검사\n\n```\n" + out + "\n```\n")
    return 1 if bad else 0


def main(dates):
    lines, bad = [], 0
    for d in dates:
        for t, src in stories(d):
            label = f"{d} {t['anchor']}"
            if not src:
                lines.append(f"✗ {label}: 녹음이 없어요")
                bad += 1
                continue
            ok, line = check_one(label, src, t["text"])
            bad += not ok
            lines.append(line)
    return report(lines, bad)


def test():
    """12월 10일 첫 번째 소식: 끊긴 녹음은 ✗, 다시 만든 녹음은 ✓가 나와야 해요."""
    text = next(t for t, _ in stories("2026-12-10"))["text"]
    cases = [("끊긴 녹음(✗가 맞아요)", "assets/audio/hf_20261209_200859_69d59807-ae5b-4675-abeb-3cceb95ecfab.mp3", False),
             ("다시 만든 녹음(✓가 맞아요)", "assets/audio/hf_20261210_215635_1942ef61-c035-499f-b214-ddaae0cbe022.mp3", True)]
    lines, bad = [], 0
    for label, f, want in cases:
        ok, line = check_one(label, str(ROOT / f), text)
        lines.append(line)
        bad += ok != want
    # 전체 받아 적기: '서비스도'를 '서비스소스도'로 읽은 12월 17일 녹음에서 그 문장이 ✗로 나와야 해요
    said = "아이와 청소년의 건강 상담을 돕는 에이아이 서비스도 열 가지 만들었어요."
    heard = spoken(transcribe_full(str(ROOT / "assets/audio/hf_20261216_200700_2a639038-54a1-4925-8126-ae3cc93a913a.mp3")))
    sc, _, diffs = best_match(said, heard)
    lines.append(f"{'✓' if sc < FULL_PASS else '✗'} 잘못 읽은 '서비스도' 찾기: {', '.join(diffs) or '못 찾았어요'}")
    bad += sc >= FULL_PASS
    lines.append(f"검사 자체 점검: {'통과' if not bad else '실패'}")
    return report(lines, bad)


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a:
        print(__doc__)
        sys.exit(1)
    if a[0] == "--test":
        sys.exit(test())
    if a[0] == "--full":
        sys.exit(full(a[1:]))
    sys.exit(main(a))
