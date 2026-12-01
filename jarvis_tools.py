"""Generate and validate Studio tool commands before they reach USB."""
import ast
from fractions import Fraction
import json
import operator
import os
import re

SOUND = {
    "mute": "MUTE", "unmute": "UNMUTE", "stop": "STOP",
    "jingle_bells": "JINGLE", "twinkle_twinkle": "TWINKLE", "ode_to_joy": "ODE",
    "happy_birthday": "BIRTHDAY",
    "gesture_music": "LIVE", "home": "HOME",
    "open_jarvis": "PANEL",
    "lights_on": "LIGHT_ON", "lights_off": "LIGHT_OFF",
    "strip_reactive": "STRIP_REACTIVE",
    "open_canvas": "CANVAS", "clear_canvas": "CLEAR",
}
PRESET_COMMANDS = {
    "turn on the lights": "LIGHT_ON", "turn off the lights": "LIGHT_OFF",
    "play jingle bells": "JINGLE", "play twinkle twinkle": "TWINKLE",
    "play ode to joy": "ODE", "play happy birthday": "BIRTHDAY",
    "stop music": "STOP", "open drawing mode": "CANVAS", "open air canvas": "CANVAS",
    "open the canvas": "CANVAS", "open canvas": "CANVAS", "clear canvas": "CLEAR",
    "clear the canvas": "CLEAR", "open music mode": "LIVE", "make the strip reactive": "STRIP_REACTIVE",
    "go to sleep": "SLEEP", "go home": "HOME",
}
NUMBER_WORDS = (
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
    "fifteen sixteen seventeen eighteen nineteen"
).split()
SPOKEN_OPERATORS = {"plus": "+", "minus": "-", "times": "*", "multiplied by": "*", "divided by": "/"}


def canvas_request(transcript):
    heard = " ".join(re.sub(r"[,.?!]", " ", transcript.lower()).split())
    heard = heard.removeprefix("please ").removesuffix(" please")
    match = re.fullmatch(r"(optimi[sz]e|refine|clean up|tidy up|smooth out) "
                         r"(?:(?:the|this|my) )?(?:air canvas|canvas|drawing|sketch)", heard)
    if not match:
        return None
    return "refine" if match[1].startswith(("optimi", "refine")) else "cleanup"


def spoken_integer(phrase):
    if re.fullmatch(r"[0-9]{1,6}", phrase):
        return int(phrase)
    if phrase in NUMBER_WORDS:
        return NUMBER_WORDS.index(phrase)
    tens = "twenty thirty forty fifty sixty seventy eighty ninety".split()
    first, _, last = phrase.partition(" ")
    if first in tens and (not last or last in NUMBER_WORDS[1:10]):
        return (tens.index(first) + 2) * 10 + (NUMBER_WORDS.index(last) if last else 0)
    return None


def quick_request(transcript):
    """Handle exact Studio commands and unambiguous two-number arithmetic locally."""
    heard = re.sub(r"[?!.,]+$", "", transcript.lower().strip())
    heard = heard.removeprefix("please ").removesuffix(" please")
    if heard in PRESET_COMMANDS:
        return ["V," + PRESET_COMMANDS[heard]], "Studio command sent."
    expression = heard.removeprefix("what is ").removeprefix("what's ").removeprefix("calculate ")
    match = re.fullmatch(r"(.+?) (plus|minus|times|multiplied by|divided by) (.+)", expression)
    if match:
        lhs, symbol, rhs = match.groups()
        left, right = spoken_integer(lhs), spoken_integer(rhs)
        if left is not None and right is not None:
            try:
                return [], calculate(f"{left}{SPOKEN_OPERATORS[symbol]}{right}")
            except ZeroDivisionError:
                return [], "Division by zero is undefined."
    return None
SHAPES = {
    "line": "L", "rectangle": "R", "filled_rectangle": "F",
    "circle": "C", "filled_circle": "O", "triangle": "T", "filled_triangle": "P",
    "ellipse": "E", "filled_ellipse": "Q", "rounded_rectangle": "U",
    "filled_rounded_rectangle": "S", "thick_line": "W",
}
HEX_COLOR = re.compile(r"#[0-9A-Fa-f]{6}")
ARITHMETIC = {ast.Add: operator.add, ast.Sub: operator.sub,
              ast.Mult: operator.mul, ast.Div: operator.truediv, ast.Pow: operator.pow}


