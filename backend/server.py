import json
import math
import os
import re
import yaml
import threading
import time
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
        ensure_highpass(c)
        f = c["filters"]
        p = c["processors"]["compressor"]["parameters"]
        return jsonify(highpass=f["highpass"]["parameters"]["freq"], slope=12*sum(1 for step in c["pipeline"] for name in step.get("names",[]) if name=="lowpass" or name.startswith("lowpass_stage_")), effects={key: any(name in step.get("names",[]) and not step.get("bypassed",False) for step in c["pipeline"]) if key!="compressor" else any(step.get("name")=="compressor" and not step.get("bypassed",False) for step in c["pipeline"]) for key,name in {"highpass":"highpass","eq":"eq_1","lowpass":"lowpass","limiter":"limiter","compressor":"compressor"}.items()}, eq=[f["eq_"+str(i)]["parameters"]["gain"] for i in range(1,11)], input_gain=f["input_gain"]["parameters"]["gain"], output_gain=f["output_gain"]["parameters"]["gain"], lowpass=f["lowpass"]["parameters"]["freq"], threshold=p["threshold"], ratio=p["factor"], attack=p["attack"]*1000, release=p["release"]*1000, makeup=p["makeup_gain"], ceiling=f["limiter"]["parameters"]["clip_limit"], mono=any(x["type"]=="Mixer" and not x.get("bypassed",False) for x in c["pipeline"]))

def ensure_highpass(c):
    if "highpass" not in c["filters"]:
        c["filters"]["highpass"]={"type":"Biquad","parameters":{"type":"Highpass","freq":50,"q":0.70710678}}
        c["pipeline"].insert(0,{"type":"Filter","channels":[0,1],"names":["highpass"],"bypassed":True})

@app.get("/api/system")
def system_stats():
    with open("/proc/stat") as stream:
        values=list(map(int,stream.readline().split()[1:9]))
    try: temp=float(Path("/sys/class/thermal/thermal_zone0/temp").read_text())/1000
    except (OSError,ValueError): temp=None
    return jsonify(total=sum(values),idle=values[3]+values[4],temperature=temp)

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
        ensure_highpass(c)
        f = c["filters"]
        p = c["processors"]["compressor"]["parameters"]
        for key,v in data.items():
            if key=="eq":
                if not isinstance(v,list) or len(v)!=10: raise ValueError("Ten bands required")
                for i,g in enumerate(v,1): f["eq_"+str(i)]["parameters"]["gain"]=number(g,-12,12)
            elif key in ("input_gain","output_gain"):
                f[key]["parameters"]["gain"]=number(v,-60,12)
            elif key=="highpass": f[key]["parameters"]["freq"]=number(v,20,1000)
            elif key=="lowpass":
                freq=number(v,1000,22000)
                for name in f:
                    if name=="lowpass" or name.startswith("lowpass_stage_"): f[name]["parameters"]["freq"]=freq
            elif key=="slope":
                if v not in (12,24,36,48,60,72,84,96): raise ValueError("Invalid slope")
                n=int(v/12)
                freq=f["lowpass"]["parameters"]["freq"]
                for name in list(f):
                    if name.startswith("lowpass_stage_"): del f[name]
                names=["lowpass"]+["lowpass_stage_"+str(i) for i in range(1,n)]
                for i,name in enumerate(names):
                    f[name]={"type":"Biquad","parameters":{"type":"Lowpass","freq":freq,"q":1/(2*math.cos((2*i+1)*math.pi/(4*n)))}}
                pipeline=[]
                for step in c["pipeline"]:
                    if step["type"]!="Filter": pipeline.append(step); continue
                    for name in step.get("names",[]):
                        if name.startswith("lowpass_stage_"): continue
                        pipeline.append(dict(step,names=names if name=="lowpass" else [name]))
                c["pipeline"]=pipeline
            elif key=="ceiling": f["limiter"]["parameters"]["clip_limit"]=number(v,-30,0)
            elif key=="threshold": p[key]=number(v,-60,0)
            elif key=="ratio": p["factor"]=number(v,1,20)
            elif key=="makeup": p["makeup_gain"]=number(v,0,24)
            elif key in ("attack","release"): p[key]=number(v,1,2000)/1000
            elif key=="effects":
                if not isinstance(v,dict): raise ValueError("Invalid effects")
                groups={"highpass":["highpass"],"eq":["eq_"+str(i) for i in range(1,11)],"lowpass":["lowpass"],"limiter":["limiter"]}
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
                        if (effect=="compressor" and step.get("name")=="compressor") or (effect in groups and any(n in groups[effect] or (effect=="lowpass" and n.startswith("lowpass_stage_")) for n in step.get("names",[]))):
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

PRESETS=STATE.parent / "presets"

def preset_path(name):
    if not re.fullmatch(r"[A-Za-z0-9 _-]{1,48}",name): raise ValueError("Invalid preset name")
    return PRESETS / (name+".json")

