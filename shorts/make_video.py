#!/usr/bin/env python3
"""집안일줄이기 쇼츠 제작 스크립트.

    python3 make_video.py                # 전체 제작 + 검증
    python3 make_video.py --no-tts-cache # 내레이션을 다시 생성
    python3 make_video.py --config other.json

순서: 내레이션(TTS) → 장면 이미지 → 프레임 합성(자막·계정명) → H.264/AAC 인코딩
      → 썸네일 → description.txt → ffprobe·대표 프레임 검증.
설정은 config.json, 재료 교체 방법은 README.md 참고.
"""
import argparse
import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

import scenes as scene_lib

ROOT = Path(__file__).resolve().parent
BUILD = ROOT / "build"
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp")
AUDIO_EXT = (".mp3", ".wav", ".m4a")


def run(cmd, **kw):
    return subprocess.run(cmd, check=True, capture_output=True, text=True, **kw)


def probe_duration(path):
    out = run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
               "-of", "csv=p=0", str(path)]).stdout.strip()
    return float(out)


def strip_word(w):
    return re.sub(r"[\s.,?!~…\"'“”‘’]", "", w)


# ---------------------------------------------------------------- 내레이션

async def _edge_tts(text, voice, rate, out_path):
    import edge_tts
    proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
    com = edge_tts.Communicate(text, voice, rate=rate, proxy=proxy, boundary="WordBoundary")
    words = []
    with open(out_path, "wb") as f:
        async for chunk in com.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                start = chunk["offset"] / 1e7
                words.append({"text": chunk["text"], "start": start,
                              "end": start + chunk["duration"] / 1e7})
    return words


def estimate_words(text, speech_start, speech_end):
    """단어 타이밍 정보가 없는 음성용: 글자 수 비례로 단어 시작 시각을 추정한다."""
    tokens = text.split()
    weights = [len(strip_word(t)) + (2 if t[-1] in ".?!" else 1 if t[-1] == "," else 0)
               for t in tokens]
    total = sum(weights)
    span = speech_end - speech_start
    words, acc = [], 0
    for tok, w in zip(tokens, weights):
        start = speech_start + span * acc / total
        acc += w
        words.append({"text": strip_word(tok), "start": start,
                      "end": speech_start + span * acc / total})
    return words


def make_narration(cfg, use_cache=True):
    """내레이션 파일과 단어 타이밍을 만든다. 반환: (경로 또는 None, 단어 목록, 사용한 엔진)."""
    BUILD.mkdir(exist_ok=True)
    text, tts = cfg["narration"], cfg["tts"]
    meta_path = BUILD / "narration.json"

    custom = next((p for p in sorted((ROOT / "assets" / "voice").glob("narration.*"))
                   if p.suffix.lower() in AUDIO_EXT), None)
    if custom:
        dur = probe_duration(custom)
        return custom, estimate_words(text, 0.05, dur - 0.15), f"직접 넣은 음성({custom.name})"

    key = {"text": text, "voice": tts["voice"], "rate": tts["rate"]}
    if use_cache and meta_path.exists():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        if meta.get("key") == key and (BUILD / meta["file"]).exists():
            return BUILD / meta["file"], meta["words"], meta["engine"] + " (캐시)"

    errors = []
    try:
        out = BUILD / "narration.mp3"
        words = asyncio.run(_edge_tts(text, tts["voice"], tts["rate"], out))
        if out.stat().st_size > 1000 and words:
            engine = f"edge-tts {tts['voice']} {tts['rate']}"
            meta_path.write_text(json.dumps(
                {"key": key, "file": out.name, "words": words, "engine": engine},
                ensure_ascii=False, indent=1), encoding="utf-8")
            return out, words, engine
        errors.append("edge-tts: 빈 응답")
    except Exception as e:  # 네트워크 차단, 패키지 없음 등
        errors.append(f"edge-tts: {type(e).__name__}: {str(e)[:160]}")

    if shutil.which("espeak-ng"):
        try:
            out = BUILD / "narration_espeak.wav"
            run(["espeak-ng", "-v", tts.get("espeak_voice", "ko"),
                 "-s", str(tts.get("espeak_wpm", 185)), "-w", str(out), text])
            dur = probe_duration(out)
            print("  [경고] edge-tts 실패 → espeak-ng 기계음으로 대체:", "; ".join(errors))
            return out, estimate_words(text, 0.0, dur - 0.1), "espeak-ng (대체 음성)"
        except Exception as e:
            errors.append(f"espeak-ng: {e}")

    print("  [경고] TTS를 만들지 못해 자막 중심 무음 미리보기로 렌더링합니다:", "; ".join(errors))
    dur = len(strip_word(text)) / 8.0
    return None, estimate_words(text, 0.0, dur), "없음 (무음 미리보기)"


