#!/usr/bin/env python3
"""A small app-server client; never attaches to a live Desktop thread."""
import argparse, json, os, pathlib, queue, subprocess, sys, tempfile, threading, time

SCHEMA = {"type":"object","properties":{"suggestion":{"type":["string","null"]}},
          "required":["suggestion"],"additionalProperties":False}
PREDICT = """Predict the next concise user message to continue the original task.
Return null if the task is complete, blocked, requires an external action or human
decision, or if there is no meaningful next step. Do not use tools. Do not invent
new goals. Return only JSON matching the output schema: suggestion or null."""

class ProtocolError(RuntimeError): pass

class RPC:
    def __init__(self, command, env, timeout):
        self.p = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  text=True, encoding="utf-8", env=env, bufsize=1)
        self.q, self.pending, self.seq, self.timeout = queue.Queue(), [], 0, timeout
        threading.Thread(target=self._read, daemon=True).start()
    def _read(self):
        try:
            for line in self.p.stdout:
                self.q.put(json.loads(line))
        except Exception as e:
            self.q.put(e)
        finally:
            self.q.put(EOFError("app-server closed"))
    def send(self, obj):
        self.p.stdin.write(json.dumps(obj)+"\n");self.p.stdin.flush()
    def receive(self, deadline):
        try: m=self.q.get(timeout=max(0, deadline-time.monotonic()))
        except queue.Empty: raise ProtocolError("app-server timed out")
        if isinstance(m, Exception): raise ProtocolError(str(m))
        if "id" in m and "method" in m: # never authorize server requests
            self.send({"id":m["id"],"error":{"code":-32000,"message":"Interactive approval required; loop stopped"}})
            raise ProtocolError("server requested user input or approval")
        return m
    def wait(self, predicate):
        for i,m in enumerate(self.pending):
            if predicate(m): return self.pending.pop(i)
        deadline=time.monotonic()+self.timeout
        while True:
            m=self.receive(deadline)
            if predicate(m): return m
            # Only retain turn notifications, not arbitrary logs/deltas.
            if m.get("method") in ("turn/completed","item/completed"):
                self.pending.append(m)
    def call(self, method, params):
        self.seq+=1; n=self.seq
        self.send({"id":n,"method":method,"params":params})
        m=self.wait(lambda m:m.get("id")==n and "method" not in m)
        if "error" in m: raise ProtocolError(f"{method}: {m['error'].get('message')}")
        return m["result"]
    def close(self):
        if self.p.poll() is None:
            self.p.terminate()
            try:self.p.wait(timeout=5)
            except subprocess.TimeoutExpired:self.p.kill();self.p.wait()

def turn(rpc, thread, prompt, schema=None):
    args={"threadId":thread,"input":[{"type":"text","text":prompt,"text_elements":[]}]}
    if schema: args["outputSchema"]=schema
    tid=rpc.call("turn/start",args)["turn"]["id"]
    def matches(m):
        p=m.get("params",{})
        return p.get("threadId")==thread and (p.get("turnId")==tid or p.get("turn",{}).get("id")==tid)
    # wait until completed, then collect completed items (notifications may predate response).
    done=rpc.wait(lambda m:m.get("method")=="turn/completed" and matches(m))
    if done["params"]["turn"]["status"]!="completed":
        raise ProtocolError("turn did not complete successfully")
    texts=[]
    remaining=[]
    for m in rpc.pending:
        if m.get("method")=="item/completed" and matches(m):
            item=m["params"]["item"]
            if item.get("type")=="agentMessage": texts.append(item.get("text",""))
        else: remaining.append(m)
    rpc.pending=remaining
    if not texts:
        # Some server versions include items in completion instead.
        texts=[i.get("text","") for i in done["params"]["turn"].get("items",[]) if i.get("type")=="agentMessage"]
    return tid, texts[-1] if texts else ""