@app.get("/api/presets")
def presets():
    return jsonify(sorted(p.stem for p in PRESETS.glob("*.json")))

@app.post("/api/presets")
def store_preset():
    name=request.get_json()["name"]
    path=preset_path(name)
    with lock, connect() as ws:
        PRESETS.mkdir(parents=True,exist_ok=True)
        with path.open("x") as stream: json.dump(config(ws),stream,indent=2)
    return jsonify(ok=True)

@app.post("/api/presets/load")
def load_preset():
    path=preset_path(request.get_json()["name"])
    with lock, connect() as ws:
        c=json.loads(path.read_text())
        c["devices"]=config(ws)["devices"]
        rpc(ws,"SetConfigJson",json.dumps(c))
        save_config(c)
    return jsonify(ok=True)

@app.post("/api/presets/delete")
def delete_preset():
    with lock: preset_path(request.get_json()["name"]).unlink()
    return jsonify(ok=True)

@app.get("/api/devices")
def devices():
    with lock, connect() as ws:
        c=config(ws)
        result={}
        for key,cmd in (("capture","GetAvailableCaptureDevices"),("playback","GetAvailablePlaybackDevices")):
            current=c["devices"][key]["device"]
            options=rpc(ws,cmd,"Alsa")
            if not any(x[0]==current for x in options): options.insert(0,[current,"Current device"])
            result[key]={"current":current,"options":options}
        return jsonify(result)

@app.post("/api/devices")
def change_devices():
    data=request.get_json()
    with lock, connect() as ws:
        c=config(ws)
        for key,cmd in (("capture","GetAvailableCaptureDevices"),("playback","GetAvailablePlaybackDevices")):
            selected=data[key]
            current=c["devices"][key]["device"]
            if selected!=current and selected not in [x[0] for x in rpc(ws,cmd,"Alsa")]: raise ValueError("Unknown device")
            c["devices"][key]["device"]=selected
        rpc(ws,"ValidateConfigJson",json.dumps(c))
        rpc(ws,"SetConfigJson",json.dumps(c))
        save_config(c)
    return jsonify(ok=True)

AGC_FILE=STATE.parent / "agc.json"
AGC_DEFAULT={"enabled":False,"target":-18,"max_gain":12,"max_attenuation":12,"attack":0.5,"release":5,"silence":-60}
agc_settings=dict(AGC_DEFAULT)
try: agc_settings.update(json.loads(AGC_FILE.read_text()))
except (OSError,ValueError): pass
agc_gain=0.0
agc_error=None

@app.get("/api/agc")
def get_agc():
    return jsonify(**agc_settings,gain=agc_gain,error=agc_error)

@app.post("/api/agc")
def set_agc():
    global agc_settings
    data=request.get_json()
    limits={"target":(-40,-6),"max_gain":(0,30),"max_attenuation":(0,30),"attack":(.1,5),"release":(.5,30),"silence":(-80,-30)}
    with lock, connect() as ws:
        new=dict(agc_settings)
        for k,v in data.items():
            if k=="enabled" and isinstance(v,bool): new[k]=v
            elif k in limits: new[k]=number(v,*limits[k])
            else: raise ValueError("Invalid AGC setting")
        c=config(ws)
        if "agc_volume" not in c["filters"]:
            c["filters"]["agc_volume"]={"type":"Volume","parameters":{"fader":"Aux1","ramp_time":100}}
            i=next(i for i,s in enumerate(c["pipeline"]) if s.get("name")=="compressor")
            c["pipeline"].insert(i,{"type":"Filter","channels":[0,1],"names":["agc_volume"]})
            rpc(ws,"SetConfigJson",json.dumps(c))
            save_config(c)
        AGC_FILE.parent.mkdir(parents=True,exist_ok=True)
        AGC_FILE.write_text(json.dumps(new))
        agc_settings=new
    return jsonify(ok=True)

def agc_loop():
    global agc_gain,agc_error
    while True:
        time.sleep(.2)
        try:
            with lock, connect() as ws:
                s=agc_settings
                desired=0.0
                if s["enabled"]:
                    levels=rpc(ws,"GetCaptureSignalRms")
                    level=max(levels)
                    desired=agc_gain if level<s["silence"] else max(-s["max_attenuation"],min(s["max_gain"],s["target"]-level))
                tau=s["attack"] if desired<agc_gain else s["release"]
                gain=agc_gain+(desired-agc_gain)*(1-math.exp(-.2/tau)) if s["enabled"] else 0.0
                if abs(gain-agc_gain)>.01 or not s["enabled"]:
                    rpc(ws,"SetFaderVolume",[1,gain])
                    agc_gain=gain
                agc_error=None
        except Exception as exc: agc_error=str(exc)

if __name__=="__main__":
    threading.Thread(target=agc_loop,daemon=True).start()
    app.run(host="0.0.0.0",port=8080,debug=False)
