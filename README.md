# Poker Night — 오프라인 텍사스 홀덤 (vs AI)

pygame 기반의 노리밋 텍사스 홀덤 게임입니다. 인터넷 연결 없이 AI 상대(1~7명)와 플레이하며,
실제 포커 테이블처럼 카드 딜링·칩 애니메이션과 효과음이 들어 있습니다.

![table](shots/4_advisor.png)

## 주요 기능

- **2~8인 테이블** — 사람 1명 + AI 1~7명
- **캐시게임 / 토너먼트** — 캐시게임은 고정 블라인드 + 리바이, 토너먼트는 블라인드 상승 + 탈락제
- **확률 기반 AI** — 몬테카를로 승률 계산 + 성격(Tight / Loose / Aggressive / Passive / Balanced),
  난이도 3단계 (Easy / Medium / Hard)
- **ADVISOR (추천 액션)** — 내 차례에 가능한 모든 액션을 승률·팟 오즈 근거와 함께 점수화.
  목록에서 액션을 클릭하면 바로 실행됩니다 (Tab 키로 토글)
- **RANKS (족보표)** — 버튼 한 번으로 10가지 족보를 예시 카드와 함께 확인 (H 키)
- **SAVE HAND (핸드 북마크)** — 기억하고 싶은 판을 저장해 두고, 나중에 리플레이로
  베팅 흐름·카드 공개 과정을 단계별로 다시 보기 (AI 카드 공개 토글 지원)
- **게임 저장/이어하기** — 핸드 사이 자동 저장 + 일시정지 메뉴에서 수동 저장,
  메인 메뉴의 CONTINUE로 이어하기
- **완전 오프라인** — 모든 데이터는 로컬에만 저장됩니다

## 실행 방법

```bash
pip install -r requirements.txt
python main.py
```

Python 3.10 이상이 필요합니다.

## 실행 파일(.exe) 만들기

Windows에서 (해당 OS에서 빌드해야 그 OS용 실행 파일이 나옵니다):

```bat
build.bat
```

빌드가 끝나면 `dist\PokerNight.exe` 단일 파일이 생성됩니다 (콘솔 창 없이 실행).
Linux/macOS에서는 `./build.sh` 를 사용하면 `dist/PokerNight` 가 생성됩니다.

## 조작법

| 키 / 버튼 | 동작 |
|---|---|
| `F` / `C` / `R` / `A` | 폴드 / 체크·콜 / 레이즈 / 올인 |
| `Tab` | ADVISOR 패널 토글 |
| `H` | 족보표 열기/닫기 |
| `Esc` | 일시정지 메뉴 (저장, 사운드, 종료) |
| 레이즈 모드 | 슬라이더 드래그 또는 MIN / 1/2 POT / POT 버튼, Enter로 확정 |
| 핸드 종료 후 | NEXT HAND 클릭 또는 5초 후 자동 진행 (테이블 클릭으로 스킵) |

## 저장 위치

- Windows: `%APPDATA%\PokerNight\`
- Linux/macOS: `~/.local/share/PokerNight/`

`savegame.json`(이어하기), `hands/`(북마크한 핸드), `settings.json`(설정)이 저장됩니다.

## 프로젝트 구조

```
poker/            게임 엔진 (UI 없음, 순수 파이썬)
  cards.py        카드/덱
  evaluator.py    7장 족보 평가기
  game.py         노리밋 홀덤 상태 머신 (베팅, 사이드팟, 블라인드, 핸드 기록)
  ai.py           몬테카를로 승률 + 성격 기반 AI
  advisor.py      추천 액션 + 근거 생성
  saves.py        저장/불러오기 (JSON)
ui/               pygame UI
  table_view.py   테이블 렌더러 + 이벤트 기반 애니메이션 (게임/리플레이 공용)
  game_screen.py  게임 플레이 화면 (액션 바, ADVISOR, 일시정지)
  replay_screen.py 저장된 핸드 리플레이 뷰어
  screens.py      메뉴 / 게임 설정 / 저장된 핸드 목록
  cardgfx.py      카드·문양 벡터 렌더링 (이미지 에셋 불필요)
  sounds.py       코드로 합성한 효과음 (외부 파일 불필요)
tests/            엔진 퍼징 테스트 + 헤드리스 UI 스모크 테스트
```

## 테스트

```bash
python tests/test_engine.py        # 엔진: 족보, 승률, 무작위 416핸드 퍼징, 직렬화
python tests/test_ui_headless.py   # UI: 메뉴→게임→ADVISOR→북마크→이어하기→리플레이
```
