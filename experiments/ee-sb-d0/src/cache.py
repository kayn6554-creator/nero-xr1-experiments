"""Only consume explicitly reviewed RGB-D joins."""
import csv, json, sys, subprocess, shutil
import numpy as np
from pathlib import Path as P
def frames(p):
    ff=shutil.which('ffmpeg')
    if not ff:
        try:
            import imageio_ffmpeg
            ff=imageio_ffmpeg.get_ffmpeg_exe()
        except (ImportError,RuntimeError): pass
    if ff:
        with subprocess.Popen([ff,'-nostdin','-threads','1','-filter_threads','1','-v','error','-xerror','-i',str(p),'-map','0:v:0','-vsync','0','-vf','scale=128:128:flags=neighbor','-pix_fmt','gray16le','-f','rawvideo','-'],stdout=subprocess.PIPE) as proc:
            while True:
                buf=proc.stdout.read(32768)
                if not buf: break
                if len(buf)!=32768: raise ValueError('partial depth frame')
                yield np.frombuffer(buf,dtype='<u2').reshape(128,128)
            if proc.wait(): raise ValueError(str(p))
    else:
        import av
        with av.open(str(p)) as c:
            for f in c.decode(video=0):
                a=f.to_ndarray()
                if a.ndim!=2 or a.dtype!=np.uint16: raise ValueError('not gray16')
                yield a[np.ix_(*[np.minimum(((np.arange(128)+.5)*n/128).astype(int),n-1) for n in a.shape])]
def build(manifest,out):
    rows=list(csv.DictReader(open(manifest,encoding='utf-8-sig')))
    if not rows: raise ValueError('empty manifest')
    out.mkdir(parents=True,exist_ok=False)
    for split in ['train','val']: (out/split).mkdir()
    used=set()
    splits={}
    for i,r in enumerate(rows):
        split=r['split']
        if split not in ('train','val'): raise ValueError('set split=train or val on each selected row')
        src=P(r['json']).resolve(strict=True)
        data=json.loads(src.read_text())
        n=int(data['num_frames'])
        if n!=int(r['frames']) or n<=0 or src in used: raise ValueError(str(src))
        used.add(src)
        if not r['depth_root']: raise ValueError('missing depth_root')
        root=P(r['depth_root']).resolve(strict=True)/'depth'
        ep=int(r['episode'])
        offset=int(r['offset'])
        key=(root,ep)
        if splits.setdefault(key,split)!=split: raise ValueError('episode leakage')
        info=json.loads((root/'depth_info.json').read_text())
        if info.get('unit')!='mm' or info.get('pix_fmt')!='gray16le' or offset<0: raise ValueError('depth format/offset')
        cams=info['episodes'][str(ep)]
        dst=out/split/f'{i:06d}'
        cache=np.lib.format.open_memmap(dst.with_suffix('.npy'),mode='w+',dtype=np.uint16,shape=(n,2,128,128))
        for j,cam in enumerate(['front','wrist']):
            meta=cams[cam]
            if not meta['ok'] or offset+n>int(meta['frames']): raise ValueError((src,cam,meta))
            count=valid=blank=0
            for k,a in enumerate(frames(root/cam/f'episode_{ep:06d}.mkv')):
                count+=1
                if offset<=k<offset+n:
                    cache[k-offset,j]=a
                    v=np.count_nonzero((a>0)&(a<2000))
                    valid+=v
                    blank+=int(v==0)
            if count!=int(meta['frames']) or not valid: raise ValueError((src,cam,count,valid))
            print(i,cam,'valid fraction',round(valid/(n*16384),4),'blank frames',blank,'/',n,flush=True)
        cache.flush()
        del cache
        dst.with_suffix('.json').symlink_to(src)
    if not any((out/'train').glob('*.json')): raise ValueError('no train rows')
    shutil.copyfile(manifest,out/'mapping.csv')
    (out/'READY').write_text(str(len(rows)))
if __name__=='__main__': build(sys.argv[1],P(sys.argv[2]).resolve())
