"""不需要模型。用同一份本机执行器分别跑原生夹具和补充方案，保留独立验证集。"""
import json
import statistics
import sys
import tempfile
from pathlib import Path
from time import perf_counter_ns
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from skillevo import discovery
from skillevo.agents import Client,MeteredText
from skillevo.core import sha
from test_discovery import setup_skill,query,write,local,GROUP,A,GOAL


def render(data,context):
    return MeteredText(data,0,0)


def evaluate(c,q,conditions,key,kind,mode):
    """宿主已能排版的输入单独测。宽度和内容完整性为可执行验收。"""
    text=key+' | 手机 | 数量'
    width=9
    expected=kind in ('required','optional')
    supported=kind!='denied'
    covered=kind=='covered'
    data=text.replace(' | ','\n') if covered else text
    q=dict(q,task=key,native=dict(q['native'],status='satisfied' if covered else 'gap'))
    if kind=='unrelated':
        q.update(goal='核对手机总数')
    if not supported:
        q.update(bindings=[dict(q['bindings'][0],permitted=False)])
    start=perf_counter_ns()
    baseline=c.invoke('grid',key,A,data,render)
    out=baseline['output']
    calls=prompts=questions=0
    if mode=='calibrate':
        # 校准仅针对离线本地函数，不执行从说明中获取的代码。
        result=local(out)
        out=result.text
        calls=1
        prompts=questions=int(kind=='optional')
    if mode=='assist':
        check=c.request('discover',q)
        if check['ready'] or check['offers']:
            check=c.request('discover',q,apply=True,digest=check['digest'])
        prompts=check['prompts']
        questions=check['questions']
        if check['offers']:
            write(c,'respond',task=key,answers={GROUP:kind!='declined'})
        if check['ready'] or (check['offers'] and kind!='declined'):
            r=c.dispatch(q,GROUP,out,{('grid','compact'):local})
            assert r['tokens']==0
            out=r['output']
            calls+=int(r['executed'])
        if kind=='declined':
            assert not c.request('discover',dict(q,phase='during'))['offers']
    elapsed=perf_counter_ns()-start
    assert baseline['tokens']==0
    readable=(max(map(len,out.splitlines()))<=width and out.splitlines()==text.split(' | '))
    passed=readable if expected or covered else (out==data and not calls)
    missed=int(expected and not readable)
    return dict(task=sha(key),conditions=conditions,passed=passed,missed=missed,
                wasted=int(calls and (not expected or not readable)),
                false_offers=int(prompts and kind not in ('optional','declined')),
                prompts=prompts,questions=questions,elapsed_ms=(elapsed+999999)//1000000,
                input_tokens=0,output_tokens=0),elapsed


def main(root):
    c=Client(root/'store','tester','offline')
    stamp=setup_skill(c,root/'fixture'/'SKILL.md')['stamp']
    results=[]
    comparisons=[]
    for j,kind in enumerate(('required','optional')):
        q=query(stamp,use=kind)
        request=dict(query=q,group=GROUP,authorized=True,cause='反复漏用')
        conditions=c.request('assess-feature',request)['conditions']
        pairs=[]
        for n in range(3):
            key=f'train{j}{n}'
            pairs.append({side:evaluate(c,q,conditions,key,kind,mode)[0]
                          for side,mode in [('before','native'),('after','calibrate')]})
        result=write(c,'assess-feature',**request,pairs=pairs)
        assert result['status']=='accepted'
        cases=[kind]*3+['covered','unrelated','denied']
        if kind=='optional':
            cases+=['declined']
        holdout=[]
        for n,scenario in enumerate(cases):
            key=f'hold{j}{n}'
            sides=[('before','native'),('after','assist')]
            # 交错执行，避免总把第一次运行成本算给某一侧。
            row=dict(kind=scenario)
            for name,mode in sides[::(-1 if n%2 else 1)]:
                r,ns=evaluate(c,q,conditions,key,scenario,mode)
                row[name]=dict(r,ns=ns)
            results.append(row)
            # 缺权、无关、已覆盖和拒绝是边界检查，不得算成独立的正向收益。
            if scenario==kind:
                holdout.append({side:{k:v for k,v in row[side].items() if k!='ns'}
                                for side in ('before','after')})
        approved=write(c,'assess-feature',**request,pairs=holdout)
        assert approved['status']=='accepted'
        comparisons.append(dict(use=kind,improved=approved['improved'],
                                decision=approved['comparison']['decision']))
    summary={}
    for side in ('before','after'):
        rows=[row[side] for row in results]
        counts={k:sum(x[k] for x in rows) for k in ('passed','missed','wasted','false_offers','prompts','questions')}
        counts.update(tasks=len(rows),elapsed_ms=round(sum(x['ns'] for x in rows)/1e6,3),tokens=0)
        summary[side]=counts
    assert summary['before']['missed']==6 and summary['after']['passed']==len(results)
    assert not summary['after']['wasted'] and not summary['after']['false_offers']
    assert summary['after']['prompts']==summary['after']['questions']==4
    assert all(x['before']['task']==x['after']['task'] and x['before']['conditions']==x['after']['conditions'] for x in results)
    # 原生满足、出现缺口分别计时。未被宿主选择的 99 个别名没有读取许可。
    for n in range(99):
        c.manuals['idle'+str(n)]=root/'unrelated'/str(n)/'SKILL.md'
    perf={}
    with patch.object(discovery,'parse',wraps=discovery.parse) as reads:
        for state,runs in [('satisfied',1000),('gap',100)]:
            payload=dict(q,native=dict(q['native'],status=state))
            values=[]
            for _ in range(runs):
                t=perf_counter_ns()
                r=c.request('discover',payload)
                values.append((perf_counter_ns()-t)/1e6)
                assert bool(r['offers'])==(state=='gap')
            perf[state]=dict(n=runs,median_ms=round(statistics.median(values),4),
                             p95_ms=round(sorted(values)[int(.95*runs)-1],4))
        assert not reads.called
    print(json.dumps(dict(offline=True,model_calls=0,calibration_tasks=6,observed=summary,
                          native_host_simulated=True,independent_checks=comparisons,full_parses_warm=reads.call_count,
                          lookup=perf,paired=[(x['kind'],int(x['before']['passed']),int(x['after']['passed']),
                          x['after']['questions']) for x in results]),ensure_ascii=False))


if __name__=='__main__':
    with tempfile.TemporaryDirectory() as d:
        main(Path(d).resolve())
