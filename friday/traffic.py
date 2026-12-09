"""Synthetic traffic for the practice incident: made-up questions sent to a running FRIDAY server.

    python -m friday.traffic --url http://127.0.0.1:8000 --n 100 --rate 20 --seed 1

Everything here is invented: the people have example.com emails and drama-range phone numbers, so the traffic
also proves that personal data in a question never reaches the stored rows. Returns how many answers worked.
"""
import argparse
import json
import random
import time
import urllib.error
import urllib.request

QUESTIONS = [
    "What is on my calendar tomorrow?", "Summarise this week's shopping list", "How long to boil an egg?",
    "Remind me to call 07700 900123 about the lift", "My name is Sara and my email is sara@example.com, can you draft a thank-you?",
    "Is it going to rain in Leeds on Saturday?", "Translate 'good morning' into Urdu", "What is 17 times 23?",
    "Noor asked if Leo needs a lift", "Pay with card 4242 4242 4242 4242 for ticket T-1234", "Explain what a p95 is in one line",
    "Give me three dinner ideas with lentils", "What time is it in Karachi when it is 09:00 in London?",
    "Draft a polite note to Ada about the meeting", "How do I reset my router?", "Suggest a name for a hamster",
]


def post_ask(url, question, user, timeout=30):
    body = json.dumps({"question": question, "user": user}).encode()
    req = urllib.request.Request(url.rstrip("/") + "/ask", data=body, headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read() or b"{}")
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return 0, {"error": str(exc)}


def run(url, n, rate, seed, retry_share=0.03, log=None):
    """Send n questions at about `rate` per second. Returns {"sent", "ok", "failed"}.
    Every question is unique (a random number on the end) except the deliberate retries: the same user asking the
    same question again straight away, which FRIDAY should count as a retry."""
    rng = random.Random(seed)
    sent = ok = 0
    last = None
    for i in range(n):
        if last and rng.random() < retry_share:
            question, user = last                  # the same user, the same question, moments later
        else:
            question = f"{rng.choice(QUESTIONS)} (ref {rng.randint(1, 10**9)})"
            user = f"user{rng.randint(1, 30)}"
        last = (question, user)
        code, body = post_ask(url, question, user)
        sent += 1
        ok += code == 200
        if log:
            log(i, code, body)
        time.sleep(max(0.0, rng.expovariate(rate)) if rate > 0 else 0)
    return {"sent": sent, "ok": ok, "failed": sent - ok}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8000")
    ap.add_argument("--n", type=int, default=100)
    ap.add_argument("--rate", type=float, default=20)
    ap.add_argument("--seed", type=int, default=1)
    args = ap.parse_args(argv)
    print(json.dumps(run(args.url, args.n, args.rate, args.seed)))


if __name__ == "__main__":
    main()
