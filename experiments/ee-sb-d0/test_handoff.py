"""No accelerator or real training. Exercise the launcher against a stub."""
import os, subprocess, tempfile, sys
from pathlib import Path

here=Path(__file__).resolve().parent
for fail in ('smoke','train','neither'):
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        for name in ('work/mibot/d0_input.py','cache/READY'):
            path=root/name
            path.parent.mkdir(parents=True,exist_ok=True)
            path.touch()
        (root/'run.sh').write_text('echo "$1" >> called\n[[ "$1" != "$FAIL" ]]\n')
        env=dict(os.environ,D0_WORK=tmp,ASCEND_RT_VISIBLE_DEVICES='0',FAIL=fail)
        def invoke():
            return subprocess.run(['bash',str(here/'auto_train.sh')],env=env,capture_output=True,text=True)
        result=invoke()
        assert (result.returncode==0)==(fail=='neither'),result
        assert invoke().returncode!=0
        expected=['smoke'] if fail=='smoke' else ['smoke','train']
        assert (root/'called').read_text().splitlines()==expected
        report=subprocess.check_output([sys.executable,str(here/'d0_status.py'),tmp],text=True)
        assert ('TRAINING COMPLETED' in report)==(fail=='neither'),report
        assert ('[FAILED]' in report)==(fail!='neither'),report
print('PASS mock launch, failure propagation, duplicate prevention, log inspection')
