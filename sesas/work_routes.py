"""已验真的局部变化对接原有候选、规范和审批流程。只保留有期限的最小材料。"""
from . import agent_learning,agent_versions,preferences,signals
from .core import require,sha
from .coordination import label
from .revisions import _lines

SCOPES={'专项规范':'topic','项目规范':'project','全局规范':'global'}
NAMES={'技能':'技能归因','工作流程':'流程复核'}


def slot(row,oid):
    return sha([row['lane'],row['seq'],oid])


def capture(client,db,row,head,oid,match,receipt,before,after,turn):
    key=slot(row,oid)
    level=row['context']['层级']
    name=NAMES.get(level,'规范提案')
    ref=sha(match[:2])
    old=db.get('work_route',key)
    if old:
        require(old['ref']==ref and old['receipt']==receipt,'不能借补充核实改写已核对的方向')
        return old
    item=dict(id=row['id'],epoch=row['epoch'],date=row['date'],seq=row['seq'],
              lane=row['lane'],version=row['version'],head=row['head'],receipt=receipt,turn=turn,
              root=row['root'],artifact=sha([row['artifact'],oid]),area=row['area'],
              context=row['context'],route=name,ref=ref,ticket=key,state='待核对',
              match=list(match),before_hash=sha([client.vault.owner,_lines(before)]),
              difference=signals.changes(before,after))
    if match[0]=='layout':
        item['difference']['before']=signals.location(before,match[1].split('-')[0])
    head.setdefault('routes',{})[sha(oid)]=dict(route=name,ref=ref,ticket=key)
    db.put('work_route',key,item)
    return item


def _valid(db,t,scope,item,today):
    from .working import _age,permits
    if item['id']!=t['id'] or item['epoch']!=scope['epoch'] or not 0<=_age(item,today)<=2:
        return False
    turn=db.get('work_turn',item.get('turn',''))
    if not turn or turn.get('closed') or 'Interrupt' in turn['events']:
        return False
    stage=db.get('work_stage',item['lane'],{})
    rec=db.get('receipt',item['receipt'])
    return (item['head']==t['head'] and item['seq']==stage.get('seq')
            and item['version']==stage.get('version') and rec and rec['success']
            and rec['id']==t['id'] and rec['root']==item['root'] and rec['area']==item['area']
            and all(permits(scope,item['context'],a) for a in ('读取','学习','生成')))


def _view(item):
    field,value,_=item['match']
    ctx=item['context']
    return dict(ticket=item['ticket'],route=item['route'],state=item['state'],ref=item['ref'],
                area=item['area'],level=ctx['层级'],skill=ctx['技能'],
                change=preferences.suggestion(field,value),exceptions=signals.EXCEPT,
                protected=ctx['层级']=='全局规范',date=item['date'])


def review(client,db,op,p):
    from .working import _live
    actor=label(p['id'])
    t=db.need('target',actor)
    s=db.get('work_scope',actor)
    if op=='work-queue':
        if not _live(s,preferences.active(db,t)):
            return dict(active=False,items=[])
        return dict(active=True,items=[_view(r) for _,r in db.rows('work_route')
                    if r['state'] in ('待核对','暂缓') and _valid(db,t,s,r,client.today())])
    require(_live(s,preferences.active(db,t)) and set(p)=={'id','ticket','state'}
            and p['state'] in ('暂缓','拒绝','转入候选流程'),'请单独核对本项授权和操作',3)
    r=db.need('work_route',p['ticket'])
    require(_valid(db,t,s,r,client.today()),'任务、授权、版本或证据已变化',3)
    if r['state'] not in ('待核对','暂缓'):
        return dict(status='已处理',votes=0)
    result=_view(r)
    state=p['state']
    def done(response):
        r['state']=state
        if response.get('rule'):
            r['rule']=response['rule']
            h=db.need('work_stage',r['lane'])
            for obj,v in h.get('routes',{}).items():
                if v['ticket']==r['ticket']:
                    h.setdefault('rules',{})[obj]=r['rule']
            db.put('work_stage',r['lane'],h)
        db.put('work_route',p['ticket'],r)
        return dict(result,**response,state=state)
    if state!='转入候选流程':
        return done(dict(status=state,votes=0))
    level=r['context']['层级']
    field,value,remember=r['match']
    if level=='全局规范':
        return dict(result,status='仅建议',reason='全局规范需单独审阅，不能从项目扩大作用范围',votes=0)
    if level=='技能':
        require(t['kind']=='skill' and r['context']['技能']==t['id'],
                '必须由实际执行该步骤的技能提交自己的收据',3)
    if level=='工作流程' and field!='workflow':
        return dict(result,status='仅建议',reason='需要可重放的本机操作步骤',votes=0)
    area=r['area']
    found=agent_learning.attributed(db,dict(step=area['ability'],actor=actor,receipts=[r['receipt']]),
            client.today(),lambda obj,a:agent_versions.plan(db,obj,a,client._external)['snapshot'])
    require(found,'执行者归属不明确',3)
    if level in SCOPES:
        from .standards import diagnose
        from .standard_changes import describe
        if not client.standards or not describe(dict(key=field,value=value)):
            return dict(result,status='仅建议',reason='需绑定权威文档及可直接验证的行为',votes=0)
        require(any(src.scope==SCOPES[level] and client.standards.match(k,area['scene'])
                    for k,src in client.standards.sources.items()),'未绑定对应范围的规范文件',3)
        d=diagnose(client.standards,dict(query=result['change'],scene=area['scene'],cause='缺失',
                   stage='验证有效',available=True,executed=True,verified=True))
        if not d['eligible']:
            return dict(result,status='复用或补执行',reason=d['reason'],votes=0)
    work=dict(epoch=s['epoch'],context=r['context'],stage=r['lane'])
    response=preferences.link(client,db,t,found[0],r['receipt'],r['artifact'],
               (field,value,remember),'Codex',r['difference'],r['before_hash'],work=work)
    if level in SCOPES and response.get('status') in ('pending','candidate'):
        key=response['rule']
        kind='rule' if response['status']=='candidate' else 'topic'
        db.put(kind,key,dict(db.need(kind,key),standard=True,work_scope=SCOPES[level]))
    return done(response)
