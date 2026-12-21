#!/usr/bin/env python3
import json,os,sys,subprocess,pathlib
mode=os.environ.get("RALPH_TEST_MODE","null")
count=0
def send(obj):print(json.dumps(obj),flush=True)
def result(i,r):send({"id":i,"result":r})
for line in sys.stdin:
 m=json.loads(line);method=m.get("method");i=m.get("id");p=m.get("params",{})
 if method=="initialize":result(i,{})
 elif method=="initialized":pass
 elif method=="thread/start":
  assert p["sandbox"] in ("read-only","workspace-write") and p["approvalPolicy"]=="never"
  result(i,{"thread":{"id":"parent","sessionId":"root"}})
 elif method=="thread/fork":
  assert p["threadId"]=="parent" and p["experimentalPredictionMode"] and p["ephemeral"] and p["excludeTurns"]
  result(i,{"thread":{"id":"parent" if mode=="bad-fork" else "fork"+str(count),"ephemeral":True}})
 elif method=="thread/unsubscribe":result(i,{})
 elif method=="turn/start":
  count+=1;thread=p["threadId"];tid="turn"+str(count)
  if mode=="approval":
   send({"id":1000,"method":"item/commandExecution/requestApproval","params":{}})
   continue
  if thread=="parent":
   answer="worked on original goal"
   if mode!="missing-hook":
    event={"hook_event_name":"Stop","session_id":"root","turn_id":tid,"stop_hook_active":False}
    if mode=="wrong-hook":event["turn_id"]="different"
    subprocess.run([sys.executable,str(pathlib.Path(__file__).resolve().parents[1]/"hooks/stop.py")],input=json.dumps(event),text=True,check=True)
  else:
   assert "outputSchema" in p
   answer=("{bad" if mode=="malformed" else json.dumps({"suggestion":None if mode=="null" or (mode=="one" and count>=4) else "Run the tests"}))
  # Interleave unrelated completion; it must not count.
  send({"method":"turn/completed","params":{"threadId":"other","turn":{"id":tid,"status":"completed"}}})
  send({"method":"item/completed","params":{"threadId":thread,"turnId":tid,"item":{"type":"agentMessage","text":answer}}})
  result(i,{"turn":{"id":tid}})
  send({"method":"turn/completed","params":{"threadId":thread,"turn":{"id":tid,"status":"failed" if mode=="failed" else "completed"}}})
 elif "error" in m:pass
 else:raise RuntimeError(method)
