# Studio on a new Mac

1. Unzip Studio and open the outer **Studio** folder. Install [Python 3.12](https://www.python.org/downloads/) if needed. Use a native arm64 Python on Apple Silicon. The release was checked on Apple Silicon; the dependency list also includes Intel wheels, but Intel hardware was not tested.
2. Plug in the Arduino GIGA by USB. If the board already runs this Studio firmware, skip the upload. For a fresh board, install [Arduino IDE](https://www.arduino.cc/en/software), then **Arduino Mbed OS Giga Boards** via Boards Manager. Install **Arduino Giga Display GFX**, **Arduino Giga Display Touch**, and **Adafruit NeoPixel** via Library Manager. Open the inner `Studio/Studio.ino`, select **Arduino Giga R1** and its USB port, then click **Upload**. Close Serial Monitor.
3. In Terminal, run `cd ~/Downloads/Studio` (adjust for where you unzipped it), then run `bash run-mac.sh`. The launcher creates a local environment, installs dependencies over the internet, and finds the GIGA port.
4. Paste your own OpenAI API key at the hidden prompt. The launcher keeps the key for that process. You can also supply `OPENAI_API_KEY` through your shell or a local `.env` beside `studio.py`. The ZIP contains no key.
5. Allow camera access when prompted. Studio uses the Display Shield microphone by default. Add `--mic mac` to use the Mac microphone, `--camera 1` for another camera, or `--offline` to use preset voice commands without OpenAI. Press **Q** in the preview to quit.

With multiple USB modem devices, set `STUDIO_PORT` to the GIGA's path before running the launcher. Use `ls /dev/cu.usbmodem*` to see the available paths.

The archive includes the MediaPipe gesture model and [Vosk small English model](https://alphacephei.com/vosk/models) (Apache 2.0). Say “Jarvis” followed by a question or command to test voice input.

Open **JARVIS** for the voice console. Its central display shows Ready,
Listening, Thinking, or Speaking and reacts to the live signal. The side
meters display the microphone and JARVIS playback separately. Tap **Listen**
for one request without the wake phrase. The right side shows the strip tint
and controls the piezo and D3 LED.

Say “Jarvis, draw a blue house.” On Air Canvas, touch the tips of your
thumb and index finger to draw and separate them to lift the pen. The camera
tracks up to two hands locally. Both hands can pinch and draw at the same time.
Each numbered cursor in the Mac preview shows its pen color and fills in while
drawing. Pen 1 starts blue and Pen 2 starts pink. On the touchscreen, tap the
**Pen 1** / **Pen 2** button to select a pen, then tap a color swatch.

To clear Air Canvas, lift both pens, face either open palm toward the camera and wave briskly
left, right, then left again (or start to the right). The screen confirms
“Canvas cleared by wave.” This works offline. If you're upgrading, upload the
updated `Studio/Studio.ino` to the GIGA and restart Studio on the Mac.

Draw requests add to what's already on Air Canvas. For example, say “Jarvis,
add a tree to the left of the house.” To replace the entire drawing, say
“Jarvis, start over and draw a mountain” or tap **Clear**.

Tap the mode button to cycle **Shape**, **Write**, and **Ink**. Shape mode snaps
lines and closed shapes on release. Write mode converts clearly recognized
letters and numbers after a pause when writing with one pen at a time.
Simultaneous handwriting and intersecting live shapes keep their original ink.
Ink mode keeps all freehand strokes. The toolbar
lets you pick a color or cycle through three brush sizes.

Tap **AI refine** or say “Jarvis, optimize the canvas” to send the current
drawing to OpenAI for refinement. You can also ask for a specific edit such
as “Jarvis, make the roof red.” Studio applies the result only if you haven't
edited the canvas during the request. “Jarvis, clean up the canvas” still
runs the quick on-board cleanup of small gaps and stray dots. Start a new Studio session to hear the
intro again. The voice is Ballad.

Song Library has four built-in songs: Jingle Bells, Twinkle Twinkle, Ode to Joy,
and Happy Birthday. Tap the Play button beside a title. You can also ask JARVIS
to generate a short original or approximate tune for the piezo.

The D6 strip stays active on every screen. It glows dimly at idle and gets
brighter with the selected microphone. Color and brightness requests set its tint
and peak brightness. The brightness limit is unchanged.

If the Vosk model folder is missing, download the small English model from
https://alphacephei.com/vosk/models and place it beside studio.py. The default
folder is vosk-model-small-en-us-0.15.

## Drawing, music and voice quality

JARVIS keeps routine replies short and buffers each spoken reply before playback
to avoid gaps caused by uneven audio delivery. GPT-6.2 Astra handles drawing and
tune generation by default. Air Canvas renders lines, filled or outlined
rectangles, circles and triangles with RGB colors. Generated songs still use
one note at a time on the piezo.

## JARVIS personality

JARVIS speaks like a workshop sidekick: concise, calm, and occasionally dry.
JARVIS addresses you directly without using a name, nickname, or title.
