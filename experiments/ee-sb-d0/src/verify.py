"""CPU file/shape check only. This is not a full inference pass."""
import sys, torch
obj=torch.load(sys.argv[1],map_location='cpu',weights_only=False,mmap=True)
state=obj.get('module') or obj.get('state_dict')
if not state: raise ValueError('no model state')
for i,shape in [(0,(32,4,3,3)),(2,(64,32,3,3)),(4,(128,64,3,3)),(6,(128,128,3,3)),(10,(1024,2048))]:
    for suffix,expected in [('weight',shape),('bias',(shape[0],))]:
        key=f'model.depth_encoder.{i}.{suffix}'
        v=state[key]
        if tuple(v.shape)!=expected or not torch.isfinite(v.float()).all(): raise ValueError(key)
        if i==10 and suffix=='weight' and not v.count_nonzero(): raise ValueError('zero depth projection after training')
print('D0 checkpoint readable, depth shapes/values OK')
