#!/usr/bin/env python3
"""Run tasks.jsonl against one model, append raw results as JSONL. Resume-safe."""
import argparse, hashlib, json, os, sys, time, urllib.error, urllib.request
from pathlib import Path

HERE = Path(__file__).parent

def post(url, payload, headers=None, timeout=300):
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), method="POST")
    req.add_header("Content-Type", "application/json")
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())

def call_gemini(model, prompt, temp, max_tokens):
    key = os.environ.get("GEMINI_API_KEY")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    payload = {"contents": [{"parts": [{"text": prompt}]}],
               "generationConfig": {"temperature": temp, "maxOutputTokens": max_tokens}}
    if not key:
        raise SystemExit("GEMINI_API_KEY environment variable is not set")
    result = post(url, payload, {"x-goog-api-key": key})
    texts = [p["text"] for c in result.get("candidates", [])
             for p in c.get("content", {}).get("parts", []) if "text" in p]
    return "\n".join(texts), result.get("usageMetadata")

def call_openai(base, model, prompt, temp, max_tokens):
    result = post(f"{base.rstrip('/')}/v1/chat/completions",
                  {"model": model, "messages": [{"role": "user", "content": prompt}],
                   "temperature": temp, "max_tokens": max_tokens})
    return result["choices"][0]["message"]["content"], result.get("usage")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", choices=["gemini", "openai"], required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--base-url", default="http://127.0.0.1:8081")
    ap.add_argument("--tasks", default=str(HERE / "tasks.jsonl"))
    ap.add_argument("--out", required=True)
    ap.add_argument("--temperature", type=float, default=0.3)
    ap.add_argument("--max-tokens", type=int, default=260)
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    tasks_text = Path(args.tasks).read_text(encoding="utf-8")
    tasks_sha256 = hashlib.sha256(tasks_text.encode()).hexdigest()
    tasks = [json.loads(l) for l in tasks_text.splitlines() if l.strip()]
    out = Path(args.out)
    done = set()
    if out.exists():
        done = {json.loads(l)["id"] for l in out.read_text(encoding="utf-8").splitlines() if l.strip()}
    todo = [t for t in tasks if t["id"] not in done]
    if args.limit:
        todo = todo[:args.limit]
    print(f"{args.model}: {len(todo)} to run, {len(done)} already done", flush=True)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("a", encoding="utf-8") as f:
        for t in todo:
            start = time.time()
            rec = {"id": t["id"], "category": t["category"], "model": args.model,
                   "provider": args.provider, "temperature": args.temperature,
                   "max_tokens": args.max_tokens, "tasks_sha256": tasks_sha256}
            try:
                if args.provider == "gemini":
                    text, usage = call_gemini(args.model, t["prompt"], args.temperature, args.max_tokens)
                else:
                    text, usage = call_openai(args.base_url, args.model, t["prompt"],
                                              args.temperature, args.max_tokens)
                rec.update(text=text, usage=usage, error=None)
            except Exception as e:  # keep failures in the record, never drop them
                rec.update(text="", usage=None, error=f"{type(e).__name__}: {e}"[:500])
            rec["latency_s"] = round(time.time() - start, 2)
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            f.flush()
            print(f"  {t['id']}: {rec['latency_s']}s {'ERR ' + rec['error'] if rec['error'] else 'ok'}", flush=True)

if __name__ == "__main__":
    main()
