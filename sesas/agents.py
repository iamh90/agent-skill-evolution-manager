"""Python 接入入口。身份和项目由可信宿主绑定，不能由不受信任的提示词指定。"""
from datetime import date
from sqlite3 import Error as DatabaseError
from .core import Block, require, sha
from .agent_store import Vault
from .agent_public import Developer, CATALOG
from .agent_policy import area, example, label, note, names
from .agent_adapters import invoke, ToolAdapter, SkillSource, Router, local_text, MeteredText
from . import agent_versions as versions
from . import agent_learning as learning
from .evaluate import meter_change,budget_for,focus,followup_for


class Client:
    def __init__(self, home, user, project, *, sources=None, manuals=None, standards=None, past=None, today=date.today):
        self.vault=Vault(home,user,project)
        self._partition=(user,project)
        self.today=today
        self.past=past
        self.standards=standards
        require(standards is None or standards.owner==self.vault.owner,'不能跨用户或项目绑定规范',3)
        self.sources=dict(sources or {})
        self.manuals=dict(manuals or {})
        self._board=Developer(home)

    invoke=invoke

    def task(self,actor,event,**binding):
        from .work_session import start
        return start(self,actor,event,**binding)

    def dispatch(self,query,group,payload,handlers,*,capture=False,role='主'):
        from .discovery import dispatch
        return dispatch(self,query,group,payload,handlers,capture=capture,role=role)

    def _external(self,r):
        try:
            if '_norm' in r:
                return self.standards is not None and self.standards.active(r['_norm'])
            if r.get('public'):
                return self._board.live(r['public'])
            source=self.sources.get(r['bridge'])
            if source:
                value=source.read(r['method'],r['area'])
                if sha(value)==r['hash']:
                    return value
        except (Block,OSError,DatabaseError):
            pass
        return None

    def _reference(self,db,p,op):
        a=area(p['area'])
        r=dict(area=a,origin='',scope='domain',explicit=True,created=self.today().isoformat(),
               proof={},tasks=0,sources=0,**{'except':names(p.get('except',[]))})
        if op=='reference':
            alias=label(p['bridge'])
            require(alias in self.sources,'未由宿主登记原 Skill 来源',3)
            value=self.sources[alias].read(p['method'],a)
            r.update(bridge=alias,method=p['method'],key='prompt',hash=sha(value))
        else:
            value=self._board.live(p['release'])
            require(value,'公共版本不可用',3)
            r.update(public=p['release'],key='check',hash=sha(value))
        rid=sha({k:v for k,v in r.items() if k!='created'})
        require(not db.get('ban',rid),'引用已整体撤回',3)
        if not db.get('rule',rid):
            db.put('rule',rid,r)
        return dict(id=rid,rule=rid,status='candidate',hash=sha(value))

    def request(self, action, payload=None, *, apply=False, digest=''):
        p={} if payload is None else payload
        require(type(p) is dict and type(apply) is bool,'参数必须为 JSON 对象',2)
        if action.startswith('work-'):
            from .working import request
            return request(self,action,p,apply,digest)
        if action.startswith('pref-'):
            from .preferences import request
            return request(self,action,p,apply,digest)
        if action.startswith('study-'):
            from .reflection import request
            return request(self,action,p,apply,digest)
        if action in ('past-import','blind-task','decision','necessity','conditions','recheck','validity','user-cost'):
            from .retrospective import request
            return request(self,action,p,apply,digest)
        if action.startswith('norm-'):
            from .standard_changes import request
            return request(self,action,p,apply,digest)
        if action=='edits':
            from .revisions import edits
            require(not apply,'成果对比只读',2)
            return edits(p)
        if action=='discover':
            from .discovery import native
            if native(p).get('status')!='gap':
                # 原生已足够或尚未证明遗漏时，不打开数据库、不读取技能说明。
                seal=sha([self.vault.owner,action,'native'])
                require(not apply or digest==seal,'请核对原生路径',3)
                return dict(status='native',ready=[],offers=[],found=[],prompts=0,questions=0,
                            executed=False,digest=seal,applied=apply)
        v=self.vault
        if action=='backup':
            return v.backup(p['path'],apply,digest)
        if action=='restore':
            require(set(p)<={'path','latest','current'} and ('current' in p or 'latest' in p),
                    '请绑定原库或独立保管的最新摘要',2)
            current=Vault(p['current'],*self._partition) if 'current' in p else None
            return v.restore(p['path'],p.get('latest'),apply,digest,current=current)
        if action in ('consent','contribute','rescind'):
            return self._board.participation(self,action,p,apply,digest)
        if action in ('plan','history','list','inspect','validate','diagnose','audit','cadence','drafts'):
            require(not apply,'该操作只读',2)
            with v.open() as db:
                return self._read(db,action,p)
        return v.change(action,p,lambda db:self._edit(db,action,p,apply),apply,digest)

    def _read(self,db,op,p):
        if op=='list':
            return dict(items=[t for _,t in db.rows('target')])
        if op=='cadence':
            return dict(last=db.get('meta','cadence'),alerts=db.get('meta','alerts',[]),
                        pending=sum(1 for _ in db.rows('topic')))
        if op=='drafts':
            return dict(items=[dict(record,rule=k) for k,record in db.rows('draft')])
        if op=='audit':
            return dict(items=[dict(number=k,**r) for k,r in db.rows('audit')])
        t=db.need('target',p['id'])
        if op=='plan':
            return versions.plan(db,t,area(p['area']),self._external,p.get('flags'),p.get('mandatory',False))
        if op=='history':
            key=t['head']
            result=[]
            seen=set()
            while key:
                require(key not in seen,'版本链异常')
                seen.add(key)
                item=db.need('version',key)
                require(sha(item)==key and item['id']==t['id'],'版本链校验失败')
                result.append(dict(item,version=key,comparison=db.get('assessment',key),
                                   impact=db.get('meter','followup:impact:'+key),
                                   followup=followup_for(db,t['id'],key)))
                key=item['parent']
            return dict(items=result)
        if op=='validate':
            return versions.transition(db,p,op,self._external,False)
        if op=='diagnose':
            issues={}
            for _,r in db.rows('receipt'):
                if r['id']==t['id'] and r.get('issue') and r['generation']==t['generation']:
                    issues.setdefault(r['issue'],set()).add(r['root'])
            def reports():
                key=t['head']
                for _ in range(20):
                    if not key:
                        break
                    item=db.need('version',key)
                    yield followup_for(db,t['id'],key)
                    if item['action'] in ('enable','inherit','upgrade','auto'):
                        yield db.get('assessment',key)
                    key=item['parent']
            return dict(focus=focus(reports()),items=[dict(issue=k,tasks=len(roots),suggestion=CATALOG[k],
                          reason='建议在当前步骤增加结果检查，先核实归因和修复效果')
                          for k,roots in issues.items() if len(roots)>=2])
        refs=db.need('version',t['head'])['refs']
        rules=[]
        for k,r in db.rows('rule'):
            if not versions.allowed(db,t,k,r):
                continue
            if r['scope']=='personal' and r['origin']!=t['id'] and k not in refs:
                continue
            if (r.get('public') or r.get('bridge')) and self._external(r) is None:
                continue
            rules.append(dict(r,rule=k,linked=k in refs))
        cases=versions.cases_for(db,t['id'])
        for case in cases:
            if 'blind' in case:
                case.pop('expect')
        return dict(target=t,rules=rules,cases=cases,limits=budget_for(db,t['id']))

    def _edit(self,db,op,p,apply):
        if op in ('catalog','unindex','discover','respond','recap','verify-feature','assess-feature'):
            from . import discovery as d
            if op in ('catalog','unindex'):
                return d.catalog(self,db,op,p)
            return {'discover':d.discover,'respond':d.respond,'recap':d.recap,'assess-feature':d.assess,
                    'verify-feature':d.verify}[op](self,db,p)
        if op in ('budget','measure'):
            return meter_change(db,op,p)
        if op=='register':
            return versions.register(db,p)
        if op=='configure':
            return versions.configure(db,p)
        if op=='organize':
            return learning.organize(db,self.today())
        if op=='recover':
            return versions.recover(db,p,self._external)
        if op=='revoke':
            return versions.ban(db,p)
        if op in ('reference','community'):
            return self._reference(db,p,op)
        def snapshot(t,a):
            return versions.plan(db,t,a,self._external)['snapshot']
        if op in ('revise','reaction','track'):
            from . import revisions
            return getattr(revisions,op)(db,p,self.today(),snapshot,self.vault.owner)
        if op=='feedback':
            return learning.feedback(db,p,self.today(),snapshot)
        t=db.need('target',p['id'])
        if op=='finish':
            require(p['snapshot']==snapshot(t,area(p['area'])),'调用后版本或授权变化，丢弃过期线索',3)
            require(p.get('issue','') in ('',*CATALOG) and not (p.get('issue') and p['success']),
                    '只能记录最小、相符的结果类别',2)
            if 'feature' in p:
                from .discovery import finish
                return finish(self,db,t,p)
            return learning.record(db,t,p,self.today())
        if op=='case':
            c=example(p,t)
            if 'prompt' in c['expect']:
                expected=c['expect'].copy()
                c['expect']={**expected,'prompt_hash':sha(expected['prompt'])}
                del c['expect']['prompt']
            key=sha([c['id'],c['family']])
            old=db.get('case',key)
            require(not old or old==c,'同一用例族已有不同断言，不能覆盖')
            signature={k:v for k,v in c.items() if k not in ('family','split','expect')}
            for row in versions.cases_for(db,t['id']):
                require(row==c or any(row[k]!=v for k,v in signature.items()),
                        '相同测试不能跨集合或换名重复计数',3)
            db.put('case',key,c)
            return dict(id=t['id'],case=key,family=c['family'])
        if op in ('retire','reinstate'):
            key=p['case']
            require(db.need('case',key)['id']==t['id'],'用例不属于此目标')
            reason=note(p['reason'])
            if op=='retire':
                db.put('retired',key,reason)
            else:
                c=db.need('case',key)
                require(not any(c!=other and all(c[k]==other[k] for k in ('area','input','flags','mandatory'))
                            for other in versions.cases_for(db,t['id'])),'活跃用例已覆盖相同输入和场景')
                db.drop('retired',key)
            return dict(id=t['id'],case=key,reason=reason)
        return versions.transition(db,p,op,self._external,apply)

    def batch(self,requests):
        """逐项执行，不替调用者生成授权。单项失败独立返回，禁止自动重试。"""
        for item in requests:
            try:
                yield self.request(**item)
            except (Block,KeyError,TypeError,ValueError,OSError,DatabaseError) as exc:
                yield dict(status='blocked',code=getattr(exc,'code',6),reason=str(exc) if isinstance(exc,Block) else '操作未完成')
