import requests, json, sys, time, concurrent.futures as cf
A="https://api.moysklad.ru/api/remap/1.2"
S=requests.Session(); S.verify="/root/.ccr/ca-bundle.crt"; S.headers["Accept-Encoding"]="gzip"
def get(url, params=None):
    for i in range(12):
        try: r=S.get(url, params=params, timeout=120)
        except Exception as e:
            print('net err',e.__class__.__name__,file=sys.stderr); time.sleep(3+i*3); continue
        if r.status_code==200: return r.json()
        if r.status_code in (429,500,502,503,504): time.sleep(2+i*2); continue
        raise Exception(f"{r.status_code} {r.text[:300]}")
    raise Exception("retries")
def pid(meta): return meta['href'].split('/')[-1].split('?')[0]
def doc_lines(entity, flt, out):
    first=get(f"{A}/entity/{entity}", {"limit":1,"filter":flt})
    n=first['meta']['size']; print(entity,n,file=sys.stderr)
    offs=list(range(0,n,100))
    import os
    os.makedirs('pages_'+entity,exist_ok=True)
    def page(o):
        fn=f'pages_{entity}/{o}.json'
        if os.path.exists(fn): return json.load(open(fn))
        res=page2(o); json.dump(res,open(fn,'w')); return res
    def page2(o):
        d=get(f"{A}/entity/{entity}", {"limit":100,"offset":o,"filter":flt,"expand":"positions","order":"moment,asc"})
        res=[]
        for r in d['rows']:
            pos=r['positions']
            rows=pos.get('rows',[])
            if pos['meta']['size']>len(rows):
                rows=[]; off=0
                while off<pos['meta']['size']:
                    pp=get(pos['meta']['href'],{"limit":1000,"offset":off}); rows+=pp['rows']; off+=1000
            for p in rows:
                res.append([r['moment'][:19], r['id'], pid(r['agent']['meta']) if 'agent' in r else None,
                            pid(r['store']['meta']) if 'store' in r else None, pid(p['assortment']['meta']),
                            p['assortment']['meta']['type'], p['quantity'], p['price']/100, p.get('discount',0)])
        return res
    allrows=[]
    with cf.ThreadPoolExecutor(4) as ex:
        for i,res in enumerate(ex.map(page,offs)):
            allrows+=[x+[o] for x,o in zip(res,[offs[i]]*len(res))]
            if i%50==0: print(entity,i,len(offs),file=sys.stderr,flush=True)
    json.dump(allrows,open(out,'w'))
if __name__=="__main__":
    doc_lines(sys.argv[1], sys.argv[2], sys.argv[3])
