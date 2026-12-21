"""Atlas read-only checks on staged code and data. No trainer, no accelerator calls."""
import os,sys,ast,subprocess,zipfile,csv,json,tempfile,shutil,traceback,hashlib,zlib
from collections import Counter
from pathlib import Path as P
os.umask(0o077)
for k in ['OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','OMP_NUM_THREADS','NUMEXPR_NUM_THREADS']: os.environ[k]='1'
os.environ.update(CUDA_VISIBLE_DEVICES='',TORCH_DEVICE_BACKEND_AUTOLOAD='0',HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',TOKENIZERS_PARALLELISM='false',XR1_DEVICE_TYPE='cpu',MAX_LENGTH='20000')
os.environ.setdefault('XR1_BASE_VLM','/mnt/wzh/checkpoints/Qwen3-VL-4B-Instruct')
import numpy as np
base=P(os.getenv('D0_ROOT','/mnt/panhe')).resolve()
def check(ok,why):
    if not ok: raise ValueError(why)
def rows(p):
    with open(p) as f: return list(csv.DictReader(f))
def crc(p):
    c=0
    with open(p,'rb') as f:
        for b in iter(lambda:f.read(1048576),b''): c=zlib.crc32(b,c)
    return c
def locate():
    path=base/'d0-all.zip'
    with zipfile.ZipFile(path) as z:
        index=json.loads(z.read('index.json'))
        expected={(r['name'],int(r['episode'])):z.getinfo("%s/%s.npy"%(r['name'],r['episode'])).CRC for r in index}
    check(len(index)==len(expected)>0,'duplicate or empty archive')
    print('ARCHIVE',len(index),'episodes',sum(r['n'] for r in index),'frames')
    for w in sorted(base.glob('d0-full-*'),key=lambda w:w.stat().st_mtime,reverse=True):
        try:
            if not (w/'cache/READY').exists() or not (w/'work/mibot/d0_input.py').exists(): continue
            data=rows(w/'cache/mapping.csv')
            if len(data)!=len(index): continue
            if all(crc(w/'cache'/r['split']/('%s_%06d.npy'%(r['dataset'],int(r['episode']))))==expected[r['dataset'],int(r['episode'])] for r in data):
                print('REUSE verified cache',w)
                return w
        except (OSError,KeyError,ValueError): continue
    check(shutil.disk_usage(base).free>sum(x['n']*65536 for x in index)+3*1024**3,'disk space')
    print('Preparing isolated full workspace',flush=True)
    result=subprocess.run([sys.executable,'-B','-u',str(base/'d0_full.pyz'),'prepare',str(path)],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
    print(result.stdout)
    result.check_returncode()
    paths=[line.removeprefix('WORK ').strip() for line in result.stdout.splitlines() if line.startswith('WORK ')]
    if not paths:
        paths=[line.split(maxsplit=2)[1] for line in result.stdout.splitlines() if line.startswith('PREPARED ')]
    check(len(paths)==1,'Cannot identify new workspace. Pass its path explicitly.')
    return P(paths[0]).resolve()
def inventory():
    seen=set()
    counts=Counter()
    splitcounts=Counter()
    totals=Counter()
    hist=np.zeros((2,65536),dtype=np.int64)
    with open(out/'quality.csv','w',newline='') as f:
        wr=csv.writer(f)
        wr.writerow(['dataset','ep','split','cam','frames','valid_fraction','blank_frames','zero_fraction','at_least_2m','nonincreasing_rgb_timestamps'])
        for i,r in enumerate(mapping):
            name,ep,n,split=r['dataset'],int(r['episode']),int(r['frames']),r['split']
            check((name,ep) not in seen and split in ('train','val'),'duplicate or bad split')
            seen.add((name,ep))
            p=cache/split/f'{name}_{ep:06d}.json'
            check(p.resolve(strict=True)==P(r['json']).resolve(strict=True),str(p))
            d=json.loads(p.read_text())
            s=d['source']
            check((s['dataset'],int(s['episode_index']),int(d['num_frames']))==(name,ep,n),str(p))
            check(len(s['step_index'])==n and str(s['episode_success']).lower() in ('success','1','true','1.0'),'label')
            counts[name]+=1
            splitcounts[split]+=1
            totals['frames']+=n
            a=np.load(p.with_suffix('.npy'),mmap_mode='r',allow_pickle=False)
            check(a.dtype==np.uint16 and a.shape==(n,2,128,128),p)
            for j,cam in enumerate(['front','wrist']):
                rgb=d['images'][cam][0]
                check(P(rgb['path']).is_file() and int(rgb.get('start',0))>=0,'RGB path')
                b=a[:,j]
                freq=np.bincount(b.ravel(),minlength=65536)
                hist[j]+=freq
                blank=int((~((b>0)&(b<2000)).any((1,2))).sum())
                valid=freq[1:2000].sum()/b.size
                bad='NA'
                try:
                    times=np.asarray(s['camera_stamp_ms'],dtype=float)
                    if times.shape==(n,2):
                        bad=int((np.diff(times[:,j])<=0).sum())
                        totals['rgb_nonincreasing']+=bad
                    else: totals['rgb_stamp_unknown']+=1
                except (KeyError,TypeError,ValueError): totals['rgb_stamp_unknown']+=1
                totals['blank_'+cam]+=blank
                if blank==n: totals['dead_streams']+=1
                wr.writerow([name,ep,split,cam,n,round(valid,5),blank,round(freq[0]/b.size,5),round(freq[2000:].sum()/b.size,5),bad])
            if i%100==99: print('scanned',i+1,flush=True)
    print('TASKS',dict(counts),'SPLIT',dict(splitcounts),'QUALITY',dict(totals))
    for cam,h in zip(['front','wrist'],hist):
        c=np.cumsum(h[1:])
        print(cam,'valid <2m %.2f%% zero %.2f%% >=2m %.2f%%'%(100*h[1:2000].sum()/h.sum(),100*h[0]/h.sum(),100*h[2000:].sum()/h.sum()),'nonzero P05/50/95 mm',np.searchsorted(c,c[-1]*np.array([.05,.5,.95]))+1)
    print('Depth cache has no independent timestamps. Synchronization unverified.')
    check(not totals['dead_streams'],'empty streams')
    check(counts==Counter(dict(zip(['nero_'+k+'_v1' for k in 'ircup noise ph stemp tds temp weigh wind'.split()],[20,84,22,20,22,48,111,102]))) and totals['frames']==130413,'not the expected full dataset')
    check(dict(splitcounts)=={'train':387,'val':42},'unexpected split')
def motion():
    ff=shutil.which('ffmpeg')
    if not ff:
        import imageio_ffmpeg
        ff=imageio_ffmpeg.get_ffmpeg_exe()
    picked={}
    for r in mapping:
        name=r['dataset']
        if name not in picked or int(r['episode'])<int(picked[name]['episode']): picked[name]=r
    for name,r in sorted(picked.items()):
        p=cache/r['split']/('%s_%06d.json'%(name,int(r['episode'])))
        d=json.loads(p.read_text())
        depth=np.load(p.with_suffix('.npy'),mmap_mode='r')
        n=min(200,len(depth))
        if n<25: continue
        for j,cam in enumerate(['front','wrist']):
            rgb=d['images'][cam][0]
            start=int(rgb.get('start',0))
            cmd=[ff,'-nostdin','-v','error','-threads','1','-filter_threads','1','-i',rgb['path'],'-vf',f'trim=start_frame={start}:end_frame={start+n},scale=128:128:flags=neighbor','-frames:v',str(n),'-vsync','0','-f','rawvideo','-pix_fmt','gray','-']
            raw=subprocess.check_output(cmd,timeout=100)
            x=np.frombuffer(raw,dtype=np.uint8).reshape(n,128,128).astype('f')
            y=depth[:n,j].astype('f')
            valid=(y>0)&(y<2000)
            dx=np.minimum(abs(np.diff(x,axis=0)),40).mean((1,2))
            dy=(np.minimum(abs(np.diff(y,axis=0)),100)*valid[1:]*valid[:-1]).mean((1,2))
            lags=range(-5,6)
            scores=[]
            for k in lags:
                a,b=dx[5:-5],dy[5+k:len(dy)-5+k]
                scores.append(float(np.corrcoef(a,b)[0,1]) if min(a.std(),b.std())>1e-6 else -2.)
            best=int(np.argmax(scores))
            if max(scores)<-1: print('MOTION',name,cam,'insufficient variation')
            else: print('MOTION',name,cam,'lag',lags[best],'r0 %.3f best %.3f'%(scores[5],scores[best]),flush=True)
    print('Motion correlation only. Positive lag means later depth; never auto-shift.')

def checkpoint():
    import torch
    name='nero-piper-ee-sb-retry-20261202-092550'
    path=P(os.environ.get('NERO_INIT_SHARD',base/'output'/name/'project_xr1-910c-joint-full'/name/'epoch2-step18000.ckpt/checkpoint/mp_rank_00_model_states.pt'))
    print('SHARD',path,path.stat().st_size)
    obj=torch.load(path,map_location='meta',mmap=True,weights_only=False)
    state=obj.get('module') or obj.get('state_dict')
    check(state,'checkpoint format')
    for k,shape in [('state_projector.layers.0.weight',(1024,60)),('action_projector.layers.0.weight',(1024,60)),('action_output_layer.layers.2.weight',(60,1024)),('sink.weight',(1,1024))]:
        check(tuple(state['model.'+k].shape)==shape,k)
    check(not any('depth_encoder.' in k for k in state),'unexpected depth weights')
    print('4 interface shapes OK, tensors',len(state),'not a strict load')
def batch():
    import torch,yaml
    from mibot.data.datasets.json_dataset import JsonDataset
    from mibot.data.collate.custom_collate import CustomCollate
    cfg=yaml.safe_load((work/'configs/data/nero3_piper_ee_sb_20261125.yaml').read_text())['data']['params']
    cfg.update(max_steps=3,finite_epoch=True)
    t=cfg['train_datasets']
    t.update(paths=[str(cache/'train')],batch_size=2,step_prompt=False,step_merge23=False)
    check(t['action_layout']=='nero_ee_sb' and t['action_length']==30 and t['gripper_absolute'],'data config')
    ds=JsonDataset(cfg)
    anchors=Counter()
    pick={}
    for i,s in enumerate(ds.samples):
        name=P(s['file']).stem.rsplit('_',1)[0]
        anchors[name]+=1
        pick.setdefault(name,i)
    print('ANCHORS after dwell',len(ds),dict(anchors),'steps/epoch for batch 2 per device',{k:(len(ds)+2*k-1)//(2*k) for k in [1,2,4,8]})
    check(len(pick)==8,'missing tasks')
    collate=CustomCollate()
    items=[]
    for name,i in sorted(pick.items()):
        item=ds[i]
        sample=ds.samples[i]
        a=np.load(P(sample['file']).with_suffix('.npy'),mmap_mode='r')[sample['frame_index']]
        v=(a>0)&(a<2000)
        check(np.allclose(item['depth'].numpy(),np.concatenate([a*v/2000.,v])),'depth mismatch')
        items.append(item)
        if len(items)==2:
            b=collate(items)
            for key,shape in [('depth',(2,4,128,128)),('state',(2,1,60)),('action',(2,30,60)),('action_mask',(2,30,60))]:
                check(tuple(b[key].shape)==shape and torch.isfinite(b[key]).all().item(),(key,b[key].shape))
            check(b['image_grid_thw'].shape[0]==4 and torch.equal(b['depth'],torch.stack([x['depth'] for x in items])),'image count or batch order')
            check(b['action_mask'][:,:,:7].any().item(),'no shared supervision')
            items=[]
    print('4 real batches, 8 tasks, RGB+depth/state/action OK')
def gradient():
    import torch
    from torch import nn
    import importlib.util
    spec=importlib.util.spec_from_file_location('d0_input',work/'mibot/d0_input.py')
    m=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    read_depth=m.read_depth
    torch.manual_seed(7)
    tree=ast.parse((work/'mibot/models/VLA/xr1.py').read_text())
    nodes=[x for x in ast.walk(tree) if isinstance(x,ast.Assign) and ast.unparse(x.targets[0])=='self.depth_encoder']
    check(len(nodes)==1,'encoder missing')
    block=next(x.body for x in ast.walk(tree) if isinstance(getattr(x,'body',None),list) and nodes[0] in x.body)
    i=block.index(nodes[0])
    module=nn.Module()
    exec(compile(ast.Module(body=block[i:i+3],type_ignores=[]),'encoder','exec'),dict(self=module,nn=nn,torch=torch))
    net=module.depth_encoder.float()
    samples=[]
    for p in sorted((cache/'train').glob('*.json')):
        a=read_depth(p,0)
        if a[2:].any(): samples.append(a)
        if len(samples)==2: break
    check(len(samples)==2,'missing usable depth')
    x=torch.from_numpy(np.stack(samples)).float()
    opt=torch.optim.SGD(net.parameters(),lr=.01)
    target=torch.randn(2,1024)
    for step in range(2):
        opt.zero_grad()
        y=net(x)
        if step==0: check(y.abs().max().item()==0,'nonzero initial residual')
        loss=(y-target).square().mean()
        loss.backward()
        first,last=[float(net[i].weight.grad.norm()) for i in [0,-1]]
        print('CPU synthetic loss step',step,'first,last grad',first,last)
        check(np.isfinite([first,last]).all() and last>0 and (step==0 or first>0),'gradient failed')
        opt.step()
    print('isolated FP32 encoder only, no weights saved')
def execute(label,fn):
    print('BEGIN',label,flush=True)
    try:
        fn()
        print('PASS',label,flush=True)
    except Exception:
        traceback.print_exc()
        failures.append(label)
        print('FAIL',label,flush=True)
if __name__=='__main__':
    failures=[]
    w=P(sys.argv[1]).resolve() if len(sys.argv)==2 else locate()
    work=w/'work'
    cache=w/'cache'
    check((w/'cache/mapping.csv').is_file() and (w/'work/mibot/d0_input.py').is_file(),f'Invalid D0 workspace: {w}')
    out=P(tempfile.mkdtemp(prefix='cpu-',dir=w))
    print('AUDIT',out,flush=True)
    mapping=rows(cache/'mapping.csv')
    os.chdir(work)
    sys.path[:0]=[str(work),str(base/'xr1')]
    execute('full_data',inventory)
    execute('motion_sample',motion)
    execute('launcher_syntax',lambda:subprocess.run(['bash','-n',str(w/'run.sh')],check=True))
    execute('checkpoint_metadata',checkpoint)
    execute('encoder_gradient',gradient)
    execute('real_batches',batch)
    print('END failed checks:',failures,'No training started.')
    sys.exit(int(bool(failures)))