def find_word(words, target, start_index=0):
    t = strip_word(target)
    for i in range(start_index, len(words)):
        if strip_word(words[i]["text"]).startswith(t):
            return i
    raise SystemExit(f"내레이션에서 '{target}' 단어를 찾지 못했습니다. config.json 의 "
                     f"starts_at_word / caption_at_word 를 확인하세요.")


def build_timeline(cfg, words):
    v = cfg["video"]
    lead = v["lead_in"]
    total = lead + words[-1]["end"] + v["tail"]
    total = round(total * v["fps"]) / v["fps"]
    timeline, idx = [], 0
    for n, sc in enumerate(cfg["scenes"]):
        idx = find_word(words, sc["starts_at_word"], idx)
        start = 0.0 if n == 0 else lead + words[idx]["start"] - 0.06
        cap_idx = find_word(words, sc["caption_at_word"], idx) if sc.get("caption_at_word") else idx
        cap_start = lead + words[cap_idx]["start"] - 0.04
        timeline.append({"scene": sc, "start": max(start, 0.0), "cap_start": max(cap_start, 0.05)})
    for n, item in enumerate(timeline):
        item["end"] = timeline[n + 1]["start"] if n + 1 < len(timeline) else total
    return timeline, total


def mix_audio(cfg, narration, total, out_path):
    """앞뒤 여백을 붙이고 음량을 정규화한 48kHz 스테레오 WAV를 만든다."""
    v, tts = cfg["video"], cfg["tts"]
    if narration is None:
        run(["ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
             "-t", f"{total:.3f}", str(out_path)])
        return
    delay = int(v["lead_in"] * 1000)
    af = (f"adelay={delay}:all=1,apad,atrim=0:{total:.3f},"
          f"loudnorm=I={tts['loudness_lufs']}:TP={tts['true_peak_db']}:LRA=11,"
          f"aresample=48000,afade=t=out:st={total - 0.15:.3f}:d=0.15")
    run(["ffmpeg", "-y", "-i", str(narration), "-af", af, "-ac", "2", "-ar", "48000",
         str(out_path)])


# ---------------------------------------------------------------- 그림과 자막

def font(cfg, kind, size):
    path = ROOT / cfg["fonts"][kind]
    if not path.exists():
        for alt in ("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
                    "/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf"):
            if Path(alt).exists():
                path = Path(alt)
                break
        else:
            raise SystemExit(f"한글 폰트를 찾지 못했습니다: {cfg['fonts'][kind]}")
    return ImageFont.truetype(str(path), size)


def load_scene_image(cfg, sc):
    """assets/scenes/<id>.* 가 있으면 그것을, 없으면 직접 그린 그림을 쓴다."""
    w, h = cfg["video"]["width"], cfg["video"]["height"]
    size = (round(w * scene_lib.OVERSCAN), round(h * scene_lib.OVERSCAN))
    for ext in IMAGE_EXT:
        p = ROOT / "assets" / "scenes" / (sc["id"] + ext)
        if p.exists():
            im = Image.open(p).convert("RGB")
            scale = max(size[0] / im.width, size[1] / im.height)
            im = im.resize((round(im.width * scale) + 1, round(im.height * scale) + 1), Image.LANCZOS)
            left, top = (im.width - size[0]) // 2, (im.height - size[1]) // 2
            return im.crop((left, top, left + size[0], top + size[1])), f"재료 파일 {p.name}"
    return scene_lib.DRAWERS[sc["drawer"]](cfg["colors"]), "직접 그림(Pillow)"


