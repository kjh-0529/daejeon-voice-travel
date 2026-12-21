# 다른 PC에서 이어서 작업하기

2026-12-21 기준. 작업 브랜치는 `claude/focused-hopper-vhspmx`이고, 아직 `main`에 합쳐지지 않았습니다.

## 1. 새 PC 준비 (한 번만)

1. **Git과 Python 3.11 이상**을 설치합니다.
2. 저장소를 **영문 경로**에 받습니다. 사용자 폴더 이름이 한글이면 cp949 오류가 나므로 `C:\dev` 같은 경로를 씁니다.
   ```powershell
   git clone https://github.com/kjh-0529/daejeon-voice-travel.git C:\dev\daejeon-voice-travel
   cd C:\dev\daejeon-voice-travel
   git checkout claude/focused-hopper-vhspmx
   ```
   GitHub에서 PR로 `main`에 합쳤다면 `git checkout main`을 씁니다.
3. 가상환경을 만들고 패키지를 설치합니다.
   ```powershell
   Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
   python -m venv .venv --prompt daejeon
   .venv\Scripts\activate
   pip install -r sync\requirements.txt
   ```
4. 저장소 최상위에 **`.env`** 파일을 만들고 인증키를 넣습니다. 키는 data.go.kr 마이페이지의 **Decoding 키**입니다.
   ```
   DATA_GO_KR_KEY=여기에_키
   ```
   `.env`는 git에 올라가지 않습니다(`.gitignore`). 채팅이나 메신저로 옮기지 말고 data.go.kr에서 다시 복사하세요.

## 2. 데이터 다시 받기

`data/places.db`는 git에 없습니다. 둘 중 하나를 고릅니다.

- **A. 기존 PC에서 파일 복사**: `data\places.db`를 USB 등으로 같은 위치에 복사합니다. 비밀 정보는 없습니다.
- **B. 새로 받기**: 아래 순서대로 실행합니다(합계 몇 분).
  ```powershell
  python sync\tourapi_sync.py
  python sync\tourapi_hours.py
  python sync\transit_sync.py
  python sync\subway_sync.py
  ```

정상이면 관광지 131 + 문화시설 53곳, 버스 노선 141개·12,643행, 지하철 이웃 구간 합 40분/20.5km가 나옵니다.

## 3. 동작 확인

```powershell
cd sync; python -m unittest; cd ..
cd app; $env:PYTHONPATH="..\sync"; python -m unittest; cd ..
python app\router.py --from "대전시립미술관" --to "대동벽화마을"
```

## 4. AWS (필요할 때만)

- 로그인 정보는 **PC마다 새로** 만듭니다. `~\.aws` 폴더나 credentials 파일을 복사하지 마세요.
- AWS CLI는 **MSI 설치본**(Program Files)을 씁니다. 사용자 폴더 설치본은 cp949 오류가 납니다.
  ```powershell
  aws configure set region ap-southeast-2 --profile daejeon
  aws login --profile daejeon
  aws sts get-caller-identity --profile daejeon
  ```
- 출력에 나오는 12자리 계정 번호는 어디에도 붙여 넣거나 커밋하지 마세요(`Arn`, `accountId` 포함).
- Claude Code에서 AWS 도구를 쓰려면:
  ```powershell
  claude mcp add aws-mcp -e AWS_MCP_PROXY_PROFILES=daejeon -- uvx mcp-proxy-for-aws-cli@latest https://aws-mcp.us-east-1.api.aws/mcp --metadata INSTALL_SOURCE=aws-cli
  ```
- 인스턴스를 켜기 전에 AWS Settings에서 **예산 알림 $50, 지출 한도 $100**을 먼저 설정합니다. GPU(g4dn) 한도 증가 요청은 대기 중이었습니다. 승인 전이면 c7i.4xlarge를 씁니다.

## 5. 지금 하던 일 (다음 할 일)

1. **지하철 역 위치 확인**(커밋 98b26d1 이후 재실행 필요): `python sync\subway_sync.py`
   - `Stations with no position at all: none`인지 확인합니다.
   - 대동·중앙로·서대전네거리·오룡·용문·탄방·현충원 줄에 나온 정류장 이름이 그 역 근처가 맞는지 확인합니다.
   - `Neighbours further apart than their track allows: none`인지 확인합니다.
2. **경로 1 재실행**: 시립미술관→대동벽화마을에 `subway Line 1`이 나오고 66분이 50분 안팎으로 줄어드는지 봅니다(지도 앱 47~48분).
3. **택시 추정 검증**: 경로 3개의 자동차 거리·시간과 카카오T 요금을 지도 앱에서 확인해 `app/router.py`의 `CAR_KMH`, `ROAD_FACTOR`를 맞춥니다. 요금 상수는 대전시 공식 고시로 확인합니다.
4. **Day 3 손 검사**: 장소 10곳 지도 확인, `python sync\tourapi_hours.py --report-only --status partial` 검토.
5. **Day 5**: 하루 일정 만들기(장소 + 경로 계산 + 운영시간 `ok`만 사용).
6. **Day 6~7**: LLM 선택(결정 14), 음성(Whisper small + TTS), Gradio, AWS 배포, HTTPS, 10문항 평가, README. 세부 일정은 `docs/schedule.ko.md`에 있습니다.

## 6. Claude와 다시 이어갈 때

- 새 세션 첫 메시지 예시: "kjh-0529/daejeon-voice-travel 저장소의 `docs/handoff.ko.md`, `docs/schedule.ko.md`, `CLAUDE.md`를 읽고 5번의 다음 할 일부터 이어서 진행해줘."
- 작업 방식(한국어로 한 줄씩 설명, 기능 설명 → 내가 구현 → Claude 수정)은 `CLAUDE.md`에 적혀 있어 새 세션도 따릅니다.

## 7. 지켜야 할 것

- 키, 토큰, `.env`, `data/places.db`, AWS 계정 번호, 서버 주소, 개인 경로는 커밋하지 않습니다.
- 출력을 공유할 때는 인증키가 들어간 URL이 없는지 먼저 확인합니다.
- 커밋 이메일은 GitHub noreply 주소를 씁니다(`git config user.email`).
