"""本地适配器。认证、工具权限与外部副作用始终由可信宿主控制。"""
from contextlib import closing
from dataclasses import dataclass
from time import perf_counter_ns
from sqlite3 import Error as DatabaseError
from .core import Block, Store, require, trusted, sha, uid
from .agent_policy import note, validate_output, transform
from .coordination import shared_match, use, PRIVATE
from .release import check_live, instance


class SkillSource:
    """只读桥接原有、已授权且已启用的共享方法。每次调用检查来源。"""
    def __init__(self, home, instance_id, project=None):
        self.home=trusted(home)
        self.instance=instance_id
        self.project=str(trusted(project)) if project else ''

    def read(self,rid,a):
        with closing(Store(self.home,True)) as s:
            t=instance(s,self.instance)
            require((t['info'].get('project') or '')==self.project,'Skill 所属项目不匹配',3)
            check_live(s,t,record=False)
            match=dict(a,project='',scope='domain')
            require(shared_match(s,self.instance,match),'Skill 未开启同领域引用',3)
            from .coordination import job
            m=job(s,'method:'+rid)
            require(m and m.get('match')==match,'仅支持已确认的同领域共享方法',3)
            hit=next((r for r in use(s,self.instance,a['scene']) if r['id']==rid and r['state']=='有效'),None)
            require(hit and not PRIVATE.search(hit['value']),'来源已撤回或属于私有经验',3)
            return note(hit['value'])


class Router:
    """只能将任务交给宿主明确绑定的执行者。注册名不能变成命令或网络地址。"""
    def __init__(self, handlers):
        self.handlers=dict(handlers)

    def __call__(self, payload, context):
        target=context.get('tool')
        handler=self.handlers.get(target)
        require(target and callable(handler),'未绑定或不允许的执行者',3)
        return handler(payload)


class ToolAdapter:
    """向已连接且获准的 MCP 传输层发送一次 tools/call。无发现、重试或隐式授权。"""
    def __init__(self,transport,allowed):
        self.transport=transport
        self.allowed=frozenset(allowed)

    def __call__(self,arguments,context):
        tool=context.get('tool')
        require(tool and tool in self.allowed and type(arguments) is dict,'工具未在宿主许可清单内',3)
        call=uid()
        reply=self.transport(dict(jsonrpc='2.0',id=call,method='tools/call',
                                  params=dict(name=tool,arguments=arguments)))
        require(type(reply) is dict and reply.get('jsonrpc')=='2.0' and reply.get('id')==call
                and 'error' not in reply and type(reply.get('result')) is dict
                and reply['result'].get('isError',False) is False,
                '工具返回失败或响应不匹配，不重试外部动作',5)
        content=reply['result'].get('content')
        require(type(content) is list and content and all(isinstance(x,dict) and x.get('type')=='text'
                and isinstance(x.get('text'),str) for x in content),
                '只处理文本工具结果',3)
        return '\n'.join(x['text'] for x in content)


def local_text(text,context):
    return transform(context,text) if 'workflow' in context else text


@dataclass(frozen=True)
class MeteredText:
    """适配器只传提供方返回的总输入、总输出。不要把缓存或推理子项重复相加。"""
    text: str
    input_tokens: int
    output_tokens: int


def invoke(client,i,task,area,payload,adapter,*,flags=None,role='主',mandatory=False,
           confirmed=False,capture=False,expected_snapshot=None,change=None,link=False,
           current=False,protected=False,project_override=False):
    """仅在明确授权后传入 capture=True。外部调用只执行一次，反馈不存请求和输出。"""
    from .coordination import label
    label(task)
    require(role in ('主','辅') and type(capture) is bool and type(confirmed) is bool,'调用标记无效',2)
    require(type(link) is bool and (not link or capture),'关联成果须先获准记录收据',3)
    if change is not None:
        require(capture and type(change) is dict and change.get('authorized') is True and
                not set(change).intersection(('after','actor','step','receipts','author')),
                '自动关联仅接受获准的修改摘要，实际执行者和结果由接入方绑定',3)
    if current or protected or project_override:
        flags=sorted(set(flags or [])|{'明确要求'})
    plan=client.request('plan',dict(id=i,area=area,flags=flags or [],mandatory=mandatory))
    require(expected_snapshot is None or expected_snapshot==plan['snapshot'],'执行条件已变化，停止调用',3)
    values=plan['policy']
    if values['confirm'] and not confirmed:
        return dict(status='confirmation',executed=False)
    if plan['access']=='result':
        context={}
    elif plan['access']=='context':
        context={'prompt':values['prompt']}
    else:
        context={k:v for k,v in values.items() if k not in ('confirm','check','earlier')}
    start=perf_counter_ns()
    result=adapter(payload,context)
    elapsed=perf_counter_ns()-start
    inbound=outbound=0 if adapter is local_text else None
    if isinstance(result,MeteredText):
        if all(type(x) is int and 0<=x<=10**9 for x in (result.input_tokens,result.output_tokens)):
            inbound,outbound=result.input_tokens,result.output_tokens
        result=result.text
    require(isinstance(result,str),'接入方应返回文本结果',2)
    passed=validate_output(values['check'],result)
    issue=''
    if not result.strip():
        issue='empty'
    elif not validate_output('unique',result):
        issue='duplicates'
    elif values['check']=='numbered' and not passed:
        issue='numbering'
    info=dict(status='ok' if passed else 'failed',output=result,executed=True,accepted=passed,
              version=plan['version'],issue=issue,elapsed_ms=(elapsed+999999)//1000000,
              input_tokens=inbound,output_tokens=outbound,
              tokens=None if inbound is None else inbound+outbound)
    if capture:
        event=dict(id=i,task=task,area=area,step=area['ability'],role=role,executed=True,
                   success=passed and not issue,snapshot=plan['snapshot'],issue=issue)
        try:
            if link or change is not None:
                event['outcome']=sha(result)
            prep=client.request('finish',event)
            if prep.get('receipt'):
                info['receipt']=client.request('finish',event,apply=True,digest=prep['digest'])['receipt']
                if change is not None:
                    data=dict(change,after=result,actor=i,author='执行者',step=area['ability'],
                              receipts=[info['receipt']])
                    draft=client.request('revise',data)
                    info['change']=client.request('revise',data,apply=True,digest=draft['digest'])
        except (Block,OSError,DatabaseError,KeyError,TypeError,ValueError):
            info['warning']=('已保存执行收据，未能关联修改，请勿重复执行外部操作' if 'receipt' in info else
                             '外部执行已结束，记录未保存，请勿重复执行外部操作')
    return info