def split_highlight(line, highlight):
    if highlight and highlight in line:
        a, b = line.split(highlight, 1)
        return [(a, False), (highlight, True), (b, False)]
    return [(line, False)]


def text_block(cfg, text, highlight, max_width, max_size, fill, hi_fill, kind="caption",
               line_gap=0.16):
    """여러 줄 텍스트를 투명 배경 이미지로 만든다. 가장 긴 줄이 max_width 에 맞게 글자 크기를 줄인다."""
    lines = text.split("\n")
    size = max_size
    while size > 40:
        f = font(cfg, kind, size)
        if max(f.getlength(l) for l in lines) <= max_width:
            break
        size -= 2
    f = font(cfg, kind, size)
    ascent, descent = f.getmetrics()
    line_h = ascent + descent
    gap = round(size * line_gap)
    width = round(max(f.getlength(l) for l in lines)) + 4
    height = line_h * len(lines) + gap * (len(lines) - 1)
    im = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    y = 0
    for l in lines:
        x = 0
        for seg, hi in split_highlight(l, highlight):
            d.text((x, y), seg, font=f, fill=hi_fill if hi else fill)
            x += f.getlength(seg)
        y += line_h + gap
    return im, size


def caption_plate(cfg, sc):
    col, cap = cfg["colors"], cfg["caption"]
    txt, size = text_block(cfg, sc["caption"], sc.get("highlight"), cap["max_text_width"],
                           cap["max_font_size"], "#FFFFFF", col["yellow"])
    pad_x, pad_y, bar = 46, 34, 16
    w, h = txt.width + pad_x * 2 + bar, txt.height + pad_y * 2
    plate = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(plate)
    d.rounded_rectangle([0, 0, w - 1, h - 1], radius=40, fill=scene_lib.rgba(col["navy"], 242))
    d.rounded_rectangle([22, pad_y + 6, 22 + bar, h - pad_y - 6], radius=8, fill=col["mint"])
    plate.alpha_composite(txt, (pad_x + bar, pad_y))
    return plate, size


def account_badge(cfg):
    col = cfg["colors"]
    f = font(cfg, "label", 38)
    tw = round(f.getlength(cfg["account"]))
    w, h = tw + 84, 70
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([0, 0, w - 1, h - 1], radius=35, fill=scene_lib.rgba(col["navy"], 235))
    d.ellipse([22, 25, 42, 45], fill=col["yellow"])
    d.text((56, h / 2), cfg["account"], font=f, fill="#FFFFFF", anchor="lm")
    return im


def ease_out(x):
    x = min(max(x, 0.0), 1.0)
    return 1 - (1 - x) ** 3


def ken_burns(im, progress, index, cfg):
    w, h = cfg["video"]["width"], cfg["video"]["height"]
    z = cfg["video"]["zoom"]
    p = min(max(progress, 0.0), 1.15)
    zoom = 1 + z * p if index % 2 == 0 else 1 + z * (1 - p / 1.15)
    ww, hh = im.width / zoom, im.height / zoom
    cx, cy = im.width / 2, im.height * 0.46
    x0 = min(max(cx - ww / 2, 0), im.width - ww)
    y0 = min(max(cy - hh / 2, 0), im.height - hh)
    return im.transform((w, h), Image.EXTENT, (x0, y0, x0 + ww, y0 + hh), Image.BICUBIC)


def caption_box(cfg, plate):
    """자막판이 놓이는 사각형 (left, top, right, bottom)."""
    cap = cfg["caption"]
    top = round(cap["center_y"] - plate.height / 2)
    return (cap["left"], top, cap["left"] + plate.width, top + plate.height)


