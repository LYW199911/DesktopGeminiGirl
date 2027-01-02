"""Stands in for `agy acp`. argv[1]: how it behaves."""
import json,sys,time,os
mode=sys.argv[1]; n=0; sess=0
def out(o): sys.stdout.write((o if isinstance(o,str) else json.dumps(o))+"\n"); sys.stdout.flush()
if mode=="noisy": sys.stderr.write("x"*400000); sys.stderr.flush()
for line in sys.stdin:
    m=json.loads(line); k=m.get("method"); i=m.get("id")
    if k=="session/new": sess+=1; out({"id":i,"result":{"sessionId":f"s{sess}","models":{"availableModels":[1]}}})
    elif k=="session/prompt":
        sid=m["params"]["sessionId"]
        if mode=="die": os._exit(3)
        if mode=="hang": continue
        if mode=="odd":
            for o in ("[1,2]","not json","7",'{"id":"abc","result":1}','{"method":"session/update","params":{"update":7}}'): out(o)
        if mode=="asks":
            out({"id":i,"method":"session/request_permission","params":{"options":[{"kind":"allow_once","optionId":"y"},{"kind":"reject_once","optionId":"n"}]}})
            a=json.loads(sys.stdin.readline()); said="N" if a["result"]["outcome"].get("optionId")=="n" else "Y"
        else: said="ok"
        out({"method":"session/update","params":{"sessionId":"other","update":{"sessionUpdate":"agent_message_chunk","content":{"type":"text","text":"WRONG"}}}})
        out({"method":"session/update","params":{"sessionId":sid,"update":{"sessionUpdate":"agent_message_chunk","content":{"type":"text","text":f"{said} {sid}"}}}})
        out({"id":i,"result":{"stopReason":"end_turn"}})
    elif i is not None: out({"id":i,"result":{}})
