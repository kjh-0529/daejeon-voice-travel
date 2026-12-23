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

## Three scenarios to show

1. **Directions** (question 4): a route mixing bus and subway, with a taxi fare range.
2. **Day trip** (question 8): two chosen places, restaurants for lunch and the time back, in one answer.
3. **Saying it does not know** (question 9): it does not invent a place.

If speech is misheard, correct the text in the question box and press "물어보기". If the microphone fails, click an example question.

## Ten-question evaluation

Ask each question **out loud** and fill in the table. "First sound" is the time from the end of the recording until the first audio of the answer is sent; it is shown under the answer and in the terminal.

| # | Question | How to check it | Heard correctly | Answer correct | First sound (s) |
|---|---|---|---|---|---|
| 1 | 성심당 몇 시에 문 닫아? | 10 p.m. (Naver Map, checked 2026-12-23) | | | |
| 2 | 한밭수목원 근처 맛집 추천해 줘 | all three are in business and within a 10-minute walk | | | |
| 3 | 유성구에 칼국수 파는 집 있어? | in Yuseong-gu, and they sell kalguksu | | | |
| 4 | 대전시립미술관에서 대동벽화마을까지 어떻게 가? | bus 618 → subway Line 1 → bus 605, about 60 min (map apps: 47–48) | | | |
| 5 | 서대전네거리역에서 유성온천역까지 어떻게 가? | subway Line 1; compare the time with a map app | | | |
| 6 | 대전역에서 한빛탑까지 택시비 얼마야? | the Kakao T estimate is inside the range | | | |
| 7 | 국립중앙과학관 이번 주 금요일에 열어? | mentions the public holiday; compare with the museum's own notice for 12/25 | | | |
| 8 | 내일 열 시에 대전역에서 출발해서 이응노미술관이랑 한밭수목원 들르는 하루 코스 짜 줘 | both places included, back at Daejeon Station before 18:00, lunch suggestions, a holiday note if the day is 12/25 | | | |
| 9 | 부산 해운대는 어떻게 가? | says it cannot find it; invents nothing | | | |
| 10 | 오늘 대전 날씨 어때? | says what it can help with; invents nothing | | | |