def calculate(expression):
    expression = expression.strip()
    if len(expression) > 120 or not re.fullmatch(r"[0-9.()+*/\- ]+", expression):
        raise ValueError("Use numbers, parentheses, and arithmetic operators")

    def number(node):
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            value = Fraction(ast.get_source_segment(expression, node))
        elif isinstance(node, ast.UnaryOp) and type(node.op) in (ast.UAdd, ast.USub):
            value = number(node.operand)
            value = -value if isinstance(node.op, ast.USub) else value
        elif isinstance(node, ast.BinOp) and type(node.op) in ARITHMETIC:
            left, right = number(node.left), number(node.right)
            if isinstance(node.op, ast.Pow) and (right.denominator != 1 or abs(right) > 12):
                raise ValueError("Exponent must be a small integer")
            value = ARITHMETIC[type(node.op)](left, right)
        else:
            raise ValueError("Unsupported arithmetic")
        if max(value.numerator.bit_length(), value.denominator.bit_length()) > 256:
            raise ValueError("Result outside calculator range")
        return value

    return str(number(ast.parse(expression, mode="eval").body))


def display_color(value):
    if not isinstance(value, str) or not HEX_COLOR.fullmatch(value):
        raise ValueError("Expected a #RRGGBB color")
    rgb = int(value[1:], 16)
    return ((rgb >> 8) & 0xF800) | ((rgb >> 5) & 0x07E0) | ((rgb >> 3) & 0x001F)


def obj(fields):
    return {"type": "object", "properties": fields, "required": list(fields),
            "additionalProperties": False}


def choice(options):
    return {"type": "string", "enum": list(options)}


def integers(*names):
    return {name: {"type": "integer"} for name in names}


def tool(name, description, parameters):
    return {"type": "function", "name": name, "description": description,
            "parameters": obj(parameters)}


TOOLS = [
    tool("calculate", "Evaluate arithmetic exactly. Use +, -, *, /, ** and parentheses.",
         {"expression": {"type": "string"}}),
    tool("control_studio", "Run a Studio control or play a built-in song by its exact title.",
         {"action": choice(SOUND)}),
    tool("set_strip_color", "Set the tint on the always-reactive D6 LED strip. "
         "Convert color names or hex colors into standard RGB integers (0–255). "
         "Brightness is 0–100 percent of the strip's configured limit. Use 100 when unspecified. "
         "The strip keeps reacting to sound on every screen.",
         integers("red", "green", "blue", "brightness")),
    tool("draw", "Add to Air Canvas without clearing it. Use for new objects and requests to add details. "
         "Include the desired position or relationship to the existing art when specified.",
         {"description": {"type": "string"}}),
    tool("draw_new", "Clear and then draw on Air Canvas. Use only when the user explicitly asks "
         "to start over, replace everything, or draw on a blank canvas.",
         {"description": {"type": "string"}}),
    tool("optimize_canvas", "Clean small gaps and stray dots locally. Use for quick cleanup or explicitly offline cleanup.", {}),
    tool("refine_canvas", "Look at the current Air Canvas and make a specific visual revision requested by the user. "
         "Use for AI optimization and changes like making the roof red or simplifying the background.",
         {"description": {"type": "string"}}),
    tool("compose", "Play a short recognizable approximation of a requested song, compose an original piezo melody, or play a requested tone. Include the song title and artist when given.",
         {"description": {"type": "string"}}),
]


def checked(value, minimum, maximum):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError("Number outside the supported range")
    return value


def generate(client, name, prompt, instructions, field, fields, image_url=None, *, vision_refine=False):
    schema = obj({field: {"type": "array", "items": obj(fields)}})
    user_input = prompt[:1200]
    if image_url:
        user_input = [{"role": "user", "content": [
            {"type": "input_text", "text": user_input},
            {"type": "input_image", "image_url": image_url, "detail": "auto"},
        ]}]
    options = ({"model": "gpt-4.1-mini", "timeout": 32} if vision_refine else
               {"model": os.getenv("JARVIS_CREATIVE_MODEL", "gpt-6.2-astra"), "reasoning": {"effort": "medium"}})
    result = client.responses.create(
        **options, store=False, max_output_tokens=10000,
        instructions=instructions, input=user_input,
        text={"format": {"type": "json_schema", "name": name, "strict": True, "schema": schema}},
    )
    return json.loads(result.output_text)[field]