def compose_frame(cfg, t, timeline, images, plates, badge):
    v = cfg["video"]
    xf = v["crossfade"]
    idx = max(i for i, it in enumerate(timeline) if it["start"] <= t + 1e-6)
    it = timeline[idx]

    def bg(i):
        s = timeline[i]
        return ken_burns(images[i], (t - s["start"]) / (s["end"] - s["start"]), i, cfg)

    frame = bg(idx)
    if idx > 0 and t - it["start"] < xf / 2:
        frame = Image.blend(bg(idx - 1), frame, 0.5 + (t - it["start"]) / xf)
    elif idx + 1 < len(timeline) and it["end"] - t < xf / 2:
        frame = Image.blend(frame, bg(idx + 1), 0.5 - (it["end"] - t) / xf)

    if t >= it["cap_start"]:
        plate = plates[idx]
        box = caption_box(cfg, plate)
        a = ease_out((t - it["cap_start"]) / 0.2)
        fade_out = min(1.0, (it["end"] - t) / 0.1) if idx + 1 < len(timeline) else 1.0
        if a < 1.0:
            s = 0.88 + 0.12 * a
            pl = plate.resize((round(plate.width * s), round(plate.height * s)), Image.BICUBIC)
            pos = (box[0], round(cfg["caption"]["center_y"] - pl.height / 2 + (1 - a) * 26))
        else:
            pl, pos = plate, (box[0], box[1])
        alpha = a * fade_out
        if alpha < 0.999:
            pl = pl.copy()
            pl.putalpha(pl.getchannel("A").point(lambda px: round(px * alpha)))
        frame.paste(pl, pos, pl)

    frame.paste(badge, (cfg["caption"]["left"], cfg["safe_area"]["top"] + 12), badge)
    return frame


def render_video(cfg, timeline, total, images, plates, badge, audio, out_path):
    v = cfg["video"]
    n_frames = round(total * v["fps"])
    out_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["ffmpeg", "-y", "-loglevel", "error",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{v['width']}x{v['height']}",
           "-r", str(v["fps"]), "-i", "-",
           "-i", str(audio),
           "-c:v", "libx264", "-preset", "medium", "-crf", str(v["crf"]),
           "-profile:v", "high", "-pix_fmt", "yuv420p", "-r", str(v["fps"]),
           "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
           "-t", f"{total:.3f}", "-movflags", "+faststart", str(out_path)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for n in range(n_frames):
        frame = compose_frame(cfg, n / v["fps"], timeline, images, plates, badge)
        proc.stdin.write(frame.tobytes())
        if n % 90 == 0:
            print(f"  프레임 {n}/{n_frames}")
    proc.stdin.close()
    if proc.wait() != 0:
        raise SystemExit("ffmpeg 인코딩 실패")


# ---------------------------------------------------------------- 썸네일·설명

def make_thumbnail(cfg, images, out_path):
    th, col = cfg["thumbnail"], cfg["colors"]
    w, h = th["width"], th["height"]
    im = Image.new("RGBA", (w, h), scene_lib.rgba(col["navy"]))
    d = ImageDraw.Draw(im)
    # 오른쪽: 장면 그림을 둥근 틀에 넣는다
    ids = [s["id"] for s in cfg["scenes"]]
    art = images[ids.index(th["scene"])]
    ow, oh = art.size
    crop = art.crop((round(ow * 0.06), round(oh * 0.13), round(ow * 0.94), round(oh * 0.60)))
    fw, fh = 600, 620
    scale = max(fw / crop.width, fh / crop.height)
    crop = crop.resize((round(crop.width * scale), round(crop.height * scale)), Image.LANCZOS)
    cx, cy = (crop.width - fw) // 2, (crop.height - fh) // 2
    crop = crop.crop((cx, cy, cx + fw, cy + fh))
    mask = Image.new("L", (fw, fh), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, fw - 1, fh - 1], radius=48, fill=255)
    fx, fy = w - fw - 44, (h - fh) // 2
    d.rounded_rectangle([fx + 14, fy + 16, fx + fw + 14, fy + fh + 16], radius=48, fill=col["mint"])
    im.paste(crop, (fx, fy), mask)
    d.ellipse([fx - 34, fy + fh - 96, fx + 70, fy + fh + 8], fill=col["yellow"])
    # 왼쪽: 문구
    title, _ = text_block(cfg, th["title"], th.get("highlight"), 560, 150, "#FFFFFF",
                          col["yellow"], line_gap=0.06)
    sub_f = font(cfg, "caption", 48)
    sw = round(sub_f.getlength(th["subtitle"]))
    left = 56
    block_h = title.height + 40 + 84
    top = (h - block_h) // 2 + 6
    im.alpha_composite(title, (left, top))
    sy = top + title.height + 40
    d.rounded_rectangle([left, sy, left + sw + 64, sy + 84], radius=42, fill=col["mint"])
    d.text((left + 32, sy + 42), th["subtitle"], font=sub_f, fill=col["navy"], anchor="lm")
    acc_f = font(cfg, "label", 30)
    d.text((left + 4, h - 54), cfg["account"], font=acc_f, fill=scene_lib.rgba(col["mint"]),
           anchor="lm")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    im.convert("RGB").save(out_path, quality=92, optimize=True)


