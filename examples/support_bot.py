"""Scores one configuration of a small support bot running on a local model.

The customer gives an order number in the first message. After some small talk, the bot
must still know it. Set BLAMEMIX_MODEL to use another model.
"""

import json
import os
import random
import sys
import urllib.error
import urllib.request

URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434") + "/api/chat"
MODEL = os.environ.get("BLAMEMIX_MODEL", "qwen2.5:1.5b")
TALK = [
    "The parcel was meant to arrive before the weekend, but I have not seen anybody so far.",
    "I checked with both of my neighbours and with the front desk, and nobody has it either.",
    "The tracking page only says that it is on the way, and it has said so for four days.",
    "Last time you delivered on a Tuesday morning and everything went really smoothly.",
    "I will be at home tomorrow until noon, and after that my sister can open the door.",
    "Could you also check if the blue version is back in stock? A friend would like one.",
]
REPLY = "Thank you for letting me know. I have added this to your case and will look into it."


def ask(settings: dict, example: int) -> float:
    rng = random.Random(example)
    order = str(rng.randint(100_000, 999_999))
    messages = [
        {"role": "system", "content": settings["wording"]},
        {"role": "user", "content": f"Hello, my order number is {order} and it is late."},
        {"role": "assistant", "content": REPLY},
    ]
    for _ in range(settings["history"]):
        messages.append({"role": "user", "content": rng.choice(TALK)})
        messages.append({"role": "assistant", "content": REPLY})
    messages.append({"role": "user", "content": settings["question"]})
    options = {
        "num_ctx": settings["context_window"],
        "temperature": settings["temperature"],
        "num_predict": settings["answer_limit"],
        "seed": example,
    }
    body = {"model": MODEL, "messages": messages, "stream": False, "options": options}
    request = urllib.request.Request(URL, json.dumps(body).encode())
    try:
        with urllib.request.urlopen(request, timeout=300) as reply:
            return float(order in json.load(reply)["message"]["content"])
    except urllib.error.HTTPError as error:
        message = error.read().decode(errors="replace")
        if "context size" in message:
            return 0.0  # the conversation does not fit, so the customer gets no answer
        raise SystemExit(f"Ollama answered with status {error.code}: {message}") from None


request = json.load(sys.stdin)
print(json.dumps([ask(request["settings"], i) for i in request["examples"]]))
