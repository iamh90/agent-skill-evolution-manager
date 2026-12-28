"""可重复的规范对照。真实文件和执行计时，任务、用户、返工代理指标均为合成。"""
from contextlib import contextmanager
import json
from pathlib import Path
import sys
from time import perf_counter_ns

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from test_standards import A,B,Standards,PLAN,Source,Library,call,write


@contextmanager
def sample():
    s=Standards()
    s.setUp()
    try:
        yield s
    finally:
        s.doCleanups()


def timed(fn):
    start=perf_counter_ns()
    result=fn()
    return result,round((perf_counter_ns()-start)/1e6,3)


def tasks(s):
    # 只计算本机可判定的目标输出。失败重做一次为模拟值，不声称用户实际提出过返工。
    passed=[]
    for i in range(10):
        text=f'第{i}份\n详情'
        for area,expected in ((A,text.splitlines()[0]),(B,text)):
            value=call(s.c,task=area['scene']+str(i),a=area,capture=False,payload=text)
            passed.append(value['output']==expected)
    return dict(total=len(passed),passed=sum(passed),missed=passed.count(False),sim_rework=passed.count(False))


def review(s):
    q=s.c.request('norm-lookup',dict(scene='交付',query='验收'))
    alternate=s.c.request('norm-lookup',dict(scene='交付',query='验收',flags=['仅讨论方案时']))
    other=s.c.request('norm-lookup',dict(scene='交付',query='保留表头'))
    locked=s.c.request('norm-lookup',dict(scene='交付',query='禁止付款'))
    checks=[bool(q['items']),not alternate['items'],bool(other['items']),
            bool(locked['items']) and locked['items'][0]['protected']]
    return dict(total=len(checks),passed=sum(checks),missed=checks.count(False),
                returned=sum(len(row['text'].encode()) for row in q['items']),copies=len(q['items']))


def cache(s):
    sources={}
    for n in range(8):
        p=s.root/f'示例{n}.md'
        p.write_bytes((''.join(f'- 条目{i}按场景处理。\n' for i in range(96))+'- 开发后验收。').encode())
        sources[str(n)]=Source(p,scene='交付' if n==0 else '其他')
    lib=Library('甲','项目',sources)
    def queries(reset):
        total=0
        lib.cache.clear()
        for _ in range(50):
            if reset:
                lib.cache.clear()
            data=lib.lookup('交付',query='验收')
            assert len(data['items'])==1 and data['items'][0]['file']=='0'
            total+=data['reads']
        return total
    cold,ms=timed(lambda:queries(True))
    warm,ms2=timed(lambda:queries(False))
    assert (cold,warm)==(50,1)
    return dict(queries=50,files=8,matched=1,uncached_reads=cold,cached_reads=warm,
                uncached_ms=ms,cached_ms=ms2)


def run():
    if not __debug__:
        raise RuntimeError('需开启断言')
    with sample() as s:
        p=s.proposal()
        before,a=timed(lambda:tasks(s))
        _,organize=timed(lambda:write(s.c,'norm-organize'))
        change,adopt=timed(lambda:write(s.c,'norm-adopt',**p))
        after,b=timed(lambda:tasks(s))
        assert before['passed']==10 and after['passed']==20
        assert not change['test']['comparison']['verified']
        new=dict(before=before,after=after,before_ms=a,after_ms=b,organize_ms=organize,
                 adopt_ms=adopt,with_change_ms=round(b+organize+adopt,3))
    with sample() as s:
        s.existing()
        before,a=timed(lambda:review(s))
        _,organize=timed(lambda:write(s.c,'norm-organize'))
        change,compact=timed(lambda:write(s.c,'norm-compact',**PLAN))
        after,b=timed(lambda:review(s))
        assert before['passed']==after['passed']==4 and before['copies']==2 and after['copies']==1
        existing=dict(before=before,after=after,before_ms=a,after_ms=b,organize_ms=organize,
                      compact_ms=compact,with_change_ms=round(b+organize+compact,3),
                      sizes=[change['impact'][side]['context_bytes'] for side in ('before','after')])
        lookup=cache(s)
    return dict(new=new,existing=existing,lookup=lookup,model_calls=0,host_tokens=None,real_rework=None)


if __name__=='__main__':
    print(json.dumps(run(),ensure_ascii=False,indent=2))
