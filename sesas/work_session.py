"""可信接入方在当前任务内调用。仅 report 可映射为工作智能体的提交工具。"""
from . import agent_versions,preferences,working
from .agent_policy import transform
from .core import require,sha
from .dialogue import directory


def start(client,actor,event,*,root,artifact,stage,version,context,revision=1):
    """不安装钩子。由接入方绑定已授权输入，不接受来自消息正文的身份、目录或权限。"""
    if (not client.vault.file.is_file() or type(event) is not dict
            or event.get('hook_event_name')!='UserPromptSubmit'
            or not all(type(event.get(k)) is str and event[k].strip()
                       for k in ('session_id','turn_id','cwd','prompt'))):
        return None
    where=directory(event['cwd'])
    with client.vault.open() as db:
        t=db.get('target',actor)
        g=t and preferences.active(db,t)
        s=db.get('work_scope',actor)
        if (not working._live(s,g) or g.get('directory')!=where
                or not working.permits(s,context,'读取')):
            return None
        if t['kind']=='skill' and context['技能']!=actor:
            return None
    ticket=working.begin(client,actor,session=event['session_id'],turn=event['turn_id'],
          root=root,artifact=artifact,stage=stage,version=version,context=context,
          revision=revision,expected_epoch=s['epoch'])
    if not ticket:
        return None
    task=Task(client,actor,ticket,where,version)
    task.event(event)
    with client.vault.open() as db:
        return task if working._lookup(client,db,ticket) else None


class Task:
    def __init__(self,client,actor,ticket,where,version):
        self.client=client
        self.actor=actor
        self.ticket=ticket
        self.where=where
        self.version=version

    def event(self,event):
        """重试或迟到只交给原事件逻辑对账。无隐式回退到旧的自动识别入口。"""
        if (type(event) is not dict or event.get('hook_event_name') not in working.EVENTS
                or directory(event.get('cwd'))!=self.where):
            return {}
        sid=event.get('session_id')
        name=event['hook_event_name']
        c=self.client
        with c.vault.open(write=True) as db:
            row=db.get('work_turn',self.ticket)
            if not row or row['id']!=self.actor or sha(sid)!=row['session']:
                return {}
            if name not in ('SessionStart','SessionEnd') and working._turn(
                    c,self.actor,sid,event.get('turn_id'),row['epoch'])!=self.ticket:
                return {}
            s=db.get('work_scope',self.actor)
            if not s or s['epoch']!=row['epoch']:
                return {}
            g=preferences.active(db,db.need('target',self.actor))
            if not g or g.get('directory')!=self.where:
                return {}
            preferences.expire(db,c.today())
            return working.event(c,db,self.actor,g,s,event)

    def _plan(self,db,flags,mandatory):
        c=self.client
        ctx=working._lookup(c,db,self.ticket)
        if not ctx:
            return None
        row,t,s,_=ctx
        if t['id']!=self.actor or not working.permits(s,row['context'],'生成'):
            return None
        return row,agent_versions.plan(db,t,row['area'],c._external,flags,mandatory)

    def before_use(self,*,flags=(),mandatory=False):
        """只给本步已经采用的偏好。当前要求、项目例外和保护场景走原筛选。"""
        with self.client.vault.open() as db:
            ready=self._plan(db,list(flags),mandatory)
            if not ready:
                return None
            row,plan=ready
            hints=[]
            for key in plan['references']:
                r=db.need('rule',key)
                if any(x.get('preference') for x in r['proof'].values()):
                    hints.append(preferences.suggestion(r['key'],r['value']))
            return dict(snapshot=plan['snapshot'],hints=hints,confirm=plan['policy']['confirm'],
                        area=row['area'],paused=len(plan['paused']),extra_calls=0)

    def report(self,brief):
        return working.report(self.client,self.ticket,brief)

    def verify(self,brief,*,receipt,before,after,facts):
        """只由接入方绑定独立事实。不能从工作智能体的结论复制验收结果。"""
        return working.verify(self.client,self.ticket,brief,version=self.version,
                              receipt=receipt,before=before,after=after,facts=facts)

    def audit(self,*,receipt,before,after,flags=(),mandatory=False,read=None,accepted=None):
        """只读交付核对。输出一致与实际阅读、独立验收、用户认可四者分开。"""
        result=dict(verified=False,read=None,execution=None,effect=None,recognized=False,extra_calls=0)
        require(all(x is None or type(x) is bool for x in (read,accepted)),'阅读和验收只能为已知或未知')
        with self.client.vault.open() as db:
            ready=self._plan(db,list(flags),mandatory)
            if not ready:
                return result
            row,plan=ready
            rec=db.get('receipt',receipt) if receipt else None
            if (not rec or rec['id']!=self.actor or rec['root']!=row['root']
                    or rec['revision']<=row['floor'] or rec['area']!=row['area']
                    or rec['snapshot']!=plan['snapshot'] or rec.get('outcome')!=sha(after)):
                return result
            result.update(verified=True,read=read,role=rec['role'],matched=len(plan['references']),
                          effect=accepted,success=rec['success'])
            policy=plan['policy']
            if plan['access'] in ('owned','partner') and (policy.get('layout') or policy.get('workflow')):
                expected=transform(policy,before)
                if expected!=before:
                    result['execution']=('一致' if expected==after else
                                         '未执行' if after==before else '不一致')
            return result
