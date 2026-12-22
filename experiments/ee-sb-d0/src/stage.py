"""Copy selected source directories. Abort on incompatible source anchors."""
from pathlib import Path as P
import sys, shutil, ast
root,out=map(lambda x:P(x).resolve(),sys.argv[1:3])
if out.is_relative_to(root): raise ValueError('stage outside XR1')
out.mkdir(exist_ok=False,parents=True)
(out/'assets').mkdir()  # XR-1 writes its runtime config here.
for name in ['mibot','configs','tools','scripts']:
    shutil.copytree(root/name,out/name,ignore=shutil.ignore_patterns('__pycache__','.git','*.ckpt','*.pt','*.log','.venv*','*.safetensors'))
for name in ['pyproject.toml','.project-root']:
    if (root/name).is_file(): shutil.copyfile(root/name,out/name)
def patch(rel, changes):
    p=out/'mibot'/rel
    code=p.read_text()
    for old,new in changes:
        if code.count(old)!=1: raise ValueError(f'{rel}: incompatible anchor {old}')
        code=code.replace(old,new)
    ast.parse(code)
    p.write_text(code)
collate=(out/'mibot/data/collate/custom_collate.py').read_text()
if 'default_collate(payloads)' not in collate: raise ValueError('check collate')
shutil.copyfile(P(__file__).with_name('d0_input.py'),out/'mibot/d0_input.py')
patch('data/datasets/json_dataset.py',[
('        traj = self._read_json(sample["file"])','        from mibot.d0_input import read_depth\n        traj = self._read_json(sample["file"])'),
('            "state": torch.from_numpy(state),','            "state": torch.from_numpy(state),\n            "depth": torch.from_numpy(read_depth(sample["file"], frame)),')])
ctor='            self.state_projector = Projector(self.state_shape[-1], 1024, num_layers=2)'
patch('models/VLA/xr1.py',[
(ctor,ctor+"""
            self.depth_encoder = nn.Sequential(
                nn.Conv2d(4,32,3,2,1),nn.SiLU(),
                nn.Conv2d(32,64,3,2,1),nn.SiLU(),
                nn.Conv2d(64,128,3,2,1),nn.SiLU(),
                nn.Conv2d(128,128,3,2,1),nn.SiLU(),
                nn.AdaptiveAvgPool2d((4,4)),nn.Flatten(),nn.Linear(2048,1024))
            nn.init.zeros_(self.depth_encoder[-1].weight)
            nn.init.zeros_(self.depth_encoder[-1].bias)"""),
('        state = batch.pop("state")','        state = batch.pop("state")\n        depth = batch.pop("depth")'),
('        state_embed = self.state_projector(state)', '''        state_embed = self.state_projector(state)
        if depth.shape != (state_embed.shape[0],4,128,128):
            raise ValueError(depth.shape)
        d = self.depth_encoder(depth.to(self.depth_encoder[0].weight)).unsqueeze(1)
        available = depth[:,2:].flatten(1).any(dim=1).view(-1,1,1)
        state_embed = state_embed + d.to(state_embed) * available.to(state_embed)''')])
patch('models/runner/base_runner.py',[
('            if info.missing_keys or info.unexpected_keys:', '''            allowed = {"model.depth_encoder."+k for k in self.model.depth_encoder.state_dict()}
            if (info.missing_keys and set(info.missing_keys)!=allowed) or info.unexpected_keys:'''),
('        statistics = getattr(self.model, "parameter_statistics", None)', '''        self.model.vlm.requires_grad_(False)
        self.model.depth_encoder.requires_grad_(True)
        if not any(p.requires_grad for p in self.model.dit.parameters()):
            raise RuntimeError("DiT frozen unexpectedly")
        def report_depth_grad(g):
            if self.global_step < 3 and self.global_rank == 0:
                print(f"D0 gradient {self.global_step} {float(g.detach().float().norm())}",flush=True)
            return g
        self.model.depth_encoder[-1].weight.register_hook(report_depth_grad)
        statistics = getattr(self.model, "parameter_statistics", None)''')])
print('D0 staged',out)
