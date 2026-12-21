"""Show evidence from a single Atlas workspace, without starting any job."""
from pathlib import Path
import argparse
import re
from datetime import datetime

def inspect(root):
    if not root.is_dir():
        raise SystemExit(f'No workspace: {root}')
    print('Workspace',root.resolve(),'Local clock',datetime.now().isoformat(timespec='seconds'))
    groups=['auto_train_*.log','smoke-*/train.log','train-*/train.log']
    for pattern in groups:
        logs=sorted(root.glob(pattern),key=lambda p:p.stat().st_mtime,reverse=True)
        print(pattern,'count',len(logs))
        for path in logs[:3]:
            st=path.stat()
            print(path,datetime.fromtimestamp(st.st_mtime).isoformat(timespec='seconds'),st.st_size,'bytes')
            with path.open('rb') as f:
                head=f.read(4096)
                f.seek(max(4096,st.st_size-131072))
                tail=f.read()
            lines=(head+b'\n'+tail).decode(errors='replace').splitlines()
            markers=('Devices:', 'Batch:', 'Steps:', 'Save interval:', 'Warmup:', '[1/3]', '[2/3]', '[3/3]', 'Run /','TRAINING COMPLETED','[FAILED]', 'checkpoint /','D0 gradient')
            for line in lines:
                if line.startswith(markers):
                    print(' ',line[:240])
            for line in [x for x in lines if re.search(r'(?<!\[)\d+/\d+|max_steps.*reached|Traceback|Error:|out of memory|loss[=:]',x,re.I)][-3:]:
                print(' ',line[:240])
    print('smoke.ok exists:',(root/'smoke.ok').is_file())
    print('Log snapshot only. Check live processes and compare two snapshots before inferring progress.')

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('workspace',type=Path)
    inspect(p.parse_args().workspace)
