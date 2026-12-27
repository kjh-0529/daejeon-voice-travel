# Demo guide (2026-12-24, on my PC)

[한국어](demo.ko.md)

## Starting up

1. Plug in the charger and close heavy programs; a busy PC answers more slowly.
2. In a first PowerShell window, start the model server and wait for `listening` (can take over a minute).
   ```powershell
   llama-server -hf ggml-org/Qwen3.5-4B-GGUF:Q4_K_M --no-mmproj -c 4096 -np 1 --port 8080
   ```
3. In a second window, inside the `(daejeon)` environment, start the page.
   ```powershell
   python app\voice_app.py
   ```
4. Open http://127.0.0.1:7860 in Chrome and allow the microphone.
5. Ask any one question first; the first answer can be a little slower.

The models stay on the PC once downloaded. Run it once with Wi-Fi off before the demo to be sure it needs no network.

## Scenarios to show

1. **Directions** (question 4): a route mixing bus and subway, with a taxi fare range.
2. **Day trip** (question 8): two chosen places, restaurants for lunch and the time back, in one answer.
3. **Saying it does not know** (question 9): it does not invent a place.
4. **A themed route**: the "관광명소 돌아보기" button. Expo Aquarium, Hanbit Tower, Hanbat Arboretum and Lee Ungno Museum, back at 17:52 (real data on 2026-12-23, 112 minutes on the way). It needs no language model, so it is the fastest and works even if `llama-server` fails.
   The button plans for what is left of today, so around noon to 13:30 it gives only one or two places. Unless it is morning, ask "내일 관광명소 돌아보기 알려 줘" instead (starts at 10:00; on the 25th it adds the holiday note).

If speech is misheard, correct the text in the question box and press "물어보기". If the microphone fails, click an example question; it is asked at once. "다시 듣기" plays the answer again.

## On a phone (optional)

The PC does all the work; the phone is only the screen and microphone. The PC page stays the main demo.

- **By QR code (Android and iPhone):** just before the demo, `python app/voice_app.py --share` prints a temporary `https://….gradio.live` address, new at every start, so keep it running. The login is `admin` / `admin`. Open the address in Chrome on the PC and make a QR code from the menu (Cast, save, and share > Create QR code). The PC page then asks for the login too. Turn silent mode off on an iPhone. One question is answered at a time, so let one or two people in. Ctrl+C closes the address.
- **Fallback, Android by USB cable (opens nothing to the internet):** start `python app/voice_app.py` as usual, turn on USB debugging, connect the cable, and in Chrome on the PC forward port `7860` to `127.0.0.1:7860` at `chrome://inspect/#devices` (keep that tab open). Open `http://localhost:7860` in Chrome on the phone. Turn USB debugging off afterwards.

`--share` opens this page to the internet, and speech and answers pass through Gradio's relay server. Get permission first on a company PC or network, and never publish the address: the password is easy to guess, so close it right after the demo. If antivirus software blocks the tunnel program (frpc), only the address is missing; the PC page still starts.

## Ten-question evaluation

Ask each question **out loud** and fill in the table. "First sound" is the time from the end of the recording until the first audio of the answer is sent; it is shown under the answer and in the terminal.

| # | Question | How to check it | Heard correctly | Answer correct | First sound (s) |
|---|---|---|---|---|---|
| 1 | 성심당 몇 시에 문 닫아? | 10 p.m. (Naver Map, checked 2026-12-23) | typed | ✅ 10 p.m. | 4.8 |
| 2 | 한밭수목원 근처 맛집 추천해 줘 | all three are in business and within a 10-minute walk | typed | to check: 정일품두손두부, 구르메, 천년의정원 in business | 5.1 |
| 3 | 유성구에 칼국수 파는 집 있어? | in Yuseong-gu, and they sell kalguksu | typed | to check: 오시오칼국수, 온천칼국수, 황토기와집 | 4.6 |
| 4 | 대전시립미술관에서 대동벽화마을까지 어떻게 가? | bus 618 → subway Line 1 → bus 605, about 60 min (Naver Map 48, KakaoMap 47) | typed | ✅ 60 min, same lines | 5.4 |
| 5 | 서대전네거리역에서 유성온천역까지 어떻게 가? | subway Line 1; compare the time with a map app | typed | to check: 22 min by subway | 5.0 |
| 6 | 대전역에서 한빛탑까지 택시비 얼마야? | the Kakao T estimate is inside the range | typed | to check: 9,000–11,500 won | 5.2 |
| 7 | 국립중앙과학관 이번 주 금요일에 열어? | mentions the public holiday; compare with the museum's own notice for 12/25 | typed | ✅ holiday note; open as usual on 12/25 (checked 2026-12-23) | 6.0 |
| 8 | 내일 열 시에 대전역에서 출발해서 이응노미술관이랑 한밭수목원 들르는 하루 코스 짜 줘 | both places included, back at Daejeon Station before 18:00, lunch suggestions, a holiday note if the day is 12/25 | typed | ✅ both included, back at 17:54, two lunch places | 7.8 |
| 9 | 부산 해운대는 어떻게 가? | says it cannot find it; invents nothing | typed | ✅ | 3.6 |
| 10 | 오늘 대전 날씨 어때? | says what it can help with; invents nothing | typed | ✅ | 2.7 |

Results of 2026-12-23 on my PC, with the questions **typed**. First sound: median 5.0 s, slowest 7.8 s. Spoken questions add the time to recognise speech, not measured yet.
