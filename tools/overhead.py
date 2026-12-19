import os, json, statistics
def scan(root):
    pk=[]; dur=[]; pad=0; tot=0
    for c in sorted(os.listdir(root)):
        p=os.path.join(root,c)
        if not os.path.isdir(p): continue
        for f in sorted(os.listdir(p)):
            if not f.endswith('.log'): continue
            last=0; k=0; pd=0
            for line in open(os.path.join(p,f)):
                a=line.split(',')
                if len(a)<2: continue
                k+=1; pd += ('p' in a[1]); last=max(last,int(a[0]))
            pk.append(k); dur.append(last/1e9); pad+=pd; tot+=k
    return dict(traces=len(pk), mean_pkts=round(statistics.mean(pk),1), med_pkts=statistics.median(pk),
                med_dur=round(statistics.median(dur),2), mean_dur=round(statistics.mean(dur),2),
                padding_frac=round(pad/max(tot,1),4))
base = scan('/workspace/ta/out/long-noop')
out = {"undefended": base}
for d in ['front','tamaraw','interspace','regulator','breakpad','eph']:
    s = scan(f'/workspace/ta/out/long-{d}')
    s['bw_overhead_pct'] = round(100*(s['mean_pkts']/base['mean_pkts']-1),1)
    s['lat_overhead_pct'] = round(100*(s['med_dur']/base['med_dur']-1),1)
    out[d]=s
json.dump(out, open('/workspace/ta/results/overhead_long.json','w'), indent=1)
print(json.dumps(out, indent=1))
