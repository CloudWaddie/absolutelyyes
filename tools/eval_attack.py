import subprocess, sys, os, json, time
SCRIPTS="/workspace/ta/scripts_cpu"
PY="/workspace/ta/.venv/bin/python"
def run(tool, d, extra=()):
    cmd=[PY, f"{SCRIPTS}/{tool}.py","--train","-d",d,"-c","95","-p","10","-s","6","-f","0","--seed","0","--epochs","20",*extra]
    t0=time.time()
    out=subprocess.run(cmd,capture_output=True,text=True)
    if out.returncode!=0:
        return {"error":out.stderr[-500:]}
    lines=[l for l in out.stdout.strip().split("\n") if l.strip()]
    acc=lines[-1].strip()
    return {"acc":float(acc),"secs":round(time.time()-t0)}
if __name__=="__main__":
    tool=sys.argv[1]; d=sys.argv[2]; key=sys.argv[3]
    extra=tuple(sys.argv[4:])
    res=run(tool,d,extra)
    res["dataset"]=d; res["attack"]=tool+"".join(extra); res["key"]=key
    with open(f"/workspace/ta/results/{key}.json","w") as f: json.dump(res,f)
    print(key, res)
