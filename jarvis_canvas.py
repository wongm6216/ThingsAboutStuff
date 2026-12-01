"""Request a snapshot or a conditional replacement through Studio's serial loop."""

import base64
from itertools import count
import json
import os
import queue
import re
import threading
import time

import cv2
import numpy as np
from jarvis_tools import packets_for


WIDTH, HEIGHT = 380, 158
IMAGE_BYTES = WIDTH * HEIGHT * 2
MIC_BYTES = 512 * 2
HANDWRITTEN_TEXT = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ]{0,27}")


class CanvasLink:
    def __init__(self, commands, on_audio=None):
        self.commands = commands
        self.on_audio = on_audio
        self.mic_ready = threading.Event()
        self.mic_failed = threading.Event()
        self.last_audio = 0.0
        self.replies = queue.Queue()
        self.handwriting = queue.Queue(maxsize=1)
        self.refine_requested = threading.Event()
        self.refine_lock = threading.Lock()
        self.exchange_lock = threading.Lock()
        self.ids = count(1)
        self.buffer = bytearray()
        self.image = None
        self.audio_frame = False
        self.pen_colors = (0x049F, 0xF82C)

    def feed(self, data):
        self.buffer.extend(data)
        listen = False
        while self.buffer:
            if self.audio_frame:
                if len(self.buffer) < MIC_BYTES:
                    break
                raw = bytes(self.buffer[:MIC_BYTES])
                del self.buffer[:MIC_BYTES]
                self.audio_frame = False
                self.last_audio = time.monotonic()
                if self.on_audio:
                    self.on_audio(raw)
                continue
            if self.image:
                request, metadata, size = self.image
                if len(self.buffer) < size:
                    break
                self.replies.put((request, (*metadata, bytes(self.buffer[:size]))))
                del self.buffer[:size]
                self.image = None
                continue
            end = self.buffer.find(b'\n')
            if end < 0:
                if len(self.buffer) > 100:
                    self.buffer.clear()
                break
            fields = bytes(self.buffer[:end]).strip().split(b',')
            del self.buffer[:end+1]
            if fields == [b'J', b'LISTEN']:
                listen = True
            elif fields == [b'P', b'AUDIO']:
                self.audio_frame = True
            elif fields == [b'P', b'READY']:
                self.mic_ready.set()
            elif fields == [b'P', b'ERROR']:
                self.mic_failed.set()
            elif fields == [b'C', b'REFINE']:
                self.refine_requested.set()
            elif len(fields) == 4 and fields[:2] == [b'C', b'PENS']:
                if all(value.isdigit() and len(value) <= 5 and int(value) <= 65535 for value in fields[2:]):
                    self.pen_colors = tuple(map(int, fields[2:]))
            elif len(fields) == 7 and fields[:2] == [b'C', b'WRITE'] and all(x.isdigit() for x in fields[2:]):
                try:
                    self.handwriting.get_nowait()
                except queue.Empty:
                    pass
                self.handwriting.put_nowait(tuple(map(int, fields[2:])))
            elif len(fields) == 4 and fields[0] == b'C' and all(x.isdigit() for x in fields[2:]):
                request, value = map(int, fields[2:])
                if fields[1] == b'IMAGE':
                    self.image = request, (value,), IMAGE_BYTES
                elif fields[1] == b'RESULT':
                    self.replies.put((request, value))
            elif len(fields) == 5 and fields[:2] == [b'C', b'INK'] and all(x.isdigit() for x in fields[2:]):
                request, width, height = map(int, fields[2:])
                if 3 <= width <= 520 and 12 <= height <= 165:
                    self.image = request, (width, height), width * height
        return listen

    def exchange(self, request, packets):
        with self.exchange_lock:
            self.commands.put(packets)
            deadline = time.monotonic() + 6
            while True:
                try:
                    reply_id, reply = self.replies.get(timeout=max(0, deadline - time.monotonic()))
                except queue.Empty:
                    raise ValueError("The GIGA did not confirm the request.") from None
                if reply_id == request:
                    return reply

    def snapshot(self, allow_blank=False):
        request = next(self.ids)
        reply = self.exchange(request, [f"C,S,{request}"])
        if reply == 0:
            raise ValueError("Open Air Canvas before asking me to refine it.")
        revision, image = reply
        pixels = np.frombuffer(image, dtype='<u2').reshape(HEIGHT, WIDTH)
        if np.all(pixels == 65535):
            if allow_blank:
                return revision, None
            raise ValueError("Air Canvas is blank. Draw something first.")
        bgr = cv2.cvtColor(pixels.view(np.uint8).reshape(*pixels.shape, 2), cv2.COLOR_BGR5652BGR)
        ok, png = cv2.imencode('.png', bgr)
        if not ok:
            raise ValueError("I couldn't encode the Air Canvas snapshot.")
        return revision, 'data:image/png;base64,' + base64.b64encode(png).decode('ascii')

    def handwriting_image(self, revision):
        request = next(self.ids)
        reply = self.exchange(request, [f"C,W,{request},{revision}"])
        if reply == 0:
            raise ValueError("The handwriting has changed.")
        width, height, raw = reply
        ink = np.frombuffer(raw, dtype=np.uint8).reshape(height, width)
        if np.all(ink == 255):
            raise ValueError("The handwriting is blank.")
        ink = cv2.resize(ink, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
        ink = cv2.copyMakeBorder(ink, 20, 20, 20, 20, cv2.BORDER_CONSTANT, value=255)
        ok, png = cv2.imencode('.png', ink)
        if not ok:
            raise ValueError("Could not encode the handwriting.")
        return 'data:image/png;base64,' + base64.b64encode(png).decode('ascii')

    def replace(self, revision, packets, *, append=False):
        request = next(self.ids)
        shapes = [f"C,F,{packet[2:]}" for packet in packets[1:]]
        if append:
            begin = f"C,A,{request},{revision},{len(shapes)}"
        elif revision is None:
            begin = f"C,N,{request},{len(shapes)}"
        else:
            begin = f"C,B,{request},{revision},{len(shapes)}"
        result = self.exchange(request, [begin, *shapes, f"C,E,{request}"])
        if result != 1:
            raise ValueError("The canvas changed before I could apply the drawing.")

    def apply(self, packets):
        request = next(self.ids)
        if self.exchange(request, [*packets, f"C,K,{request}"]) != 1:
            raise ValueError("The GIGA did not confirm the command.")

    def optimize(self):
        request = next(self.ids)
        result = self.exchange(request, [f"C,O,{request}"])
        messages = {
            0: "Air Canvas is blank.",
            1: "Done. I cleaned up Air Canvas.",
            2: "I checked the drawing. It didn't need any cleanup.",
            3: "Lift your pen before optimizing Air Canvas.",
            4: "Air Canvas memory is unavailable. Restart the GIGA.",
        }
        return messages.get(result, "The GIGA didn't confirm canvas optimization.")

    def refine(self, client, description, stop):
        if client is None:
            self.commands.put(['C,U,6'])
            raise ValueError("Connect Studio in online mode to use AI refine.")
        if not self.refine_lock.acquire(blocking=False):
            raise ValueError("Air Canvas is already being refined.")
        try:
            self.commands.put(['C,U,1'])
            revision, image = self.snapshot(allow_blank=True)
            if not image:
                self.commands.put(['C,U,3'])
                raise ValueError("Air Canvas is blank. Draw something first.")
            try:
                packets = packets_for(client, "draw", {"description": description}, image_url=image)
            except Exception as exc:
                print(f"Air Canvas AI refine failed: {type(exc).__name__} (HTTP {getattr(exc, 'status_code', '-')}).", flush=True)
                raise ValueError("AI could not refine the drawing. Your original is still on the canvas.") from exc
            if stop.is_set():
                raise ValueError("Studio is closing.")
            self.replace(revision, packets)
            self.commands.put(['C,U,2'])
        except ValueError as exc:
            if 'blank' not in str(exc):
                self.commands.put(['C,U,4' if 'canvas changed' in str(exc) else 'C,U,5'])
            raise
        finally:
            self.refine_lock.release()

    def refine_from_panel(self, client, stop):
        while not stop.is_set():
            if not self.refine_requested.wait(.2):
                continue
            self.refine_requested.clear()
            try:
                self.refine(client, "Refine this existing drawing: smooth uneven lines and improve clarity while preserving the design.", stop)
            except ValueError:
                pass  # The display already shows the outcome.
            self.refine_requested.clear()  # Ignore repeated taps made while the same request was running.

    def recognize_handwriting(self, client, stop):
        while not stop.is_set():
            try:
                revision, *_ = self.handwriting.get(timeout=.25)
            except queue.Empty:
                continue
            text = ""
            try:
                image = self.handwriting_image(revision)
                response = client.responses.create(
                    model=os.getenv("JARVIS_HANDWRITING_MODEL", "gpt-4.1-mini"),
                    store=False, max_output_tokens=200, timeout=12,
                    instructions=("Transcribe the visible handwritten ASCII Latin letters, digits, and spaces exactly. "
                                  "Preserve case and spelling. Never autocorrect words or solve an expression. "
                                  "Use clear=false for a sketch, partial, ambiguous, or illegible text. "
                                  "Single letters and digits are valid. Mark clear=true only when every character is readable."),
                    input=[{"role": "user", "content": [{"type": "input_image", "image_url": image}]}],
                    text={"format": {"type": "json_schema", "name": "handwriting", "strict": True,
                                     "schema": {"type": "object", "required": ["clear", "text"],
                                                "additionalProperties": False, "properties": {
                                                    "clear": {"type": "boolean"}, "text": {"type": "string"}}}}},
                )
                result = json.loads(response.output_text)
                candidate = result["text"].strip()
                if result["clear"] is True and HANDWRITTEN_TEXT.fullmatch(candidate):
                    text = candidate
            except ValueError:
                pass
            except Exception as exc:
                print(f"Handwriting recognition unavailable: {type(exc).__name__}", flush=True)
            if not stop.is_set():
                self.commands.put([f"C,T,{revision},{text}"])