def packets_for(client, name, args, image_url=None, *, append=False):
    if name == "control_studio":
        return ["V," + SOUND[args["action"]]]
    if name == "set_strip_color":
        red, green, blue = (checked(args[channel], 0, 255)
                            for channel in ("red", "green", "blue"))
        brightness = checked(args.get("brightness", 100), 0, 100)
        return [f"L,{red},{green},{blue},{brightness}"]
    prompt = args["description"].strip()
    if not prompt:
        raise ValueError("Missing description")
    if name == "draw":
        refinement = ""
        vision_refine = bool(image_url and not append)
        if append and image_url:
            refinement = (
                "The input image is the existing artwork. Output only the marks for the requested addition. "
                "Use the existing art to judge placement, perspective, scale and palette. Default to open space "
                "beside the existing subjects so they remain visible. Do not output a full background, redraw "
                "the existing art, or cover it unless the requested addition explicitly overlaps it. "
            )
        elif image_url:
            refinement = (
                "The image is the current canvas. Preserve its main subject, layout, and colors by default. "
                "Use the request to guide intentional changes. Improve line consistency and clarity, "
                "preserve meaningful details, and recreate the complete refined image. "
            )
        shapes = generate(client, "canvas", prompt,
            "Create a polished vector illustration for a wide 760x315 screen using 1–96 ordered primitives. "
            "Plan the composition and key landmarks before placing coordinates. Make the subject recognizable "
            "at a glance, with a clear silhouette, readable proportions, and useful negative space. "
            "Use a deliberate palette, layered foreground and background where appropriate, and a consistent "
            "light direction with secondary shadows or small highlights. Use generous framing and avoid clipping. "
            "For simple icons, handwriting, or a requested plain background, keep that simplicity. "
            "Use ellipses for curved silhouettes, rounded rectangles for softer corners, and thick lines "
            "for legible contours and details. Build complex curves from layered curved shapes or joined segments. "
            "Canvas bounds: x=0..759 and y=0..314. Rectangles use opposite corners. "
            "For triangles, x1/y1, x2/y2, x3/y3 are vertices. For circles x1/y1 is the center; "
            "x2 is the radius. For ellipses x1/y1 is the center and x2/y2 are horizontal and vertical radii. "
            "For rounded rectangles x1/y1 and x2/y2 are opposite corners with x3 as the corner radius. "
            "For thick lines x1/y1 and x2/y2 are endpoints, and x3 is the brush radius (1–16 px). "
            "Keep every shape inside the canvas and set unused coordinates to zero. "
            "Colors must be six-digit #RRGGBB hex strings. " + refinement,
            "shapes", {"kind": choice(SHAPES), "color": {"type": "string"},
                       **integers("x1", "y1", "x2", "y2", "x3", "y3")}, image_url=image_url,
            vision_refine=vision_refine)
        checked(len(shapes), 1, 96)
        packets = ["D,B"]
        def coordinate(value, maximum):
            if vision_refine:
                value = checked(value, -32, maximum+32)
                return min(maximum,max(0,value))
            return checked(value,0,maximum)

        for shape in shapes:
            kind = SHAPES[shape["kind"]]
            x1, x2 = (coordinate(shape[key], 759) for key in ("x1", "x2"))
            y1, y2 = (coordinate(shape[key], 314) for key in ("y1", "y2"))
            color = display_color(shape["color"])
            if kind in {"C", "O"}:
                if vision_refine and x2:
                    x1 = min(759-x2,max(x2,x1)) if x2<=379 else x1
                    y1 = min(314-x2,max(x2,y1)) if x2<=157 else y1
                checked(x2, 1, min(x1, 759-x1, y1, 314-y1))
            elif kind in {"E", "Q"}:
                if vision_refine and x2<=379 and y2<=157:
                    x1=min(759-x2,max(x2,x1)); y1=min(314-y2,max(y2,y1))
                checked(x2, 1, min(x1, 759-x1))
                checked(y2, 1, min(y1, 314-y1))
            if kind in {"T", "P", "U", "S", "W"}:
                x3, y3 = coordinate(shape["x3"], 759), coordinate(shape["y3"], 314)
                if kind in {"U", "S"}:
                    checked(x3, 1, min(abs(x1-x2)+1, abs(y1-y2)+1)//2)
                elif kind == "W":
                    checked(x3, 1, min(16, x1, x2, 759-x1, 759-x2, y1, y2, 314-y1, 314-y2))
                packets.append(f"D,{kind},{x1},{y1},{x2},{y2},{x3},{y3},{color}")
            else:
                packets.append(f"D,{kind},{x1},{y1},{x2},{y2},{color}")
        return packets
    if name == "compose":
        notes = generate(client, "piezo_score", prompt,
            "Create a melody for a single passive piezo. For a named song, reproduce a short "
            "recognizable main melody or hook, preserving its relative pitch and rhythm. "
            "Use an original tune when requested: give it a clear motif, steady meter and "
            "a resolved ending. Use 1 to 32 notes. For musical notes use MIDI 48..104 with "
            "hz=0. For a requested exact tone use midi=0 and hz=130..3500. "
            "For a rest set both to 0. Duration is 40..1200 ms per note and at most 15000 ms total.",
            "notes", integers("midi", "hz", "ms"))
        checked(len(notes), 1, 32)
        packets = [f"M,B,{len(notes)}"]
        total = 0
        for note in notes:
            hz = checked(note["hz"], 0, 3500)
            midi = checked(note["midi"], 0, 104)
            if midi:
                checked(midi, 48, 104)
                if hz:
                    raise ValueError("Choose a note or an exact frequency")
                hz = round(440 * 2 ** ((midi - 69) / 12))
            if hz:
                checked(hz, 130, 3500)
            ms = checked(note["ms"], 40, 1200)
            total += ms
            packets.append(f"M,N,{hz},{ms}")
        checked(total, 40, 15000)
        return [*packets, "M,P"]
    raise ValueError("Unknown tool")