# ---------------------------------------------------------------- 검증

def verify(cfg, timeline, total, plates, badge, video_path, thumb_path):
    v, safe = cfg["video"], cfg["safe_area"]
    problems = []
    info = json.loads(run(["ffprobe", "-v", "error", "-show_streams", "-show_format",
                           "-of", "json", str(video_path)]).stdout)
    vs = next(s for s in info["streams"] if s["codec_type"] == "video")
    aud = next((s for s in info["streams"] if s["codec_type"] == "audio"), None)
    dur = float(info["format"]["duration"])
    report = {
        "duration": round(dur, 3),
        "resolution": f"{vs['width']}x{vs['height']}",
        "fps": vs["r_frame_rate"],
        "video_codec": vs["codec_name"],
        "pix_fmt": vs["pix_fmt"],
        "audio_codec": aud["codec_name"] if aud else None,
        "audio": f"{aud['sample_rate']}Hz {aud['channels']}ch" if aud else None,
        "size_mb": round(video_path.stat().st_size / 1e6, 2),
    }
    if (vs["width"], vs["height"]) != (v["width"], v["height"]):
        problems.append("해상도 불일치")
    if vs["codec_name"] != "h264" or vs["r_frame_rate"] != f"{v['fps']}/1":
        problems.append("영상 코덱 또는 프레임레이트 불일치")
    if not aud or aud["codec_name"] != "aac":
        problems.append("AAC 오디오 없음")
    if abs(dur - total) > 0.1:
        problems.append(f"길이 불일치 (예상 {total:.2f}s, 실제 {dur:.2f}s)")

    # 자막판·계정명이 안전영역 안에 있고 서로 겹치지 않는지 좌표로 확인
    badge_box = (cfg["caption"]["left"], safe["top"] + 12,
                 cfg["caption"]["left"] + badge.width, safe["top"] + 12 + badge.height)
    boxes = []
    for it, plate in zip(timeline, plates):
        b = caption_box(cfg, plate)
        boxes.append({"scene": it["scene"]["id"], "box": b})
        if (b[0] < safe["left"] or b[1] < safe["top"] or b[2] > v["width"] - safe["right"]
                or b[3] > v["height"] - safe["bottom"]):
            problems.append(f"{it['scene']['id']}: 자막이 안전영역을 벗어남 {b}")
        if b[1] < badge_box[3] and b[3] > badge_box[1]:
            problems.append(f"{it['scene']['id']}: 자막과 계정명이 겹침")
    report["caption_boxes"] = boxes

    # 음량 측정
    if aud:
        log = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(video_path), "-af", "ebur128=peak=true",
                              "-f", "null", "-"], capture_output=True, text=True).stderr
        m = re.findall(r"I:\s+(-?[\d.]+) LUFS", log)
        pk = re.findall(r"Peak:\s+(-?[\d.]+) dBFS", log)
        report["loudness_lufs"] = float(m[-1]) if m else None
        report["true_peak_db"] = float(pk[-1]) if pk else None

    # 장면별 대표 프레임 (자막이 다 올라온 시점) + 한 장 요약
    vdir = BUILD / "verify"
    shutil.rmtree(vdir, ignore_errors=True)
    vdir.mkdir(parents=True)
    shots = []
    for it in timeline:
        t = min(max(it["cap_start"] + 0.45, (it["cap_start"] + it["end"]) / 2), it["end"] - 0.15)
        out = vdir / f"{it['scene']['id']}.jpg"
        run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{t:.3f}", "-i", str(video_path),
             "-frames:v", "1", "-q:v", "3", str(out)])
        shots.append(out)
    sheet = Image.new("RGB", (len(shots) * 364 + 4, 648), "#222222")
    for i, s in enumerate(shots):
        fr = Image.open(s).resize((360, 640), Image.LANCZOS)
        d = ImageDraw.Draw(fr, "RGBA")
        sx, sy = 360 / v["width"], 640 / v["height"]
        d.rectangle([safe["left"] * sx, safe["top"] * sy, (v["width"] - safe["right"]) * sx,
                     (v["height"] - safe["bottom"]) * sy], outline=(255, 0, 80, 255), width=2)
        sheet.paste(fr, (4 + i * 364, 4))
    sheet.save(vdir / "contact_sheet.jpg", quality=88)
    report["contact_sheet"] = str(vdir / "contact_sheet.jpg")

    with Image.open(thumb_path) as t_im:
        report["thumbnail"] = f"{t_im.width}x{t_im.height}"
        if t_im.size != (cfg["thumbnail"]["width"], cfg["thumbnail"]["height"]):
            problems.append("썸네일 크기 불일치")
    report["problems"] = problems
    return report


