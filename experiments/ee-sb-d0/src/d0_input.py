from pathlib import Path
import numpy as np
from functools import lru_cache

@lru_cache(maxsize=16)
def _read(path):
    return np.load(path,mmap_mode='r',allow_pickle=False)

def read_depth(path, frame):
    a=_read(Path(path).with_suffix('.npy'))[int(frame)]
    valid=(a>0)&(a<2000)
    return np.concatenate([np.where(valid,a,0).astype('float32')/2000.,valid.astype('float32')],axis=0)
