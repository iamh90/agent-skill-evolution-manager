"""隔离合成基准，只报告数据，不依据当前机器速度判断行为是否正确。"""
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter,process_time
from statistics import median
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from test_agents import Client,A,call,case,enroll,learn,write
from skillevo.agent_versions import register
from skillevo.core import sha,pack
def stats(xs):
    return dict(p50_ms=round(median(xs)*1000,2),p95_ms=round(sorted(xs)[int(len(xs)*.95)-1]*1000,2))
def measure(count,lookups,calls):
    with TemporaryDirectory(prefix='本地性能 ') as tmp:
        root=Path(tmp).resolve()
        c=Client(root/'vault','甲','测试')
        enroll(c)
        r=learn(c)
        case(c)
        write(c,'enable',id='writer',rule=r)
        with c.vault.open(write=True) as db:
            for i in range(1,100):
                register(db,dict(id='agent'+str(i),name='worker',kind='agent',platform='local',access='owned',areas=[A],mode='review',confirm=False,author='v1'))
            for i in range(count):
                db.put('audit',f'mock{i:06}',dict(action='finish',target='writer',digest=sha(['audit',i])))
        assert len(c.request('list')['items'])==100
        before=c.vault.file.read_bytes()
        xs=[]
        cpu=process_time()
        t0=perf_counter()
        for i in range(lookups):
            t=perf_counter()
            n=i%100
            p=c.request('plan',dict(id='agent'+str(n) if n else 'writer',area=A))
            xs.append(perf_counter()-t)
            assert p['policy']['format']==('plain' if n else 'brief')
        total=perf_counter()-t0
        used=process_time()-cpu
        assert c.vault.file.read_bytes()==before
        print(pack(dict(targets=100,old_audit=count,lookups=len(xs),wall_s=round(total,3),cpu_s=round(used,3),db_bytes=len(before),unchanged=True,**stats(xs))))
        ys=[]
        for k in range(calls):
            t=perf_counter()
            result=call(c,task='taskA'+str(k))
            ys.append(perf_counter()-t)
            assert result['output']=='甲' and result.get('receipt')
        print(pack(dict(calls=len(ys),growth=c.vault.file.stat().st_size-len(before),**stats(ys))))
        assert len(c.request('audit')['items'])==count+calls+5

if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('请启用断言')
    measure(5000,1000,60)
    measure(100000,200,30)
