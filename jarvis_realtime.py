"""Streaming OpenAI conversation with local wake word and automatic turn detection."""
import base64
import json
import os
import queue
import threading
import time
from urllib.parse import urlencode

import numpy as np
import sounddevice as sd
from vosk import KaldiRecognizer, Model
import websocket
from openai import OpenAI

from jarvis_tools import TOOLS, calculate, canvas_request, packets_for, quick_request
from jarvis_wake import WAKE_WORD, WakeGate

RATE = 24000
SILENT_REPLY = "[IGNORE]"
ADDRESS_STYLE = "Address the listener directly as 'you'. Never address them by name, nickname, or title. "
INTRODUCTION = "Hey, I'm Jarvis, your personal assistant"
ACTION_REPLIES = {
    "compose": "Done. The GIGA received the melody.",
    "control_studio": "Done. The GIGA processed the command.",
    "draw": "Done. I added it to Air Canvas.",
    "draw_new": "Done. Your new drawing is on Air Canvas.",
    "refine_canvas": "I updated the canvas.",
    "set_strip_color": "Done. The GIGA updated the strip color.",
}
PAUSE_BYTES = round(RATE * 2 * .85)
TURN_LIMIT_BYTES = RATE * 2 * 35
_chime_time = np.arange(RATE * 12 // 100) / RATE
ACK_CHIME = (2700 * np.sin(2 * np.pi * 740 * _chime_time)
             * np.sin(np.pi * _chime_time / .12)**2).astype('<i2').tobytes()


def read_reply(answer):
    return ("Read this prepared reply aloud faithfully without adding commentary. "
            "Speak mathematical notation naturally: " + json.dumps(answer))


def wake_transcript(result):
    alternatives = result.get("alternatives", [])
    heard = alternatives[0]["text"] if alternatives else result.get("text", "")
    if WAKE_WORD.match(heard):
        return heard
    for entry in alternatives[1:]:
        candidate = entry["text"]
        if WAKE_WORD.match(candidate):
            return candidate
    return heard


def direct_answer(response):
    answer = " ".join(
        part["text"] for item in response.get("output", []) if item["type"] == "message"
        for part in item.get("content", []) if part["type"] == "output_text"
    ).strip()
    return answer if answer and SILENT_REPLY not in answer.upper() else ""


def tool_reply_instruction(results):
    replies = []
    for result in results:
        if result.get("error"):
            replies.append(result["error"])
        elif "result" in result:
            replies.append(result["result"])
        else:
            replies.append(ACTION_REPLIES.get(result["tool"], "Command sent."))
    return "Say these outcomes aloud in order. Read any numbers naturally: " + json.dumps(replies)


class RealtimeVoice:
    def __init__(self, commands, stop, wake_model, canvas=None):
        self.commands = commands
        self.stop = stop
        self.canvas = canvas
        self.introduced = False
        self.audio = queue.Queue(maxsize=160)
        self.wake = KaldiRecognizer(Model(str(wake_model)), 16000)
        self.wake.SetMaxAlternatives(5)
        self.wake_gate = WakeGate()
        self.touch_listen = threading.Event()
        self.wake_preview = False
        self.wake_matches = 0
        self.preview_after = 0.0
        self.utterance = bytearray()
        self.capture = bytearray()
        self.capture_transcript = ""
        self.quiet_bytes = 0
        self.noise_floor = 40.0
        self.started_while_armed = False
        self.followup_after_playback = False
        self.ready = threading.Event()
        self.busy = threading.Event()
        self.playback = bytearray()
        self.pending_audio = bytearray()
        self.playback_lock = threading.Lock()
        self.output_tail = 0.0
        self.output_level = 0
        self.client = OpenAI(timeout=65, max_retries=0)

    def speaking(self):
        with self.playback_lock:
            return bool(self.playback) or time.monotonic() < self.output_tail

    def display_activity(self):
        if not self.ready.is_set():
            return 0, 0
        with self.playback_lock:
            if time.monotonic() < self.output_tail:
                return 4, self.output_level
        if self.busy.is_set():
            return 3, 0
        if (self.capture or self.started_while_armed or self.wake_gate.armed()
                or self.wake_preview or self.touch_listen.is_set()):
            return 2, 0
        return 1, 0

    def status(self):
        return ("JARVIS disconnected / connecting", 'Say "Jarvis" or tap Listen',
                "JARVIS listening for your request", "JARVIS thinking", "JARVIS speaking")[self.display_activity()[0]]

    def mic(self, raw, rms):
        if not self.ready.is_set() or self.busy.is_set() or self.speaking():
            return
        try:
            self.audio.put_nowait((raw, rms))
        except queue.Full:
            pass

    def next_turn(self):
        if self.touch_listen.is_set() or self.followup_after_playback:
            self.touch_listen.clear()
            self.followup_after_playback = False
            self.wake.Reset()
            self.utterance.clear()
            self.capture.clear()
            self.capture_transcript = ""
            self.quiet_bytes = 0
            self.started_while_armed = False
            self.wake_preview = False
            self.wake_matches = 0
            self.wake_gate.arm()
        for _ in range(12):
            try:
                raw, rms = self.audio.get_nowait()
            except queue.Empty:
                return None
            voice_present = rms > max(65, self.noise_floor * 2.2)
            if not voice_present:
                self.noise_floor += .04 * (rms - self.noise_floor)
            elif not (self.capture or self.wake_preview or self.wake_gate.armed()):
                self.noise_floor += .005 * (min(rms, 400) - self.noise_floor)
            # Count silence before and after the recognizer finalizes a segment.
            self.quiet_bytes = 0 if voice_present else min(PAUSE_BYTES, self.quiet_bytes + len(raw))
            if self.capture:
                self.capture.extend(raw)
                if voice_present:
                    self.capture_transcript = ""
                if clip := self.finish_turn_if_ready():
                    return clip
                continue

            self.utterance.extend(raw)
            # Each 50 ms mic block has 1200 samples at 24 kHz. Interpolate
            # the two 16 kHz sample positions within each group of three.
            samples = np.frombuffer(raw, dtype="<i2")
            blocks = samples[:len(samples) // 3 * 3].astype(np.int32).reshape(-1, 3)
            local = np.empty((len(blocks), 2), dtype="<i2")
            local[:, 0] = blocks[:, 0]
            local[:, 1] = (blocks[:, 1] + blocks[:, 2]) // 2
            if self.wake.AcceptWaveform(local.tobytes()):
                result = self.wake.Result()
            elif len(self.utterance) >= RATE * 2 * 25:
                result = self.wake.FinalResult()
                self.wake.Reset()
            else:
                now = time.monotonic()
                if now >= self.preview_after:
                    self.preview_after = now + .15
                    partial = json.loads(self.wake.PartialResult()).get("partial", "")
                    self.wake_preview = bool(WAKE_WORD.match(partial))
                    if self.wake_preview:
                        self.wake_matches += 1
                    elif self.wake_matches < 2:
                        self.wake_matches = 0
                    if partial and self.wake_gate.armed():
                        self.started_while_armed = True
                continue

            clip = bytes(self.utterance)
            self.utterance.clear()
            self.wake_preview = False
            recognized = json.loads(result)
            alternatives = recognized.get("alternatives", [])
            primary = alternatives[0]["text"] if alternatives else recognized.get("text", "")
            arms = self.wake_gate.armed() or self.started_while_armed
            if arms:
                heard = primary
            else:
                heard = wake_transcript(recognized)
                if heard and self.wake_matches >= 2 and not WAKE_WORD.match(heard):
                    heard = "jarvis " + heard
            self.wake_matches = 0
            command = self.wake_gate.command(heard, self.started_while_armed)
            self.started_while_armed = False
            if command and len(clip) >= RATE * 2 // 5:
                self.wake.Reset()
                self.capture.extend(clip)
                self.capture_transcript = command if heard == primary else ""
                if complete := self.finish_turn_if_ready():
                    return complete
        return None

    def finish_turn_if_ready(self):
        if self.quiet_bytes < PAUSE_BYTES and len(self.capture) < TURN_LIMIT_BYTES:
            return None
        turn = bytes(self.capture), self.capture_transcript
        self.capture.clear()
        self.capture_transcript = ""
        self.quiet_bytes = 0
        self.busy.set()
        while True:
            try:
                self.audio.get_nowait()
            except queue.Empty:
                return turn

    def speaker(self, outdata, frames, timing, status):
        size = frames * 2
        with self.playback_lock:
            chunk = self.playback[:size]
            del self.playback[:size]
            if chunk:
                self.output_tail = time.monotonic() + .15
                pcm = np.frombuffer(chunk, dtype="<i2").astype(np.float32)
                amplitude = min(255, round(float(np.sqrt(np.mean(pcm * pcm))) / 30))
                self.output_level = max(amplitude, self.output_level * 2 // 3)
            else:
                self.output_level = 0
        outdata[:] = chunk + bytes(size - len(chunk))

    def run(self):
        retry_delay = 2
        while not self.stop.is_set():
            try:
                self.session()
            except Exception as exc:
                # Keep credential-bearing exception details out of terminal logs.
                code = getattr(exc, "status_code", None)
                print(f"Realtime disconnected: {type(exc).__name__} (HTTP {code or '-'}).", flush=True)
                if code in (401, 403):
                    return
            finally:
                self.ready.clear()
                self.busy.clear()
            if self.stop.wait(retry_delay):
                break
            retry_delay = min(15, retry_delay * 2)
            self.wake.Reset()
            self.wake_gate = WakeGate()
            self.wake_preview = False
            self.wake_matches = 0
            self.started_while_armed = self.followup_after_playback = False
            self.capture.clear()
            self.capture_transcript = ""
            self.utterance.clear()
            self.quiet_bytes = 0
            self.pending_audio.clear()
            with self.playback_lock:
                self.playback.clear()
                self.output_tail = 0.0
            while True:
                try:
                    self.audio.get_nowait()
                except queue.Empty:
                    break

    def session(self):
        configured_model = os.getenv("JARVIS_REALTIME_MODEL")
        model = configured_model or "gpt-realtime-2.1"
        headers = ["Authorization: Bearer " + os.environ["OPENAI_API_KEY"]]

        def connect(model_name):
            url = "wss://api.openai.com/v1/realtime?" + urlencode({"model": model_name})
            return websocket.create_connection(url, timeout=10, header=headers)

        try:
            ws = connect(model)
        except websocket.WebSocketBadStatusException as exc:
            if configured_model or exc.status_code not in (403, 404):
                raise
            model = "gpt-realtime-mini"
            print(f"Realtime 2.1 is unavailable to this API project. Trying {model}.", flush=True)
            ws = connect(model)

        def send(kind, **data):
            ws.send(json.dumps({"type": kind, **data}))

        def request_speech(instruction):
            if not self.introduced:
                instruction = (f'Start by saying exactly: "{INTRODUCTION}". '
                               "Then give this turn's reply without repeating the introduction. "
                               + instruction)
            send("response.create", response={"output_modalities": ["audio"],
                                              "tool_choice": "none",
                                              "instructions": ADDRESS_STYLE + instruction})

        pcm = {"type": "audio/pcm", "rate": RATE}
        try:
            send("session.update", session={
                "type": "realtime", "output_modalities": ["audio"],
                "instructions": (
                    "You are JARVIS, the operator's workshop sidekick and controller for Arduino Studio. "
                    "Speak with calm confidence, precise engineering language, and occasional dry British "
                    "wit. Stay composed under pressure. Use original phrasing. "
                    + ADDRESS_STYLE +
                    "For commands to draw, play music, or control Studio hardware, call the corresponding "
                    "tool. Never claim a command was performed in a text-only reply. "
                    "The local wake detector gates each submitted turn. The wake phrase may be pronounced "
                    "differently or separated from the request by a pause. Use only the current audio "
                    "to decide whether a new request is present. Answer clear questions and requests "
                    "directed at you, including short phrases like 'twenty-five times twenty-five', "
                    "unit conversions, definitions, coding questions and workshop troubleshooting. "
                    "Use calculate for straightforward arithmetic. Give the result first, and keep "
                    "answers to one or two sentences unless details are requested. "
                    "If a clear request is missing a detail, ask one brief clarification question. "
                    "The operator can answer your clarification in a short follow-up without a wake word. "
                    f"For background chatter, fragments, or the wake phrase alone, return only {SILENT_REPLY}. "
                    "Never infer a command from an overheard mention of a song or color. "
                    "If the request is ambiguous or unsupported, make no tool call. "
                    "For a strip color, call set_strip_color. The strip always reacts to mic volume; "
                    "color commands change its tint, and brightness commands adjust its peak. "
                    "Use optimize_canvas for quick local cleanup. Use refine_canvas for requests to optimize or "
                    "refine the drawing and specific visual revisions to the existing artwork. "
                    "Use draw to add artwork without erasing the canvas. Use draw_new only when the operator "
                    "explicitly asks for a fresh canvas or a full replacement. Use control_studio for a song or mode, "
                    "and compose for original tunes or approximate excerpts of other songs. "
                    "A request may begin from the touchscreen Listen button. "
                    "Do not claim to have verified a physical result."
                ),
                "audio": {"input": {"format": pcm, "turn_detection": None},
                          "output": {"format": pcm, "voice": "ballad"}},
                "tools": TOOLS, "tool_choice": "auto",
            })
            ws.settimeout(.04)
            deadline = time.monotonic() + 10
            confirming = False
            accepted_turn = None
            with sd.RawOutputStream(samplerate=RATE, channels=1, dtype="int16",
                                    blocksize=RATE // 50, latency="high", callback=self.speaker):
                while not self.stop.is_set():
                    if deadline and time.monotonic() > deadline:
                        raise TimeoutError("Realtime response deadline reached")
                    if accepted_turn and not self.speaking():
                        clip, transcript = accepted_turn
                        accepted_turn = None
                        fast = quick_request(transcript) if transcript else None
                        canvas_action = canvas_request(transcript)
                        if canvas_action:
                            try:
                                if canvas_action == "refine":
                                    self.canvas.refine(self.client, "Smooth uneven lines and improve clarity while preserving the original design.", self.stop)
                                    answer = ACTION_REPLIES["refine_canvas"]
                                else:
                                    answer = self.canvas.optimize()
                            except ValueError as exc:
                                answer = str(exc)
                            confirming = True
                            request_speech(read_reply(answer))
                        elif fast:
                            packets, answer = fast
                            if packets:
                                try:
                                    self.canvas.apply(packets)
                                    answer = ACTION_REPLIES["control_studio"]
                                except ValueError as exc:
                                    answer = str(exc)
                            confirming = True
                            request_speech(read_reply(answer))
                        else:
                            block_bytes = RATE * 2 // 5
                            for offset in range(0, len(clip), block_bytes):
                                audio = base64.b64encode(clip[offset:offset + block_bytes]).decode("ascii")
                                send("input_audio_buffer.append", audio=audio)
                            send("input_audio_buffer.commit")
                            confirming = False
                            send("response.create", response={"output_modalities": ["text"]})
                        deadline = time.monotonic() + 45
                    elif self.ready.is_set() and not self.busy.is_set() and not self.speaking():
                        accepted_turn = self.next_turn()
                        if accepted_turn:
                            # Play the receipt cue before routing the request or calling the API.
                            with self.playback_lock:
                                self.playback.extend(ACK_CHIME)
                    try:
                        raw_event = ws.recv()
                    except websocket.WebSocketTimeoutException:
                        continue
                    if not raw_event:
                        break
                    event = json.loads(raw_event)
                    kind = event["type"]
                    if kind == "session.updated":
                        self.ready.set()
                        deadline = 0
                        print(f"JARVIS connected ({model}). AI-generated voice. Start each request with Jarvis.", flush=True)
                    elif kind == "response.output_audio.delta" and confirming:
                        self.pending_audio.extend(base64.b64decode(event["delta"]))
                    elif kind == "response.output_audio.done" and confirming:
                        # Queue the complete short reply so network jitter cannot break up playback.
                        raw = bytes(self.pending_audio)
                        self.pending_audio.clear()
                        samples = np.frombuffer(raw[:len(raw) // 2 * 2], dtype="<i2")
                        audio = (samples.astype(np.float32) * 0.75).astype("<i2").tobytes()
                        with self.playback_lock:
                            self.playback.extend(audio)
                        if audio:
                            self.introduced = True
                    elif kind == "response.output_audio_transcript.done" and confirming:
                        transcript = event.get("transcript", "")
                        self.followup_after_playback = transcript.rstrip().endswith("?")
                        print("JARVIS:", transcript, flush=True)
                    elif kind == "response.done":
                        self.pending_audio.clear()
                        response = event["response"]
                        calls = [item for item in response.get("output", [])
                                 if item["type"] == "function_call"]
                        if not confirming and response["status"] == "completed":
                            answer = direct_answer(response) if not calls else ""
                            results = []
                            for call in calls[:4]:
                                result = self.execute(call)
                                results.append({"tool": call["name"], **result})
                                send("conversation.item.create", item={
                                    "type": "function_call_output", "call_id": call["call_id"],
                                    "output": json.dumps(result),
                                })
                            for call in calls[4:]:
                                send("conversation.item.create", item={
                                    "type": "function_call_output", "call_id": call["call_id"],
                                    "output": '{"error":"Too many actions in one turn"}',
                                })
                            if results or answer:
                                confirming = True
                                instruction = (
                                    tool_reply_instruction(results)
                                    if results else read_reply(answer)
                                )
                                request_speech(instruction)
                                deadline = time.monotonic() + 45
                            else:
                                deadline = 0
                                self.busy.clear()
                        else:
                            confirming = False
                            deadline = 0
                            self.busy.clear()
                            if response["status"] != "completed":
                                print("JARVIS response:", response["status"], flush=True)
                    elif kind == "error":
                        self.pending_audio.clear()
                        self.followup_after_playback = False
                        confirming = False
                        error = event.get("error", {})
                        print(f"Realtime API error: {error.get('code') or error.get('type', 'unknown')}", flush=True)
                        if not self.ready.is_set():
                            return
                        self.busy.clear()
                        deadline = 0
        finally:
            ws.close()

    def execute(self, call):
        try:
            arguments = json.loads(call["arguments"])
            if call["name"] == "optimize_canvas":
                return {"result": self.canvas.optimize()}
            if call["name"] == "refine_canvas":
                if self.canvas is None:
                    return {"error": "The Air Canvas link is unavailable."}
                self.canvas.refine(self.client, arguments["description"], self.stop)
                return {"status": "canvas_updated"}
            if call["name"] == "calculate":
                try:
                    return {"result": calculate(arguments["expression"])}
                except ZeroDivisionError:
                    return {"error": "Division by zero is undefined."}
                except (KeyError, TypeError, ValueError, SyntaxError):
                    return {"error": "The calculator could not evaluate that expression."}
            if call["name"] in {"draw", "draw_new"}:
                append = call["name"] == "draw"
                revision, image = self.canvas.snapshot(allow_blank=True) if append else (None, None)
                packets = packets_for(self.client, "draw", arguments, image_url=image, append=append)
                if self.stop.is_set():
                    return {"error": "Studio is closing."}
                self.canvas.replace(revision, packets, append=append)
                return {"status": "applied_by_giga"}
            packets = packets_for(self.client, call["name"], arguments)
            if self.stop.is_set():
                return {"error": "Studio is closing"}
            self.canvas.apply(packets)
            return {"status": "applied_by_giga"}
        except ValueError as exc:
            return {"error": str(exc)}
        except Exception as exc:
            print(f"Studio tool failed: {type(exc).__name__} ({getattr(exc, 'status_code', '-')}).", flush=True)
            return {"error": "Studio could not generate a valid command. No command was sent."}
