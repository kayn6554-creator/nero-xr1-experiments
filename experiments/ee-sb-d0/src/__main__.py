"""102: pack ircup|all. Atlas: prepare archive.zip. No training on import."""
import sys,os,json,zipfile,hashlib,glob,shutil,subprocess,tempfile,csv
from pathlib import Path as P
import numpy as np
from cache import frames
tasks='ircup noise ph stemp tds temp weigh wind'.split()
def digest(p):
    h=hashlib.sha256()
    with open(p,'rb') as f:
        for b in iter(lambda:f.read(1<<20),b''): h.update(b)
    return h.hexdigest()
def check(ok,why):
    if not ok: raise ValueError(why)
def pack(mode):
    root=P(os.getenv('D0_DATA','/data/panhe/lerobot_data'))
    check(mode in tasks+['all'],'unknown task')
    out=P.cwd()/('d0-'+mode+'.zip')
    check(not out.exists(),'archive exists: '+str(out))
    tmp=out.with_suffix('.part')
    rows=[]
    with zipfile.ZipFile(tmp,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=1) as z:
        for task in tasks if mode=='all' else [mode]:
            name='nero_'+task+'_v1'
            path=root/name/'depth'
            m=json.loads((path/'depth_info.json').read_text())
            check(m['unit']=='mm' and m['pix_fmt']=='gray16le',name)
            for i,key in enumerate(sorted(m['episodes'],key=int)):
                meta=m['episodes'][key]
                n=int(meta['front']['frames'])
                check(0<n<=10000 and all(meta[c]['ok'] and int(meta[c]['frames'])==n for c in ('front','wrist')), (name,key))
                a=np.empty((n,2,128,128),dtype='<u2')
                for j,cam in enumerate(('front','wrist')):
                    count=0
                    for k,f in enumerate(frames(path/cam/f'episode_{int(key):06d}.mkv')):
                        check(k<n,'extra frame')
                        a[k,j]=f
                        count+=1
                    check(count==n,(name,key,cam,count,n))
                v=((a>0)&(a<2000)).mean((2,3))
                blank=(v==0).sum(0).tolist()
                rel=f'{name}/{int(key)}.npy'
                with z.open(rel,'w',force_zip64=True) as f: np.save(f,a,allow_pickle=False)
                rows.append(dict(name=name,episode=int(key),n=n,blank=blank,valid=v.mean(0).tolist()))
                if (i+1)%10==0 or i+1==len(m['episodes']): print(name,i+1,'/',len(m['episodes']),flush=True)
        z.writestr('index.json',json.dumps(rows))
    tmp.rename(out)
    print('PACKED',out,len(rows),'episodes',sum(x['n'] for x in rows),'frames','bytes',out.stat().st_size)
    print('SHA256',digest(out))
def prepare(archive):
    base=P(os.getenv('D0_ROOT','/mnt/panhe')).resolve()
    index=base/'dataset/xr1_ee_sb_mix_20261125/nero_r1'
    work=P(tempfile.mkdtemp(prefix='d0-full-',dir=base))
    print('WORK',work,flush=True)
    with zipfile.ZipFile(sys.argv[0]) as tool:
        for fn in ['run.sh','stage.py','verify.py','d0_input.py']:
            (work/fn).write_bytes(tool.read(fn))
    targets={}
    names={'nero_'+t+'_v1' for t in tasks}
    for p in sorted(set(P(p).resolve() for p in glob.glob(str(index/'**/*.json'),recursive=True))):
        d=json.loads(p.read_text())
        s=d['source']
        if s['dataset'] not in names: continue
        key=(s['dataset'],int(s['episode_index']))
        check(key not in targets,('duplicate',key))
        targets[key]=p
    check(targets,'no XR1 index')
    cache=work/'cache'
    for split in ['train','val']: (cache/split).mkdir(parents=True)
    print('SHA256',digest(archive),flush=True)
    accepted={}
    seen=set()
    with zipfile.ZipFile(archive) as z,open(work/'pairing.csv','w',newline='') as log:
        w=csv.writer(log)
        w.writerow(['dataset','episode','frames','blank','valid','status'])
        for r in json.loads(z.read('index.json')):
            name,ep,n=r['name'],int(r['episode']),int(r['n'])
            key=(name,ep)
            check(name in names and key not in seen and 0<n<=10000,key)
            seen.add(key)
            try:
                p=targets[key]
                d=json.loads(p.read_text())
                s=d['source']
                check(str(s.get('episode_success')).lower() in ('success','true','1','1.0'),'label')
                check(not s.get('failure_step') and d.get('trajectory_type','success')=='success','not success')
                check(int(d['num_frames'])==n and len(s['step_index'])==n and len(s['camera_stamp_ms'])==n,'length mismatch')
                for cam in ['front','wrist']:
                    rgb=d['images'][cam][0]
                    check(P(rgb['path']).is_file() and int(rgb.get('start',0))>=0,'RGB '+cam)
                check(max(r['blank'])<n,'empty camera')
                rel=f'{name}/{ep}.npy'
                check(0<z.getinfo(rel).file_size-n*65536<2048,'size')
            except (ValueError,KeyError,IndexError,TypeError) as err:
                w.writerow([name,ep,n,r['blank'],r['valid'],str(err)])
                print('SKIP',key,str(err))
                continue
            w.writerow([name,ep,n,r['blank'],r['valid'],'candidate'])
            accepted.setdefault(name,[]).append((ep,p,rel,n))
        with open(cache/'mapping.csv','w',newline='') as f:
            writer=csv.writer(f)
            writer.writerow(['json','dataset','episode','frames','split'])
            for name,group in sorted(accepted.items()):
                group.sort(key=lambda x:hashlib.sha256(f'{name}/{x[0]}'.encode()).digest())
                hold=max(1,round(len(group)*0.1)) if len(group)>1 else 0
                print(name,'train',len(group)-hold,'val',hold,flush=True)
                for i,(ep,p,rel,n) in enumerate(group):
                    split='val' if i<hold else 'train'
                    dest=cache/split/f'{name}_{ep:06d}.npy'
                    with z.open(rel) as src,open(dest,'xb') as dst: shutil.copyfileobj(src,dst)
                    a=np.load(dest,mmap_mode='r',allow_pickle=False)
                    check(a.shape==(n,2,128,128) and a.dtype==np.uint16,'cache format')
                    dest.with_suffix('.json').symlink_to(p)
                    writer.writerow([p,name,ep,n,split])
    count=sum(map(len,accepted.values()))
    print('PAIRED',count,'/',len(seen),'INDEX',len(targets),flush=True)
    check(count>0,'No matches. Inspect pairing.csv')
    (cache/'READY').write_text(str(count))
    subprocess.run([sys.executable,'-B',str(work/'stage.py'),str(base/'xr1'),str(work/'work')],check=True)
    print('PREPARED',work,'No training started. Check timing and pairing.csv before smoke.')
os.umask(0o077)
if len(sys.argv)!=3: raise SystemExit('pack ircup|all OR prepare path.zip')
if sys.argv[1]=='pack': pack(sys.argv[2])
elif sys.argv[1]=='prepare': prepare(P(sys.argv[2]))
else: raise SystemExit('unknown command')
