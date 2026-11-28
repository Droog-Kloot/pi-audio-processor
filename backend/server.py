import json
import math
import os
import yaml
import threading
from contextlib import contextmanager
from pathlib import Path
from flask import Flask, request, jsonify
import websocket

app = Flask(__name__, static_folder=str(Path(__file__).resolve().parents[1] / "web"), static_url_path="/static")
lock = threading.Lock()
STATE = Path(__file__).resolve().parents[1] / 'state' / 'active.yml'

def save_config(c):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix('.tmp')
    with tmp.open('w') as stream:
        yaml.safe_dump(c, stream, sort_keys=False)
        stream.flush()
        os.fsync(stream.fileno())
    tmp.replace(STATE)

def rpc(ws, command, value=None):
    ws.send(json.dumps(command if value is None else {command: value}))
    reply = json.loads(ws.recv())[command]
    if reply["result"] != "Ok":
        raise RuntimeError(str(reply))
    return reply.get("value")

@contextmanager
def connect():
    ws = websocket.create_connection("ws://127.0.0.1:1234", timeout=3)
    try:
        yield ws
    finally:
        ws.close()

def config(ws):
    value = rpc(ws, "GetConfigJson")
    return json.loads(value) if isinstance(value, str) else value

@app.get("/")
def index():
    return app.send_static_file("index.html")

@app.get("/api/meters")
def meters():
    with lock, connect() as ws:
        return jsonify(state=rpc(ws,"GetState"), capture=rpc(ws,"GetCaptureSignalPeak"), playback=rpc(ws,"GetPlaybackSignalPeak"))

@app.get("/api/settings")
def settings():
    with lock, connect() as ws:
        c = config(ws)
        f = c["filters"]
        p = c["processors"]["compressor"]["parameters"]
        return jsonify(effects={key: any(name in step.get("names",[]) and not step.get("bypassed",False) for step in c["pipeline"]) if key!="compressor" else any(step.get("name")=="compressor" and not step.get("bypassed",False) for step in c["pipeline"]) for key,name in {"eq":"eq_1","lowpass":"lowpass","limiter":"limiter","compressor":"compressor"}.items()}, eq=[f["eq_"+str(i)]["parameters"]["gain"] for i in range(1,11)], input_gain=f["input_gain"]["parameters"]["gain"], output_gain=f["output_gain"]["parameters"]["gain"], lowpass=f["lowpass"]["parameters"]["freq"], threshold=p["threshold"], ratio=p["factor"], attack=p["attack"]*1000, release=p["release"]*1000, makeup=p["makeup_gain"], ceiling=f["limiter"]["parameters"]["clip_limit"], mono=any(x["type"]=="Mixer" and not x.get("bypassed",False) for x in c["pipeline"]))

def number(v, lo, hi):
    if isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) or not lo <= v <= hi:
        raise ValueError("Invalid parameter")
    return v

@app.post("/api/settings")
def update():
    if not request.is_json:
        return jsonify(error="JSON required"),415
    data = request.get_json()
    with lock, connect() as ws:
        c = config(ws)
        f = c["filters"]
        p = c["processors"]["compressor"]["parameters"]
        for key,v in data.items():
            if key=="eq":
                if not isinstance(v,list) or len(v)!=10: raise ValueError("Ten bands required")
                for i,g in enumerate(v,1): f["eq_"+str(i)]["parameters"]["gain"]=number(g,-12,12)
            elif key in ("input_gain","output_gain"):
                f[key]["parameters"]["gain"]=number(v,-60,12)
            elif key=="lowpass": f[key]["parameters"]["freq"]=number(v,1000,22000)
            elif key=="ceiling": f["limiter"]["parameters"]["clip_limit"]=number(v,-30,0)
            elif key=="threshold": p[key]=number(v,-60,0)
            elif key=="ratio": p["factor"]=number(v,1,20)
            elif key=="makeup": p["makeup_gain"]=number(v,0,24)
            elif key in ("attack","release"): p[key]=number(v,1,2000)/1000
            elif key=="effects":
                if not isinstance(v,dict): raise ValueError("Invalid effects")
                groups={"eq":["eq_"+str(i) for i in range(1,11)],"lowpass":["lowpass"],"limiter":["limiter"]}
                # Split combined filter steps so each effect can be bypassed independently.
                pipeline=[]
                for step in c["pipeline"]:
                    if step["type"]=="Filter" and len(step.get("names",[]))>1:
                        for name in step["names"]:
                            pipeline.append(dict(step,names=[name]))
                    else: pipeline.append(step)
                c["pipeline"]=pipeline
                for effect,enabled in v.items():
                    if effect not in (*groups,"compressor") or not isinstance(enabled,bool): raise ValueError("Invalid effect")
                    for step in pipeline:
                        if (effect=="compressor" and step.get("name")=="compressor") or (effect in groups and any(n in groups[effect] for n in step.get("names",[]))):
                            step["bypassed"]=not enabled
            elif key=="mono":
                if not isinstance(v,bool): raise ValueError("Boolean required")
                for step in c["pipeline"]:
                    if step["type"]=="Mixer": step["bypassed"]=not v
            else: raise ValueError("Unknown parameter")
        rpc(ws,"SetConfigJson",json.dumps(c))
        save_config(c)
    return jsonify(ok=True)

@app.errorhandler(Exception)
def error(exc):
    from werkzeug.exceptions import HTTPException
    if isinstance(exc,HTTPException): return jsonify(error=exc.description),exc.code
    return jsonify(error=str(exc)),400 if isinstance(exc,ValueError) else 503

if __name__=="__main__":
    app.run(host="0.0.0.0",port=8080,debug=False)
