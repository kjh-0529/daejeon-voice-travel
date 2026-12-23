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
import tempfile
import time
import wave

os.environ.setdefault("GRADIO_ANALYTICS_ENABLED", "False")
sys.path.insert(0, os.path.dirname(__file__))
import gradio as gr  # noqa: E402
import requests  # noqa: E402

from itinerary import day_router  # noqa: E402
from local_agent import URL, LocalAssistant  # noqa: E402
from stt import Listener  # noqa: E402
from tts import Speaker  # noqa: E402

EXAMPLES = ["대전시립미술관에서 대동벽화마을까지 어떻게 가?",
            "내일 10시에 대전역에서 출발해서 이응노미술관이랑 한밭수목원 들르는 하루 코스 짜줘",
            "한밭수목원 근처 맛집 추천해줘", "국립중앙과학관 이번 주 금요일에 열어?"]

LEAD_S = 0.3  # before the first sentence
# The page's own player. Gradio's makes a new player for every answer and swaps the file for every
# sentence, and on a real PC the first seconds went missing. Here one sound stream stays open from the
# first click (with noise too quiet to hear, so speakers and earphones do not fall asleep), and
# sentences are queued on its clock.
PLAYER = """() => {
    const v = window.voice = {id: "", stopped: "", seen: 0, sentences: [], playing: [], next: 0, loading: Promise.resolve()};
    v.open = () => {
        if (v.ctx) return v.ctx.resume();
        const ctx = v.ctx = new AudioContext({latencyHint: "playback"});
        const quiet = ctx.createBuffer(1, ctx.sampleRate, ctx.sampleRate);
        quiet.getChannelData(0).forEach((_, i, all) => { all[i] = (Math.random() - 0.5) * 0.0002; });
        v.out = ctx.createGain();
        v.out.connect(ctx.destination);
        const noise = new AudioBufferSourceNode(ctx, {buffer: quiet, loop: true});
        noise.connect(v.out);
        noise.start();
    };
    v.play = sentence => {
        const source = new AudioBufferSourceNode(v.ctx, {buffer: sentence});
        source.connect(v.out);
        const at = Math.max(v.next, v.ctx.currentTime + (v.next ? 0.05 : LEAD_S));
        source.start(at);
        v.next = at + sentence.duration;
        v.playing.push(source);
    };
    v.silence = () => { v.playing.forEach(source => source.stop()); v.playing = []; v.next = 0; };
    v.stop = () => { v.silence(); v.stopped = v.id; };
    v.replay = () => { v.open(); v.silence(); v.stopped = ""; v.sentences.forEach(v.play); };
    v.add = files => {  // every sentence so far of one answer; names are "<time asked>_<number>.wav"
        if (!files || !files.length) return;
        const id = files[0].orig_name.split("_")[0];
        if (Number(id) < Number(v.id)) return;  // an older answer that came late
        if (id !== v.id) { v.silence(); Object.assign(v, {id, seen: 0, sentences: []}); }
        v.open();
        for (const file of files.slice(v.seen)) v.loading = v.loading.then(async () => {
            const sentence = await v.ctx.decodeAudioData(await (await fetch(file.url)).arrayBuffer());
            if (v.id !== id) return;
            v.sentences.push(sentence);
            if (v.stopped !== id) v.play(sentence);
        }).catch(console.error);
        v.seen = files.length;
    };
    for (const event of ["click", "keydown"]) document.addEventListener(event, v.open, {capture: true});
}""".replace("LEAD_S", str(LEAD_S))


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

    folder = tempfile.mkdtemp(prefix="daejeon-voice-")

    def speak(answered, note):
        """The sound files so far, one more for each sentence; the page plays them in order."""
        text, began = answered
        files = []
        for sentence in speaker.say(text):
            files.append(os.path.join(folder, f"{began:.3f}_{len(files)}.wav"))
            with wave.open(files[-1], "wb") as f:
                f.setparams((1, 2, speaker.rate, 0, "NONE", ""))
                f.writeframes(sentence.tobytes())
            if len(files) == 1:
                note += f" · 첫 소리까지 모두 {time.time() - began + LEAD_S:.1f}초"
                print(note)
            yield files, note

    with gr.Blocks(title="대전 여행 비서") as page:
        gr.Markdown("# 대전 여행 비서\n대전 여행, 제가 도와드릴게요. 녹음 버튼을 누르고 말씀하신 뒤 정지를 눌러 주세요. 글로 물어보셔도 좋아요.")
        mic = gr.Audio(sources=["microphone"], type="filepath", label="말로 물어보기")
        question = gr.Textbox(label="질문", placeholder="잘못 들었으면 여기서 고쳐서 다시 물어보세요", lines=2)
        ask = gr.Button("물어보기", variant="primary")
        reply = gr.Textbox(label="답변", lines=6, max_lines=30, interactive=False)
        with gr.Row():
            gr.Button("🔊 다시 듣기").click(None, js="() => voice.replay()")
            gr.Button("⏹ 멈추기").click(None, js="() => voice.stop()")
        sounds = gr.File(file_count="multiple", visible="hidden")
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
        # One event for all questions: with one for each, stopping the old speech could also stop the new.
        # "multiple": right after an interruption the page still counts the old speech as running.
        spoken = answered.change(speak, [answered, status], [sounds, status], concurrency_limit=None,
                                 trigger_mode="multiple")
        for new_question in (mic.start_recording, ask.click, question.submit):  # stop talking
            new_question(None, js="() => voice.stop()", cancels=spoken)
        sounds.change(None, sounds, js="files => voice.add(files)")
        page.load(None, js=PLAYER)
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
