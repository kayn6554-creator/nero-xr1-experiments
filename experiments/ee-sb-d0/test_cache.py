import csv,json,subprocess,tempfile
from pathlib import Path as P
import numpy as np
from cache import build
from d0_input import read_depth
with tempfile.TemporaryDirectory() as td:
    t=P(td)
    meta={}
    for j,cam in enumerate(['front','wrist']):
        p=t/'depth'/cam
        p.mkdir(parents=True)
        a=np.zeros((3,128,128),dtype='<u2')
        a[1]=500+500*j
        a[2]=1400
        a[:,0,0]=0
        subprocess.run(['ffmpeg','-v','error','-f','rawvideo','-pix_fmt','gray16le','-s','128x128','-i','-','-c:v','ffv1',str(p/'episode_000003.mkv')],input=a.tobytes(),check=True)
        meta[cam]=dict(ok=True,frames=3)
    (t/'depth/depth_info.json').write_text(json.dumps(dict(unit='mm',pix_fmt='gray16le',episodes={'3':meta})))
    def make(name,split,offset=1):
        src=t/(name+'.json')
        src.write_text('{"num_frames":2}')
        return [src,2,t,3,offset,split]
    def test(rows,folder):
        with open(t/'map.csv','w',newline='') as f:
            w=csv.writer(f)
            w.writerow('json frames depth_root episode offset split'.split())
            w.writerows(rows)
        build(t/'map.csv',t/folder)
    r=make('one','train')
    test([r],'ok')
    y=read_depth(t/'ok/train/000000.json',0)
    assert y.shape==(4,128,128) and y.dtype==np.float32
    np.testing.assert_allclose(y[:,1,1],[.25,.5,1,1])
    assert not y[:,0,0].any()
    for rows,folder in [([r,make('two','val')],'leak'),([make('short','train',2)],'short')]:
        try: test(rows,folder)
        except ValueError: pass
        else: raise AssertionError(folder)
        assert not (t/folder/'READY').exists()
print('PASS')
