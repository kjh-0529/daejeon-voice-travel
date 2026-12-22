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
   python -m pip install uv
   uv pip install -r sync\requirements.txt -r app\requirements.txt
   uv pip install --no-deps git+https://github.com/myshell-ai/MeloTTS@209145371cff8fc3bd60d7be902ea69cbdb7965a
   ```
   마지막 줄은 음성 합성(MeloTTS)입니다. 정식 설치 패키지가 깨져 있어 이렇게 따로 받습니다.
4. 저장소 최상위에 **`.env`** 파일을 만들고 인증키를 넣습니다. 키는 data.go.kr 마이페이지의 **Decoding 키**입니다.
   ```
   DATA_GO_KR_KEY=여기에_키
   ANTHROPIC_API_KEY=여기에_키
   ```
   `ANTHROPIC_API_KEY`는 Claude 방식(`app/agent.py`)을 쓸 때만 필요합니다. Claude Console(https://platform.claude.com)에서 만든 키입니다. **Windows 환경 변수로는 등록하지 마세요.** Claude Code가 구독 대신 그 키로 요금을 낼 수 있습니다.
   `.env`는 git에 올라가지 않습니다(`.gitignore`). 채팅이나 메신저로 옮기지 말고 data.go.kr에서 다시 복사하세요.

5. 무료 로컬 모델(Qwen3.5-4B, 약 3 GB)을 준비합니다. 메모리를 약 6.6 GB 씁니다.
   ```powershell
   winget install llama.cpp
   ```
   새 PowerShell 창에서 모델 서버를 켜고 **그대로 둡니다**. 처음 한 번은 모델을 내려받습니다.
   ```powershell
   llama-server -hf ggml-org/Qwen3.5-4B-GGUF:Q4_K_M --no-mmproj -c 4096 -np 1 --port 8080
   ```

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

정상이면 관광지 131 + 문화시설 53곳(음식점은 2026-12-22에 추가, 개수 미확인), 버스 노선 141개·12,643행, 지하철 이웃 구간 합 40분/20.5km가 나옵니다.

## 3. 동작 확인

```powershell
cd sync; python -m unittest; cd ..
cd app; $env:PYTHONPATH="..\sync"; python -m unittest; cd ..
python app\router.py --from "대전시립미술관" --to "대동벽화마을"
python app\eval_understand.py
python app\local_agent.py "대전시립미술관에서 대동벽화마을까지 어떻게 가?"
python app\tts.py "618번 버스를 타고 정부청사역에서 내리세요." out.wav
python app\eval_understand.py --voice
python app\voice_app.py
```
마지막 명령은 음성 화면입니다. 처음에는 음성 모델 약 1.2 GB를 받습니다. 준비되면 브라우저에서 http://127.0.0.1:7860 을 여세요.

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

1. ✅ 지하철 역 22개 위치 확인 (2026-12-22).
2. ✅ 경로 1이 지도 앱과 같은 618번 → 정부청사역 → 대동역으로 나옴: 60분(지도 47~48분).
3. **택시 추정 검증**: 경로 3개의 자동차 거리·시간과 카카오T 요금을 지도 앱에서 확인해 `app/router.py`의 `CAR_KMH`, `ROAD_FACTOR`를 맞춥니다. 요금 상수는 대전시 공식 고시로 확인합니다.
4. **Day 3 손 검사**: 장소 10곳 지도 확인, `python sync\tourapi_hours.py --report-only --status partial` 검토.
5. **Day 5**: 하루 일정 초안 `app/itinerary.py`를 실제 데이터로 실행해 확인: `python app\itinerary.py --from "대전역"`
6. **Day 6~7**: LLM 선택(결정 14), 음성(Whisper small + TTS), Gradio, AWS 배포, HTTPS, 10문항 평가, README. 세부 일정은 `docs/schedule.ko.md`에 있습니다.

## 6. Claude와 다시 이어갈 때

- 새 세션 첫 메시지 예시: "kjh-0529/daejeon-voice-travel 저장소의 `docs/handoff.ko.md`, `docs/schedule.ko.md`, `CLAUDE.md`를 읽고 5번의 다음 할 일부터 이어서 진행해줘."
- 작업 방식(한국어로 한 줄씩 설명, 기능 설명 → 내가 구현 → Claude 수정)은 `CLAUDE.md`에 적혀 있어 새 세션도 따릅니다.

## 7. 지켜야 할 것

- 키, 토큰, `.env`, `data/places.db`, AWS 계정 번호, 서버 주소, 개인 경로는 커밋하지 않습니다.
- 출력을 공유할 때는 인증키가 들어간 URL이 없는지 먼저 확인합니다.
- 커밋 이메일은 GitHub noreply 주소를 씁니다(`git config user.email`).
