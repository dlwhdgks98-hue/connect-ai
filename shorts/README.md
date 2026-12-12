# 집안일줄이기 쇼츠 제작 도구

대본(내레이션)과 장면 설정만으로 세로형 쇼츠(1080x1920, 30fps, H.264 + AAC), 썸네일, 설명글을 한 번에 만든다.

## 실행

```bash
pip install edge-tts pillow        # 최초 1회
cd shorts
python3 make_video.py              # 제작 + 검증
python3 make_video.py --no-tts-cache   # 대본·목소리를 바꾼 뒤 내레이션을 새로 만들 때
```

필요한 것: Python 3.10+, `ffmpeg`/`ffprobe`(libx264, aac 포함). 한글 폰트(Pretendard)는 `assets/fonts/`에 들어 있다.

결과물 (저장소 루트 기준):

| 파일 | 내용 |
| --- | --- |
| `output/jibaniljuligi-first-video.mp4` | 완성 영상 |
| `output/thumbnail.jpg` | 가로형 썸네일 1280x720 |
| `output/description.txt` | 업로드용 설명글 |
| `shorts/build/report.json` | 검증 결과(길이·코덱·음량·자막 위치·장면 시간표) |
| `shorts/build/verify/contact_sheet.jpg` | 장면별 대표 프레임 모음. 빨간 테두리가 안전영역 |

검증에서 문제가 나오면(해상도·코덱 불일치, 자막이 안전영역을 벗어남, 자막과 계정명 겹침 등) 스크립트가 목록을 출력하고 종료 코드 1로 끝난다.

## 재료 교체

| 바꾸고 싶은 것 | 방법 |
| --- | --- |
| 장면 그림 | `assets/scenes/<장면 id>.png`(또는 jpg, webp)를 넣는다. 예: `assets/scenes/01_contrast.jpg`. 파일이 있으면 직접 그린 그림 대신 쓰고, 화면을 꽉 채우도록 가운데 기준으로 잘라낸다. 세로 1242x2208 이상을 권장한다. 주요 피사체는 화면 위쪽 55% 안에 두어야 자막에 가리지 않는다. |
| 내레이션 음성 | `assets/voice/narration.mp3`(또는 wav, m4a)를 넣는다. 직접 녹음한 파일에는 단어별 시각 정보가 없어서 장면·자막 전환 시점을 글자 수 비례로 추정한다. |
| 대본 | `config.json`의 `narration`. 장면의 `starts_at_word`, `caption_at_word`는 대본에 실제로 있는 단어여야 한다. |
| 목소리·속도 | `config.json`의 `tts.voice`, `tts.rate`. 목록은 `edge-tts --list-voices`로 본다. |
| 자막 문구·강조어 | 각 장면의 `caption`(줄바꿈은 `\n`), `highlight` |
| 자막 위치·크기 | `caption.center_y`, `caption.max_font_size`, `safe_area` |
| 색상 | `colors` (민트, 노란색, 남색) |
| 썸네일 문구 | `thumbnail.title`, `thumbnail.subtitle`, 배경 장면은 `thumbnail.scene` |
| 설명글 | `description` |
| 계정명 | `account` |

새 영상을 만들 때는 `config.json`을 복사해 고친 뒤 `python3 make_video.py --config 새파일.json`으로 실행한다. 직접 그리는 장면을 추가하려면 `scenes.py`에 함수를 만들고 `DRAWERS`에 등록한다.

## 내레이션 엔진 순서

1. `assets/voice/narration.*` 파일이 있으면 그것을 쓴다.
2. `edge-tts`(API 키 불필요). `speech.platform.bing.com`에 접속할 수 있어야 한다. 프록시 환경에서는 `HTTPS_PROXY` 환경 변수를 그대로 사용한다.
3. 실패하면 `espeak-ng`(오프라인 기계음)로 대체하고 경고를 출력한다.
4. 그것도 없으면 무음 자막 미리보기로 렌더링한다.

음량은 -14 LUFS로 정규화한다. 배경음악은 넣지 않는다.

## 원칙

- 그림 안에는 글자, 로고, 워터마크, 얼굴을 넣지 않는다. 글자는 자막 레이어에서만 올린다.
- 직접 써보지 않은 제품 후기, 보장 수익, 출처 없는 통계는 대본과 설명글에 쓰지 않는다.

## 폰트

Pretendard (SIL Open Font License 1.1). 자세한 내용은 `assets/fonts/NOTICE.md`.
