#!/usr/bin/env python3
"""녹음 끝까지 읽기 검사: 녹음의 마지막 30초를 받아 적어서, 글의 마지막 문장이 들어 있는지 봅니다.

녹음 엔진이 글을 끝까지 읽지 않고 '완료'를 돌려줄 때가 있어요(2026-12-10 첫 번째 소식이
마지막 문장 직전에 끊김). 녹음은 소식마다 한 개만 만들고, 이 검사로 끊긴 것만 골라 다시 만들어요.

받아 적기는 무료 음성 인식(faster-whisper)으로 해요. 모델을 내려받아야 해서 GitHub Actions
('녹음 끝까지 읽기 검사', audio-check.yml)가 브랜치를 push할 때 저절로 돌려요.

사용법:
  python3 scripts/check_audio.py YYYY-MM-DD [YYYY-MM-DD ...]   그날 글의 data-audio 녹음을 검사
  python3 scripts/check_audio.py --test                        끊긴 녹음·온전한 녹음으로 검사가 맞게 가려내는지 확인
문제가 하나라도 있으면 종료 코드 1. 결과는 GITHUB_STEP_SUMMARY가 있으면 거기에도 적어요.
필요한 것: ffmpeg, pip install faster-whisper
"""
import difflib, json, os, pathlib, re, subprocess, sys, tempfile, urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
TAIL_SEC = 30      # 녹음 끝에서 몇 초를 받아 적을지
PASS = 0.6         # 마지막 문장 글자의 이만큼이 받아 적은 끝부분에 있으면 통과
_model = None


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


def transcribe_tail(path):
    global _model
    if _model is None:
        from faster_whisper import WhisperModel
        _model = WhisperModel("small", device="cpu", compute_type="int8")
    import numpy as np
    # 소리는 ffmpeg로 직접 풀어서 넘겨요(faster-whisper의 파일 열기 부품과 버전이 엇갈려 멈추는 일을 피해요)
    raw = subprocess.run(["ffmpeg", "-v", "error", "-sseof", f"-{TAIL_SEC}", "-i", path, "-ac", "1", "-ar", "16000",
                          "-f", "s16le", "-"], capture_output=True, check=True).stdout
    audio = np.frombuffer(raw, np.int16).astype(np.float32) / 32768.0
    segs, _ = _model.transcribe(audio, language="ko", beam_size=5, vad_filter=False)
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
    lines.append(f"검사 자체 점검: {'통과' if not bad else '실패'}")
    return report(lines, bad)


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a:
        print(__doc__)
        sys.exit(1)
    sys.exit(test() if a[0] == "--test" else main(a))
