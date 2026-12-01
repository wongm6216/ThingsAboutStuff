import argparse, json, math, os, queue, threading, time
from contextlib import nullcontext
from pathlib import Path
import cv2, mediapipe as mp, serial, sounddevice as sd
from dotenv import load_dotenv
from giga_audio import studio_pcm
from jarvis_canvas import CanvasLink
from jarvis_tools import PRESET_COMMANDS
from jarvis_wake import WakeGate

p=argparse.ArgumentParser()
p.add_argument('port'); p.add_argument('--camera',type=int,default=0)
p.add_argument('--model',default='vosk-model-small-en-us-0.15')
p.add_argument('--offline', action='store_true', help='Use local voice commands with Vosk')
p.add_argument('--mic', choices=('giga', 'mac'), default='giga', help='Select the GIGA Display Shield or Mac microphone')
a=p.parse_args(); root=Path(__file__).resolve().parent
load_dotenv(root / ".env")
commands=queue.Queue(); audio=queue.Queue(maxsize=20); stop=threading.Event(); level=0
realtime = None
canvas = CanvasLink(commands, on_audio=lambda raw: accept_audio(studio_pcm(raw, sample_rate)) if a.mic=='giga' else None)
if not a.offline:
    if not os.getenv("OPENAI_API_KEY"):
        p.error("Set OPENAI_API_KEY in Studio/.env or your shell, or use --offline.")
    from jarvis_realtime import RATE, RealtimeVoice
    wake_model = root / a.model
    if not wake_model.is_dir():
        p.error(f"Missing local Vosk model: {wake_model}. See README.md.")
    realtime = RealtimeVoice(commands, stop, wake_model, canvas)
    sample_rate = RATE
else:
    from vosk import Model, KaldiRecognizer
    sample_rate = 16000
    model = Model(str(root/a.model))
    rec = KaldiRecognizer(model, sample_rate)


def accept_audio(raw):
    global level
    samples=memoryview(raw).cast('h')
    rms=math.sqrt(sum(v*v for v in samples)/max(1,len(samples)))
    # Ignore the idle noise floor and retain a short decay so speech is visible.
    target = min(255, max(0, int((rms - 60) / 3)))
    level = max(target, int(level * 0.72))
    if realtime:
        realtime.mic(raw, rms)
        return
    try: audio.put_nowait(raw)
    except queue.Full: pass


def callback(indata,frames,timing,status):
    accept_audio(bytes(indata))


def read_board(board):
    try:
        while not stop.is_set():
            data=board.read(min(board.in_waiting,65536) or 1)
            if data and canvas.feed(data) and realtime:
                realtime.touch_listen.set()
    except serial.SerialException:
        if not stop.is_set():
            stop.set()
            print('GIGA serial connection lost.', flush=True)

def voice():
    wake = WakeGate()
    while not stop.is_set():
        try:
            raw = audio.get(timeout=.2)
        except queue.Empty:
            continue
        if rec.AcceptWaveform(raw):
            command = PRESET_COMMANDS.get(wake.command(json.loads(rec.Result()).get("text", "")))
            if command:
                commands.put(command)