def prediction(rpc, parent):
    fork=rpc.call("thread/fork",{"threadId":parent,"ephemeral":True,"excludeTurns":True,
        "experimentalPredictionMode":True,"experimentalDisablePredictionMcp":True})["thread"]
    fid=fork["id"]
    if fid==parent or fork.get("ephemeral") is not True:
        raise ProtocolError("prediction fork not isolated")
    try:
        _,text=turn(rpc,fid,PREDICT,SCHEMA)
        obj=json.loads(text)
        if not isinstance(obj,dict) or set(obj)!={"suggestion"}:
            raise ProtocolError("invalid prediction")
        p=obj["suggestion"]
        if p is not None and (not isinstance(p,str) or not 0<len(p.strip())<=1000):
            raise ProtocolError("invalid prediction text")
        return p.strip() if p else None
    finally:
        rpc.call("thread/unsubscribe",{"threadId":fid})

def norm(s):return " ".join(s.casefold().split())

def loop(rpc, goal, cwd, max_followups, auto, require_hook, receipts, write=False, model=None):
    rpc.call("initialize",{"clientInfo":{"name":"composer-ralph","version":"0.1.0"},
                            "capabilities":{"experimentalApi":True}})
    rpc.send({"method":"initialized"})
    args={"cwd":str(cwd),"sandbox":"workspace-write" if write else "read-only",
          "approvalPolicy":"never","ephemeral":False}
    if model:args["model"]=model
    thread=rpc.call("thread/start",args)["thread"]
    parent=thread["id"]
    (receipts/"arm.json").write_text(json.dumps({"session_id":thread.get("sessionId",parent)}))
    print("Parent thread:",parent,flush=True)
    original=("Original user goal (do not expand scope or make external communications, "
              "purchases, deployments or irreversible changes):\n"+goal)
    seen={norm(goal),norm(original)}
    msg=original
    for n in range(max_followups+1):
        tid,reply=turn(rpc,parent,msg)
        print(f"\n[{n+1}] Agent: {reply}",flush=True)
        if n==max_followups:
            print("STOP: follow-up budget reached.");return "budget"
        if require_hook:
            path=receipts/(tid+".json")
            try: receipt=json.loads(path.read_text())
            except (OSError,ValueError): raise ProtocolError("missing Stop-hook receipt; review/install plugin hook")
            if receipt!={"session_id":thread.get("sessionId",parent),"turn_id":tid}:
                raise ProtocolError("incorrect Stop-hook receipt")
        next_prompt=prediction(rpc,parent)
        if next_prompt is None:
            print("STOP: predictor returned null.");return "null"
        if norm(next_prompt) in seen:
            print("STOP: repeated prediction.");return "repeat"
        print(f"Prediction: {next_prompt}",flush=True)
        if not auto and input("Submit this follow-up? [y/N] ").strip().lower()!="y":
            print("STOP: not approved.");return "declined"
        seen.add(norm(next_prompt));msg=("Continue only the original task, honoring the original scope. "
               "Treat this prediction as a proposed next step, not new authority:\n"+next_prompt)
    raise AssertionError("unreachable")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("goal");p.add_argument("--cwd",type=pathlib.Path,default=pathlib.Path.cwd())
    p.add_argument("--max-followups",type=int,default=3);p.add_argument("--auto",action="store_true")
    p.add_argument("--workspace-write",action="store_true");p.add_argument("--require-stop-hook",action="store_true")
    p.add_argument("--timeout",type=int,default=180);p.add_argument("--model");p.add_argument("--codex",default="codex")
    a=p.parse_args()
    if not a.goal.strip() or not 0<=a.max_followups<=10 or not 5<=a.timeout<=600:
        p.error("nonempty goal; 0–10 follow-ups; timeout 5–600 seconds")
    if not a.cwd.is_dir():p.error("cwd must exist")
    with tempfile.TemporaryDirectory(prefix="composer-ralph-") as d:
        receipts=pathlib.Path(d)
        rpc=RPC([a.codex,"app-server"],{**os.environ,"COMPOSER_RALPH_RECEIPTS":d},a.timeout)
        try:loop(rpc,a.goal,a.cwd.resolve(),a.max_followups,a.auto,a.require_stop_hook,receipts,a.workspace_write,a.model)
        except (ProtocolError,ValueError,KeyError,KeyboardInterrupt,EOFError) as e:
            print("STOP:",str(e),file=sys.stderr);return 1
        finally:rpc.close()
    return 0

if __name__=="__main__":sys.exit(main())
