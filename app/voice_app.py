"""The voice page: press, speak, read and hear the answer. Everything runs on this computer.

Start llama-server first (see local_agent.py), then from the repository root:
    python app/voice_app.py
and open http://127.0.0.1:7860. A browser gives a page the microphone only on this address or
over HTTPS.
"""
import argparse
import os
import sqlite3
import sys
import time

os.environ.setdefault("GRADIO_ANALYTICS_ENABLED", "False")
sys.path.insert(0, os.path.dirname(__file__))
import gradio as gr  # noqa: E402
import numpy as np  # noqa: E402
import requests  # noqa: E402

from itinerary import day_router  # noqa: E402
from local_agent import URL, LocalAssistant  # noqa: E402
from stt import Listener  # noqa: E402
from tts import PAUSE_S, Speaker  # noqa: E402

EXAMPLES = ["대전시립미술관에서 대동벽화마을까지 어떻게 가?",
            "내일 10시에 대전역에서 출발해서 이응노미술관이랑 한밭수목원 들르는 하루 코스 짜줘",
            "한밭수목원 근처 맛집 추천해줘", "국립중앙과학관 이번 주 금요일에 열어?"]

# Speakers and Bluetooth earphones sleep when nothing plays and swallow the first sound while waking.
LEAD_S = 0.3  # silence before the first sentence
KEEP_AWAKE = """() => {  // noise far too quiet to hear, from the first click or key press on
    const start = () => {
        if (window.keepAwake) return;
        const ctx = window.keepAwake = new AudioContext();
        const buffer = ctx.createBuffer(1, ctx.sampleRate, ctx.sampleRate);
        const samples = buffer.getChannelData(0);
        for (let i = 0; i < samples.length; i++) samples[i] = (Math.random() - 0.5) * 0.0002;
        const noise = ctx.createBufferSource();
        noise.buffer = buffer;
        noise.loop = true;
        noise.connect(ctx.destination);
        noise.start();
    };
    for (const event of ["click", "keydown"]) document.addEventListener(event, start, {capture: true});
}"""


def build(listener, assistant, speaker):
    def hear(audio):
        """Fills in the question and empties the recorder for the next one."""
        began = time.time()  # the recording has just stopped
        text = listener.hear(audio) if audio else ""
        note = f"듣기 {time.time() - began:.1f}초" if text else "죄송해요, 잘 듣지 못했어요. 버튼을 누르고 한 번 더 말씀해 주시겠어요?"
        return text, None, "", note, began

    def answer(question, note, began):
        """The last value starts speak(), and does nothing when it is unchanged."""
        if not question.strip():
            return "", note, gr.skip()
        try:
            text = assistant.ask(question)
        except requests.ConnectionError:
            return "", "죄송해요, 안내를 준비하고 있어요. (진행자: llama-server를 켜 주세요.)", gr.skip()
        except (requests.RequestException, ValueError, KeyError) as e:
            if getattr(getattr(e, "response", None), "status_code", None) == 503:
                return "", "안내를 준비하고 있어요. 1분쯤 뒤에 다시 물어봐 주시겠어요?", gr.skip()
            print(f"The model did not answer properly: {e!r}")
            return "", "죄송해요, 답변을 준비하지 못했어요. 잠시 뒤에 다시 물어봐 주시겠어요?", gr.skip()
        print(f"Q: {question}\nA: {text}\n{assistant.describe_stats()}")
        return text, " · ".join(filter(None, (note, f"답 {assistant.stats['seconds']:.1f}초"))), (text, began)

    def speak(answered, note):
        """One sentence after another; each is sent when the one before has finished playing."""
        text, began = answered
        ends = 0
        for sentence in speaker.say(text):
            time.sleep(max(0, ends - time.time()))
            if not ends:
                sentence = np.concatenate([np.zeros(int(speaker.rate * LEAD_S), sentence.dtype), sentence])
                note += f" · 첫 소리까지 모두 {time.time() - began + LEAD_S:.1f}초"
                print(note)
            yield (speaker.rate, sentence), note
            ends = time.time() + len(sentence) / speaker.rate + PAUSE_S

    with gr.Blocks(title="대전 여행 비서") as page:
        gr.Markdown("# 대전 여행 비서\n대전 여행, 제가 도와드릴게요. 녹음 버튼을 누르고 말씀하신 뒤 정지를 눌러 주세요. 글로 물어보셔도 좋아요.")
        mic = gr.Audio(sources=["microphone"], type="filepath", label="말로 물어보기")
        question = gr.Textbox(label="질문", placeholder="잘못 들었으면 여기서 고쳐서 다시 물어보세요", lines=2)
        ask = gr.Button("물어보기", variant="primary")
        reply = gr.Textbox(label="답변", lines=6, max_lines=30, interactive=False)
        voice = gr.Audio(label="답변 듣기", autoplay=True, interactive=False)
        status = gr.Markdown()
        asked = gr.State(0.0)  # when the recording stopped or the button was pressed
        answered = gr.State(None)  # (answer, asked)
        gr.Examples(EXAMPLES, question, label="질문 예시")

        heard = mic.stop_recording(hear, mic, [question, mic, reply, status, asked])
        chain = dict(fn=answer, inputs=[question, status, asked], outputs=[reply, status, answered],
                     concurrency_id="answer")
        heard.then(**chain)
        for typed in (ask.click, question.submit):
            typed(lambda: ("", "", time.time()), None, [reply, status, asked]).then(**chain)
        # Speaking holds its place until the sound ends, so other visitors must not wait for it.
        # One event for all questions: with one for each, stopping the old speech could also stop the new.
        # "multiple": right after an interruption the page still counts the old speech as running.
        spoken = answered.change(speak, [answered, status], [voice, status], concurrency_limit=None,
                                 trigger_mode="multiple")
        for new_question in (mic.start_recording, ask.click, question.submit):  # stop talking
            new_question(lambda: None, None, voice, cancels=spoken)
        page.load(None, js=KEEP_AWAKE)
    return page


def main():
    sys.stdout.reconfigure(errors="replace")  # Windows pipes use cp949, which lacks some characters
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--db", default="data/places.db")
    ap.add_argument("--url", default=URL, help="where llama-server listens")
    ap.add_argument("--port", type=int, default=7860)
    args = ap.parse_args()
    if not os.path.exists(args.db):
        sys.exit(f"{args.db} not found; run the sync scripts first (docs/handoff.ko.md).")
    print("Loading the speech models (the first start downloads about 1.2 GB) ...")
    conn = sqlite3.connect(args.db, check_same_thread=False)  # read only, one question at a time
    assistant = LocalAssistant(conn, args.url)
    day_router(conn, assistant.today, assistant.routers)  # so the first question does not wait for it
    speaker = Speaker()
    list(speaker.say("안녕하세요."))  # the first sentence is slower
    page = build(Listener(conn), assistant, speaker)
    page.launch(server_name="127.0.0.1", server_port=args.port)


if __name__ == "__main__":
    main()
