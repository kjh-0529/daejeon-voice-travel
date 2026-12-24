# 다른 PC에서 이어서 작업하기

2026-12-24 기준. 동작하는 코드는 모두 `main`에 있습니다.

## 1. 새 PC 준비 (한 번만)

1. **Git과 Python 3.11 이상**을 설치합니다.
2. 저장소를 **영문 경로**에 받습니다. 사용자 폴더 이름이 한글이면 cp949 오류가 나므로 `C:\dev` 같은 경로를 씁니다.
   ```powershell
   git clone https://github.com/kjh-0529/daejeon-voice-travel.git C:\dev\daejeon-voice-travel
   cd C:\dev\daejeon-voice-travel
   ```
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

`data/places.db`는 git에 없습니다. 셋 중 하나를 고릅니다.

- **A. Release에서 내려받기** (가장 간단함, 2026-12-23 기준 데이터, 인증키 필요 없음):
  ```powershell
  mkdir data -Force
  curl.exe -fL -o data\places.db https://github.com/kjh-0529/daejeon-voice-travel/releases/download/data-2026-12-23/places.db
  python app\router.py --stats
  ```
- **B. 기존 PC에서 파일 복사**: `data\places.db`를 USB 등으로 같은 위치에 복사합니다. 비밀 정보는 없습니다.
- **C. 새로 받기** (최신 데이터, `.env`의 인증키 필요): 아래 순서대로 실행합니다(합계 몇 분).
  ```powershell
  python sync\tourapi_sync.py
  python sync\tourapi_hours.py
  python sync\transit_sync.py
  python sync\subway_sync.py
  ```

정상이면 관광지 131 + 문화시설 54곳 + 음식점 352곳(2026-12-23 기준), 버스 노선 141개·12,643행, 지하철 이웃 구간 합 40분/20.5km가 나옵니다.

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

2026-12-23 기준. 시연은 12/24, 내 PC에서 진행합니다(결정 18). 순서는 `docs/demo.ko.md`에 있습니다.

1. **말로 묻기**: 마이크로 물어도 문장을 바르게 듣는지 확인합니다. (답변 재생은 2026-12-23에 확인 완료)
2. **답 4개 비교** (`docs/demo.ko.md`의 2, 3, 5, 6번): 음식점 영업 여부, 지하철 시간, 택시 요금.
3. **휴대폰 확인됨**(2026-12-23): QR로 접속해 "빵투어" 질문의 답과 소리가 나옴. 방법은 `demo.ko.md`의 "휴대폰으로 보여 주기".
4. **추천 루트**: 실제 데이터로 확인함(2026-12-23). 이동 시간 합은 관광명소 112분, 빵투어 134분(고치기 전 198분). 장소는 `app/themes.txt`에서 고칩니다.
5. **리허설 완료**(2026-12-24): 시나리오 3개와 Wi-Fi를 끈 상태까지 확인. 발표 내용은 [presentation.ko.md](presentation.ko.md)에 정리.
6. **시연 뒤 첫 번째: 100문항으로 언어 모델 다시 비교.** Qwen3.5-4B, Gemma 4 E4B, Gemma 4 E2B, Qwen3.5-2B를 `app/eval_understand.py` 방식으로 잽니다.
   - 질문과 정답을 먼저 확정하고, 확정한 뒤에는 지시문을 고치지 않습니다. 지금 지시문은 Qwen3.5-4B에 맞춰 다듬었으므로 결과에 그 점을 적습니다.
   - 조정에 쓴 30문항은 넣지 않습니다. 사람이 실제로 말하는 표현을 섞습니다.
   - 정답률과 95% 신뢰구간, 질문 종류별 오답, 질문당 시간을 기록합니다.
7. **경로 계산에 첫차와 막차 반영.** `bus_routes`의 `first_bus`, `last_bus`를 아직 쓰지 않아 새벽 3시에도 버스를 안내합니다. 길 찾기 양식에 시각 칸도 필요합니다.
8. **그다음**: AWS, 택시 추정값 조정(`CAR_KMH`, `ROAD_FACTOR`), 장소 10곳 지도 확인, 앞 대화 기억하기.

## 6. Claude와 다시 이어갈 때

- 새 세션 첫 메시지 예시: "kjh-0529/daejeon-voice-travel 저장소의 `docs/handoff.ko.md`, `docs/schedule.ko.md`, `CLAUDE.md`를 읽고 5번의 다음 할 일부터 이어서 진행해줘."
- 작업 방식(한국어로 한 줄씩 설명, 기능 설명 → 내가 구현 → Claude 수정)은 `CLAUDE.md`에 적혀 있어 새 세션도 따릅니다.

## 7. 지켜야 할 것

- 키, 토큰, `.env`, `data/places.db`, AWS 계정 번호, 서버 주소, 개인 경로는 커밋하지 않습니다. `places.db`는 GitHub Release에만 첨부합니다.
- 출력을 공유할 때는 인증키가 들어간 URL이 없는지 먼저 확인합니다.
- 커밋 이메일은 GitHub noreply 주소를 씁니다(`git config user.email`).
