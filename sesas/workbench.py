"""只使用合成临时库的接入示例。真实接入须由宿主分别保管授权和验真能力。"""
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from .agents import Client,local_text
from .core import require,sha
from .evaluate import DEFAULT_BUDGET
from .signals import ARTICLE,EXCEPT,instruction,place


def demo():
    with TemporaryDirectory(prefix='sesas-example-') as folder:
        root=Path(folder).resolve()
        c=Client(root/'library','样例','简讯')
        actor='排版助手'
        ctx=dict(领域='写作',能力='排版',场景='公众号文章',来源='要求',层级='偏好',技能='无')
        def fixture(op,**p):
            # 只在这份虚构资料内模拟审阅。此函数不可暴露给工作智能体。
            data=dict(p,id=actor)
            q=c.request(op,data)
            return c.request(op,data,apply=True,digest=q['digest'])
        fixture('register',name='排版',kind='agent',platform='local',access='owned',
                author='初版',areas=[ARTICLE],mode='review',confirm=False)
        fixture('pref-grant',sources=['Codex','要求'],area=ARTICLE,directory=str(root))
        fixture('work-scope',mode='逐项审批',allow=[{'层级':['偏好']}],exclude=[],
                actions=['读取','学习','生成','测试','写入'],budget=DEFAULT_BUDGET)
        def run(task,text,capture=False,protected=False):
            return c.invoke(actor,task,ARTICLE,text,local_text,current=capture,
                            protected=protected,capture=capture,link=capture)
        def replay(n,kind,prompt):
            task='根任务'+str(n)
            before='**声明**\n合成说明'+str(n)+'\n\n正文'
            after=before if kind=='未落地' else '正文\n\n**声明**\n合成说明'+str(n)
            def event(name):
                return dict(cwd=str(root),session_id='示例',turn_id=task,
                            hook_event_name=name,prompt=prompt)
            start=perf_counter_ns()
            # B 只测兼容识别器输出，C 包含接入、存储与真实本机执行，两者分开计时。
            old=instruction(prompt,ARTICLE,subject='notice')
            parse_us=(perf_counter_ns()-start)/1000
            start=perf_counter_ns()
            delivery=c.task(actor,event('UserPromptSubmit'),root=task,artifact='刊物'+str(n),
                            stage='交付',version='终稿',context=ctx)
            require(delivery is not None,'当前任务未接通')
            actual=run(task,after,True)
            part=dict(object='声明块',direction='notice-last',claim='明说',
                      state='明确要求',cause=['缺失'])
            if kind=='改口':
                part.update(state='仅本次')
            brief=dict(before=sha(before),after=sha(after),items=[part],open=kind=='未落地')
            # 以下结构由合成接入方预先提供，不从命令行参数或智能体回复中提取。
            fact=dict(actor=actor,version='终稿',direction='notice-last',origin='用户',
                      state=part['state'],cause=['缺失'],conditions=kind!='缺图',protected=False,
                      exceptions=EXCEPT,effective=kind!='未落地')
            result={}
            if kind=='中断':
                delivery.event(event('Interrupt'))
            elif kind=='无新信息':
                delivery.report(None)
            else:
                delivery.report(brief)
                checked=delivery.verify(brief,receipt=actual['receipt'],
                               before=before,after=actual['output'],facts={'声明块':fact})
                result=checked.get('items',[{}])[0]
            delivery.event(event('Stop'))
            return dict(场景=kind,旧入口方向=bool(old),已核实学习=bool(result.get('rule')),
                        兼容识别微秒=round(parse_us,2),本地全程毫秒=round((perf_counter_ns()-start)/1e6,3))
        trace=[]
        for i,pair in enumerate((('改口','把声明放到最后'),('缺图','这里照选区的样子'),
                                 ('未落地','声明放在最后'),('中断','声明移到文末'),
                                 ('无新信息','下一份有多少页'),('确认方向','按刚才标记的顺序调整'),
                                 ('确认方向','换到选定的落款下面'),('确认方向','让前文连贯些，按选区处理'))):
            trace.append(replay(i,*pair))
        require([x['已核实学习'] for x in trace]==[False]*5+[True]*3,'交付核验与合成事实不符')
        stats=c.request('work-status',dict(id=actor))['stats']
        x='声明\n样例说明\n\n下一期活动'
        y='下一期活动\n\n声明\n样例说明'
        prior=run('未改版',x)['output']
        for control in (False,True):
            fixture('case',area=ARTICLE,family='例外' if control else '新正文',
                    flags=['强制披露'] if control else [],input=x,expect=dict(output=x if control else y))
        t0=perf_counter_ns()
        offers=fixture('pref-collect')['items']
        t1=perf_counter_ns()
        again=fixture('pref-collect')['items']
        t2=perf_counter_ns()
        require(len(offers)==1 and offers[0]['tasks']==3 and not again,'重复提示或学习计数错误')
        change=fixture('pref-decide',rule=offers[0]['rule'],state='采用')
        final=run('新稿件',x)['output']
        require(prior==x and final==y and run('受保护',x,protected=True)['output']==x,'新任务验收失败')
        fixture('pref-decide',rule=offers[0]['rule'],state='撤回')
        require(run('撤回后',x)['output']==x,'撤回未能恢复原行为')
        return dict(合成任务=trace,已绑定轮次=stats['bound'],停止未回传=stats['missing'],独立依据=offers[0]['tasks'],首次整理毫秒=round((t1-t0)/1e6,3),
                    无变化复查毫秒=round((t2-t1)/1e6,3),新增提醒=len(again),before=prior,after=final,
                    passed=change['test']['passed'],例外保持=True,撤回恢复=True,额外模型调用=0,
                    实际宿主用量=None,说明='仅本地确定性执行。当前智能体回传由样例模拟，未测试真实模型。')