# ---------------------------------------------------------------- 실행

def main():
    ap = argparse.ArgumentParser(description="집안일줄이기 쇼츠 제작")
    ap.add_argument("--config", default=str(ROOT / "config.json"))
    ap.add_argument("--no-tts-cache", action="store_true", help="내레이션을 다시 생성")
    args = ap.parse_args()
    cfg = json.loads(Path(args.config).read_text(encoding="utf-8"))
    for tool in ("ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            raise SystemExit(f"{tool} 이(가) 필요합니다.")
    out = {k: (ROOT / p).resolve() for k, p in cfg["output"].items()}

    print("1/6 내레이션")
    narration, words, engine = make_narration(cfg, use_cache=not args.no_tts_cache)
    timeline, total = build_timeline(cfg, words)
    print(f"  엔진: {engine} / 말하는 구간 {words[-1]['end']:.2f}s / 영상 길이 {total:.2f}s")
    for it in timeline:
        print(f"  {it['scene']['id']}: {it['start']:.2f}–{it['end']:.2f}s, 자막 {it['cap_start']:.2f}s")
    audio = BUILD / "audio.wav"
    mix_audio(cfg, narration, total, audio)

    print("2/6 장면 이미지")
    images, sources = [], {}
    for it in timeline:
        im, src = load_scene_image(cfg, it["scene"])
        images.append(im)
        sources[it["scene"]["id"]] = src
        print(f"  {it['scene']['id']}: {src}")

    print("3/6 자막 레이어")
    plates, sizes = [], {}
    for it in timeline:
        plate, size = caption_plate(cfg, it["scene"])
        plates.append(plate)
        sizes[it["scene"]["id"]] = size
    badge = account_badge(cfg)

    print("4/6 렌더링")
    render_video(cfg, timeline, total, images, plates, badge, audio, out["video"])

    print("5/6 썸네일·설명")
    make_thumbnail(cfg, images, out["thumbnail"])
    out["description"].write_text("\n".join(cfg["description"]) + "\n", encoding="utf-8")

    print("6/6 검증")
    report = verify(cfg, timeline, total, plates, badge, out["video"], out["thumbnail"])
    report.update({"tts_engine": engine, "scene_sources": sources, "caption_font_px": sizes,
                   "speech_seconds": round(words[-1]["end"] - words[0]["start"], 2),
                   "timeline": [{"scene": it["scene"]["id"], "start": round(it["start"], 2),
                                 "end": round(it["end"], 2), "caption_at": round(it["cap_start"], 2)}
                                for it in timeline]})
    (BUILD / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1),
                                       encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("duration", "resolution", "fps", "video_codec",
                                              "audio_codec", "audio", "loudness_lufs",
                                              "true_peak_db", "size_mb", "thumbnail", "problems")},
                     ensure_ascii=False, indent=1))
    print("결과:", out["video"])
    if report["problems"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
