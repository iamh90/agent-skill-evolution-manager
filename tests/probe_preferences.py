"""只用隔离合成题。复测开销和可观察行为。无需安装钩子或加载真实宿主。"""
import json
from pathlib import Path
from statistics import median
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sesas.agents import Client,local_text
from sesas.dialogue import receive
from sesas.preferences import demo
from sesas.signals import ARTICLE as A
from test_agents import enroll,write,case
from test_study import suite,model_run


def bench(fn,n=10):
    values=[]
    for _ in range(n):
        start=perf_counter_ns()
        result=fn()
        values.append((perf_counter_ns()-start)/1e6)
    return dict(samples=n,median_ms=round(median(values),3),max_ms=round(max(values),3)),result


def probe(path):
    c=Client(path/'data','样例','模拟')
    enroll(c,areas=[A])
    def deliver():
        return c.invoke('writer','新文章',A,'声明：示例\n正文',local_text)
    event=dict(hook_event_name='UserPromptSubmit',turn_id='模拟',session_id='未绑定',
               cwd=str(path),prompt='请帮我写一篇公众号文章')
    def paired():
        hint=receive(c,'writer',event)
        return (deliver(),bool(hint))
    base,original=bench(deliver)
    off,_=bench(paired)
    write(c,'pref-grant',id='writer',area=A,directory=str(path),sources=['批注','Codex'])
    on,empty=bench(paired)
    # 单独看本机启动新进程和读取匿名事件的耗时，不假定真实宿主调用次数。
    import subprocess
    def cold():
        return json.loads(subprocess.run([sys.executable,'-S','-B','-X','utf8',str(Path(__file__).resolve().parents[1]/'run.py'),'pref-hook',
                  '--user','样例','--project','模拟','--home',str(path/'data'),'--id','writer'],
                  input=json.dumps(event).encode(),capture_output=True,timeout=15,check=True,
                  cwd=path).stdout)
    cold_time,initial=bench(cold,5)
    assert not initial
    assert not empty[1] and empty[0]['output']==original['output']
    for n in range(3):
        key='输入'+str(n)
        after=key+'\n声明：草稿'
        rec=c.invoke('writer',key,A,after,local_text,capture=True,link=True)
        write(c,'pref-signal',id='writer',source='批注',receipt=rec['receipt'],before='声明：草稿\n'+key,
              after=after,text='正文写完再加免责声明',author='用户',history=False,artifact=key,
              cause='缺失',verified=True,comparable=True)
    for flags in ([],['强制披露']):
        case(c,area=A,input='声明：其他\n试题',expect={'output':'声明：其他\n试题' if flags else '试题\n声明：其他'},
             family='保护' if flags else '迁移',flags=flags)
    collect=lambda:write(c,'pref-collect',id='writer')
    first,offer=bench(collect,1)
    repeated,replay=bench(collect)
    assert len(offer['items'])==1 and not replay['items']
    rid=offer['items'][0]['rule']
    adoption,_=bench(lambda:write(c,'pref-decide',id='writer',state='采用',rule=rid),1)
    after,result=bench(deliver)
    cold_after,cold_result=bench(cold,5)
    assert '末尾' in cold_result['hookSpecificOutput']['additionalContext']
    session,hint=bench(paired)
    assert hint[1] and hint[0]['output']==result['output']=='正文\n声明：示例'
    compare,report=bench(lambda:c.request('study-compare',suite()),1)
    assert report['transferable']
    p=model_run()
    setup,approval=bench(lambda:write(c,'study-save-model',**p),1)
    run=dict(id='writer',document=p['document'],check=approval['check'],controls_valid=True,regressed=False)
    switch,saved=bench(lambda:c.request('study-route',dict(run,environment=p['environment'])))
    unknown,paused=bench(lambda:c.request('study-route',dict(run,environment={})))
    assert saved['remove'] and not paused['remove']
    disabled=Client(path/'disabled','同场景','模拟')
    enroll(disabled,areas=[A])
    for n in range(12):
        assert disabled.request('pref-signal',dict(id='writer'))['status']=='off'
    assert not disabled.request('pref-list',dict(id='writer'))['items']
    return dict(silent=demo(),groups=report['groups'],local_ms=dict(plain=base,hook_disabled=off,
                hook_enabled=on,cold=cold_time,cold_approved=cold_after,collect=first,recheck=repeated,adopt=adoption,applied=after,
                with_context=session,comparison=compare,model_check=setup,switch=switch,unknown=unknown),
                correction_before=int(original['output'].endswith('正文')),correction_after=int(result['output'].endswith('正文')),
                model_calls=0,input_tokens=0,output_tokens=0,live=None)


if __name__=='__main__':
    if not __debug__:
        raise SystemExit('需要启用断言')
    with TemporaryDirectory() as tmp:
        print(json.dumps(probe(Path(tmp).resolve()),ensure_ascii=False,indent=2))