class AirPen:
    """Turn MediaPipe's thumb/index geometry into a stable pen signal."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.point = None
        self.down = False
        self.contact_frames = 0
        self.release_frames = 0
        self.missed_frames = 0

    def missing(self):
        self.missed_frames += 1
        if self.down and self.missed_frames == 1:
            return (*self.point, True)
        self.reset()
        return 0, 0, False

    def update(self, hand, width, height):
        self.missed_frames = 0
        thumb, tip, wrist, palm = hand[4], hand[8], hand[0], hand[9]
        palm_size = math.hypot((palm.x-wrist.x)*width, (palm.y-wrist.y)*height)
        gap = math.hypot((tip.x-thumb.x)*width, (tip.y-thumb.y)*height,
                         (tip.z-thumb.z)*width)
        ratio = gap / max(1, palm_size)
        was_down = self.down
        if self.down:
            self.release_frames = self.release_frames + 1 if ratio >= .30 or palm_size < 15 else 0
            if self.release_frames == 1:
                return (*self.point, True)
            if self.release_frames >= 2:
                self.down = False
                self.contact_frames = 0
        else:
            self.release_frames = 0
            self.contact_frames = self.contact_frames + 1 if ratio <= .19 and palm_size >= 15 else 0
            self.down = self.contact_frames >= 2

        target = (tip.x, tip.y)
        if self.point is None or (self.down and not was_down):
            self.point = target
        else:
            old_x, old_y = self.point
            dx, dy = target[0]-old_x, target[1]-old_y
            # Smooth tiny movements and catch up quickly on longer strokes.
            speed = math.hypot(dx, dy)
            if speed > .20:
                self.down = False
                self.contact_frames = 0
                self.point = target
            else:
                gain = min(.85, .22 + 12*speed)
                self.point = (old_x+gain*dx, old_y+gain*dy)
        return (*self.point, self.down)


options = mp.tasks.vision.GestureRecognizerOptions(
    base_options=mp.tasks.BaseOptions(model_asset_path=str(root/"gesture_recognizer.task")),
    running_mode=mp.tasks.vision.RunningMode.VIDEO,
)
cam=cv2.VideoCapture(a.camera,cv2.CAP_AVFOUNDATION)
if not cam.isOpened():
    cam.release(); raise RuntimeError('Camera unavailable; try --camera 0 and check permissions')
mic_stream = (sd.RawInputStream(samplerate=sample_rate,blocksize=sample_rate//20,dtype='int16',
                                channels=1,callback=callback) if a.mic=='mac' else nullcontext())
try:
    with serial.Serial(a.port,9600,timeout=.025,write_timeout=1) as board, mic_stream, mp.tasks.vision.GestureRecognizer.create_from_options(options) as hand_model:
        receiver=threading.Thread(target=read_board,args=(board,),daemon=True)
        receiver.start()
        try:
            if a.mic=='giga':
                deadline=time.monotonic()+5
                while not canvas.mic_ready.is_set() and not canvas.mic_failed.is_set() and not stop.is_set():
                    if time.monotonic() >= deadline:
                        break
                    board.write(b'P,START\n')
                    canvas.mic_ready.wait(.5)
                if not canvas.mic_ready.is_set() or canvas.mic_failed.is_set():
                    raise RuntimeError('GIGA microphone did not start. Check the updated firmware or use --mic mac.')
                print('Voice input: GIGA Display Shield microphone.', flush=True)
            else:
                print('Voice input: Mac microphone.', flush=True)
            threading.Thread(target=realtime.run if realtime else voice,daemon=True).start()
            threading.Thread(target=canvas.refine_from_panel,args=(realtime.client if realtime else None,stop),daemon=True).start()
            if realtime:
                threading.Thread(target=canvas.recognize_handwriting,args=(realtime.client,stop),daemon=True).start()
            smooth=None; air_pen=AirPen(); frame_ms=-1
            panel_next=0.0
            mic_ping=time.monotonic()
            mic_started=mic_ping
            while not stop.is_set():
                ok,frame=cam.read()
                if not ok: raise RuntimeError('Camera frame unavailable')
                frame=cv2.flip(frame,1)
                frame_ms = max(frame_ms + 1, time.monotonic_ns() // 1_000_000)
                image = mp.Image(image_format=mp.ImageFormat.SRGB,
                                 data=cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
                result = hand_model.recognize_for_video(image, frame_ms)
                pitch=brightness=x=y=0; down=False
                pen_state = "UP"
                if result.hand_landmarks:
                    h=result.hand_landmarks[0]; palm=sum(h[i].y for i in (5,9,13,17))/4
                    height=max(0,min(1,(.85-palm)/.65)); smooth=height if smooth is None else smooth+.25*(height-smooth)
                    pitch=220+round(660*smooth); brightness=10+round(245*smooth)
                    frame_h, frame_w = frame.shape[:2]
                    sx, sy, down = air_pen.update(h, frame_w, frame_h)
                    if result.gestures and result.gestures[0]:
                        pose = result.gestures[0][0]
                        if pose.category_name == "Open_Palm" and pose.score >= 0.6:
                            pen_state = "PALM"
                    x=round(1000*max(0,min(1,sx))); y=round(1000*max(0,min(1,sy)))
                    cursor = (round(x * (frame_w-1)/1000), round(y * (frame_h-1)/1000))
                    cv2.circle(frame, cursor, 6 if down else 9,
                               (0,255,0) if down else (255,180,0), -1 if down else 2, cv2.LINE_AA)
                else:
                    smooth = None
                    sx, sy, down = air_pen.missing()
                    x=round(1000*max(0,min(1,sx))); y=round(1000*max(0,min(1,sy)))
                if down:
                    pen_state = "DOWN"
                board.write(f'H,{pitch},{brightness},{x},{y},{level},{pen_state}\n'.encode())
                now = time.monotonic()
                if a.mic=='giga' and now >= mic_ping:
                    board.write(b'P,PING\n')
                    if now-(canvas.last_audio or mic_started)>4:
                        raise RuntimeError('GIGA microphone stopped sending audio. Reconnect and restart Studio.')
                    mic_ping=now+1
                if realtime and now >= panel_next:
                    panel_next = now + .08
                    state, volume = realtime.display_activity()
                    board.write(f'J,{state},{volume}\n'.encode('ascii'))
                while not commands.empty():
                    item = commands.get_nowait()
                    packets = item if isinstance(item, list) else ["V," + item]
                    board.write(("\n".join(packets) + "\n").encode("ascii"))
                cv2.putText(frame,f'{pitch} Hz | {"DRAWING" if down else "LIFTED"} | Mic {level}',(15,35),cv2.FONT_HERSHEY_SIMPLEX,.7,(0,255,0),2)
                if realtime:
                    cv2.putText(frame, realtime.status(), (15,65),
                                cv2.FONT_HERSHEY_SIMPLEX,.65,(0,255,255),2)
                cv2.imshow('Studio',frame)
                key = cv2.waitKey(1) & 255
                if key == ord('q'):
                    break
        finally:
            stop.set()
            try: board.write(b'P,STOP\nH,0,0,0,0,0,UP\nV,STOP\nV,SLEEP\n')
            except serial.SerialException: pass
            receiver.join(timeout=.2)
finally:
    stop.set(); cam.release(); cv2.destroyAllWindows()
