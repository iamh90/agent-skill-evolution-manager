"""同一环境下比较已核对的原发行程序与v0.9.0 发行程序。只处理虚构任务。"""
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from probe_agent_previous import PACKAGES

CHECK=r"""
from pathlib import Path
import json,sys,time
sys.path.insert(0,str(Path.cwd()))
from sesas.signals import place,ARTICLE,instruction
rows=json.load(sys.stdin)
def run():
    return [place(before,'notice-last')==after for before,after in rows]
result=run()
t=time.perf_counter_ns()
for i in range(100):
    assert result==run()
elapsed=(time.perf_counter_ns()-t)/1e6
print(json.dumps(dict(changed=sum(result[:3]),control=sum(result[3:]),
                      elapsed_ms=round(elapsed,3),iterations=100,total=len(rows),
                      extra_calls=0,host_tokens=None)))
"""


def probe():
    name,expected=PACKAGES['v0.8.0']
    raw=(ROOT.parent/name).read_bytes()
    if hashlib.sha256(raw).hexdigest()!=expected or not __debug__:
        raise RuntimeError('原包不匹配或断言关闭')
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp).resolve()
        old=root/'prior'
        with zipfile.ZipFile(io.BytesIO(raw)) as files:
            for member in files.namelist():
                if member.startswith(ROOT.name+'/sesas/') and member.endswith('.py'):
                    out=old/'sesas'/Path(member).name
                    out.parent.mkdir(parents=True,exist_ok=True)
                    out.write_bytes(files.read(member))
        sample=[('声明：日期为预估\n春季展览','春季展览\n声明：日期为预估')]
        for title in ('**免责声明**','声明'):
            sample.append((title+'\n日期为预估\n\n春季展览','春季展览\n\n'+title+'\n日期为预估'))
        sample.extend((s,s) for s in ('正文\n声明：无变化','普通正文\n下一节',
                      '声明：甲\n正文\n声明：乙','声明：样例\n强制披露','合同\n声明：甲\n正文'))
        for i,path in enumerate((old,ROOT)):
            home=root/str(i)
            home.mkdir()
            env={k:os.environ[k] for k in ('PATH','SystemRoot','WINDIR') if k in os.environ}
            env.update(HOME=str(home),USERPROFILE=str(home),CODEX_HOME=str(home/'codex'),
                       TEMP=str(home),TMP=str(home))
            data=json.loads(subprocess.check_output([sys.executable,'-I','-B','-X','utf8','-c',CHECK],
                       input=json.dumps(sample).encode(),cwd=path,timeout=30,env=env))
            print(('v0.8.0','v0.9.0')[i],data)
            assert data['control']==5 and data['changed']==(1 if i==0 else 3)



def paired():
    """同一执行器、授权主体和任务，分别使用兼容路径和接入方提供的结构化方向。"""
    from time import perf_counter_ns
    from sesas.agents import Client,local_text
    from sesas.core import sha
    from sesas.dialogue import receive
    from sesas.signals import ARTICLE as A,EXCEPT
    from sesas.evaluate import DEFAULT_BUDGET
    from sesas.working import begin,report,verify
    from test_agents import write,enroll
    scenarios=[('临时改变','声明放到最后'),('未见选区','这里移到指定位置'),
               ('未交付','声明放到最后'),('取消','声明移到后面'),('无变化','有几段'),
               ('方向一','按图中的标记调整'),('方向二','这块跟着落款走'),('方向三','换到圈定的位置')]
    for arm in ('legacy','shadow','working','delivery'):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder).resolve()
            c=Client(root/'state','甲','刊物')
            enroll(c,areas=[A],share=False,receive=False)
            write(c,'pref-grant',id='writer',directory=str(root),area=A,sources=['Codex','要求'])
            if arm!='legacy':
                write(c,'work-scope',id='writer',mode='仅观察' if arm=='shadow' else '逐项审批',
                      allow=[{'场景':[A['scene']]}],exclude=[],actions=['读取','学习','生成','测试','写入'],
                      budget=DEFAULT_BUDGET)
            times=[]
            totals=[]
            for i,(kind,phrase) in enumerate(scenarios):
                token='稿'+str(i)
                before='声明：占位'+token+'\n活动改期'
                after=before if i in (2,4) else '活动改期\n声明：占位'+token
                event=dict(session_id='本次',turn_id=token,cwd=str(root))
                ctx=dict(领域='写作',能力='排版',场景='公众号文章',层级='偏好',技能='无',来源='要求')
                start=perf_counter_ns()
                prompt=dict(event,hook_event_name='UserPromptSubmit',prompt='公众号文章，'+phrase)
                if arm=='delivery':
                    delivery=c.task('writer',prompt,root=token,artifact=token,stage='交付',version=token,context=ctx)
                    assert delivery.before_use(flags=['明确要求'])['hints']==[]
                    ticket=delivery.ticket
                else:
                    if arm!='legacy':
                        ticket=begin(c,'writer',session='本次',turn=token,root=token,artifact=token,
                                     stage='交付',version=token,context=ctx)
                    assert receive(c,'writer',prompt)=={}
                result=c.invoke('writer',token,A,after,local_text,capture=True,link=True,current=True)
                assert result['output']==after
                trusted=dict(session_id='本次',turn_id=token,before=before,text='',author='用户',
                             cause='缺失',verified=i not in (1,2,3,4),history=False,temporary=i==0,
                             comparable=True,artifact=token,receipt=result['receipt'])
                if i==3:
                    receive(c,'writer',dict(event,hook_event_name='Interrupt'))
                elif arm in ('working','delivery') and i!=4:
                    state='仅本次' if i==0 else '明确要求'
                    obj=dict(object='段落',direction='notice-last',claim='明说',state=state,cause=['缺失'])
                    b=dict(before=sha(before),after=sha(after),items=[obj],open=i==2)
                    fact=dict(actor='writer',version=token,state=state,cause=['缺失'],origin='用户',
                              conditions=i!=1,protected=False,effective=trusted['verified'],
                              exceptions=EXCEPT,direction='notice-last')
                    report(c,ticket,b)
                    verify(c,ticket,b,receipt=result['receipt'],version=token,before=before,
                           after=after,facts={'段落':fact})
                elif arm in ('working','delivery'):
                    report(c,ticket,None)
                stop=dict(event,hook_event_name='Stop',last_assistant_message=after)
                if arm=='delivery':
                    audit=delivery.audit(receipt=result['receipt'],before=before,after=after,flags=['明确要求'])
                    assert audit['verified']==(i!=3) and audit['effect'] is None
                    assert delivery.event(stop)=={}
                else:
                    assert receive(c,'writer',stop,verified=trusted if arm=='legacy' else None)=={}
                times.append(round((perf_counter_ns()-start)/1e6,2))
                totals.append(sum(x['tasks'] for x in c.request('pref-list',dict(id='writer'))['items']))
            print(arm,dict(total_ms=round(sum(times),2),elapsed=times,evidence=totals))
            assert totals[:5]==[0]*5
            if arm in ('working','delivery'):
                assert totals[5:]==[1,2,3]
            if arm=='shadow':
                assert not any(totals)
                with c.vault.open() as db:
                    assert not list(db.rows('work_note'))
                    assert not list(db.rows('pref_turn'))


if __name__=='__main__':
    probe()
    paired()
