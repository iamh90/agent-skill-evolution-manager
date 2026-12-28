"""在临时目录测量实际本机调用、修改记录和文本比较。无网络请求。"""
from pathlib import Path
from statistics import median
import sys
import tempfile
from time import perf_counter_ns

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sesas.agents import Client,local_text
from sesas.core import pack,sha
from test_agents import enroll,call,case,write,A


def timed(rows,f,*args,**kwargs):
    start=perf_counter_ns()
    result=f(*args,**kwargs)
    rows.append((perf_counter_ns()-start)/1000000)
    return result


def stats(data):
    return dict(n=len(data),p50_ms=round(median(data),4),
                p95_ms=round(sorted(data)[(len(data)*95-1)//100],4),sum_ms=round(sum(data),3))


def run():
    if not __debug__:
        raise RuntimeError('需启用断言')
    with tempfile.TemporaryDirectory(prefix='后续任务对照 ') as tmp:
        c=Client(Path(tmp).resolve()/'vault','甲','项目')
        enroll(c)
        data=dict(authorized=True,author='用户',saved=True,comparable=True,provenance='用户修订记录',
                  before='\n'.join(['标题','乙']*64),after='\n'.join(['乙','标题']*64))
        elapsed=[]
        for _ in range(300):
            assert timed(elapsed,c.request,'edits',data)['changed']
        print(pack(dict(repeated_lines=128,diff=stats(elapsed))))
        lookup=[]
        for n in (0,10000):
            if n:
                with c.vault.open(write=True) as db:
                    for k in range(n):
                        db.put('revision',sha(k),dict(token=sha(['other',k]),id='其他',date='2025-01-01'))
            info=call(c,task='工作'+str(n),payload='短句',change=dict(authorized=True,cause='缺失',
                      before='短句\n描述',request='只保留首行',artifact='一号'+str(n)))
            query=dict(authorized=True,revision=info['change']['revision'],viewed=True,progressed=True)
            previews=[]
            for _ in range(60):
                assert timed(previews,c.request,'reaction',query)['learning']['status']=='unconfirmed'
            lookup.append(stats(previews))
            print(pack(dict(unrelated=n,preview=lookup[-1])))
        # 预览按索引定位。大库不应逐条扫描。
        assert lookup[1]['p95_ms']<max(50,5*lookup[0]['p95_ms'])
        record=[]
        for k in range(3):
            result=timed(record,call,c,task='建议'+str(k),payload='首行',change=dict(authorized=True,
                         before='首行\n细节',request='只保留第一行',artifact='独立'+str(k),
                         cause='缺失',**{'except':['保留原文']}))
            outcome=write(c,'reaction',authorized=True,revision=result['change']['revision'],
                          message='同场景也沿用这个做法',effective=True)
        p=outcome['learning']
        assert p['tasks']==3 and p['status']=='candidate'
        case(c)
        case(c,family='保留',expect=dict(output='甲\n乙'),flags=['保留原文'])
        def batch():
            ms=[]
            count=cost=0
            for k in range(100):
                text='完成'+str(k)+'\n明细内容'
                keep=k%4==3
                info=timed(ms,c.invoke,'writer','后续'+str(k),A,text,local_text,
                           flags=['保留原文'] if keep else [])
                count+=info['output']==(text if keep else text.splitlines()[0])
                cost+=info['tokens']
            return dict(**stats(ms),passed=count,rework=100-count,tokens=cost)
        original=batch()
        write(c,'enable',id='writer',rule=p['rule'])
        adapted=batch()
        assert original['passed']==25 and adapted['passed']==100 and not adapted['tokens']
        assert adapted['p95_ms']<max(50,5*original['p95_ms'])
        print(pack(dict(capture_and_revise=stats(record),before=original,after=adapted,
                        corrections='合成任务按一次未达标模拟一次返工',model_calls=0)))


if __name__=='__main__':
    run()
