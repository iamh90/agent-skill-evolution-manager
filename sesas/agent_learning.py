"""按实际调用收据归因。按主题合并独立任务，永远不保留任务正文。"""
from datetime import date
from .core import require, sha
from . import coordination as co
from .agent_policy import ACTIVE, names, policy, note
from .experience import STAGES, ROUTE

def date_key(today):
    return (today.strftime('%G-W%V'),today.strftime('%Y-%m'))


def record(db, t, p, today):
    require(set(p)-{'issue','outcome'}=={'id','task','step','role','area','executed','success','snapshot'},'调用收据字段不匹配',2)
    require(p['role'] in ('主','辅') and type(p['executed']) is bool and type(p['success']) is bool,
            '执行记录需要步骤、职责和实际结果',2)
    if not p['executed'] or t['mode'] not in ACTIVE or t['access']=='closed':
        return dict(status='ignored',id=t['id'])
    a=co.area(p['area'])
    require(a in t['areas'] and a['ability']==p['step'],'步骤不在已确认的能力内',3)
    root=sha(co.label(p['task']))
    item=dict(id=t['id'],root=root,step=p['step'],area=a,role=p['role'],success=p['success'],
              snapshot=p['snapshot'],generation=t['generation'],issue=p.get('issue',''))
    if 'outcome' in p:
        from .revisions import fingerprint
        item['outcome']=fingerprint(p['outcome'])
    receipt=sha(item)
    if not db.get('receipt',receipt):
        db.put('receipt',receipt,dict(item,date=today.isoformat(),revision=db.get('meta','revision',0)+1))
    return dict(status='recorded',id=t['id'],receipt=receipt)


def _history_key(db,original,known):
    if original in known:
        return known[original]
    keys=set()
    node=original
    while isinstance(node,str) and node not in keys:
        keys.add(node)
        node=db.get('past_seen',node)
    value=None if node is True else min(keys)
    for key in keys:
        known[key]=value
    return value


def evidence(db,r):
    tasks=set()
    names_used=set()
    actors=set()
    explicit=False
    threshold=3
    known={}
    for original,e in r['proof'].items():
        if e.get('recorded'):
            original=_history_key(db,original,known)
            if original is None:
                continue
        t=db.get('target',e['id'])
        if not t or t['mode'] not in ACTIVE or e['generation']!=t['generation']:
            continue
        if r['scope']!='personal' and not t['share']:
            continue
        tasks.add(original)
        actors.add(t['id'])
        names_used.add(t['name'].casefold())
        threshold=max(threshold,t['minimum'])
        explicit |= e['remember']
    if r['scope']!='personal':
        threshold=max(5,threshold)
    eligible=explicit or (len(tasks)>=threshold and (r['scope']=='personal' or len(names_used)>=2))
    return dict(tasks=len(tasks),sources=len(names_used),eligible=eligible,explicit=explicit,
                owners=sorted(actors),minimum=threshold)


def organize(db,today,only=None):
    if only is None:
        from .preferences import expire as expire_preferences
        expire_preferences(db,today)
    week,month=date_key(today)
    last=db.get('meta','cadence',{})
    weekly=only is None and last.get('week')!=week
    monthly=only is None and last.get('month')!=month
    created=[]
    if only:
        topics=[(only,db.need('topic',only))]
    else:
        topics=list(db.rows('topic')) if weekly else [(k,db.need('topic',k)) for k,_ in db.rows('dirty')]
    for key,r in topics:
        db.drop('dirty',key)
        if db.get('ban',key) or db.get('rule',key):
            continue
        info=evidence(db,r)
        if not info['eligible']:
            continue
        db.put('rule',key,dict(r,**info,created=today.isoformat()))
        db.drop('draft',key)
        db.drop('topic',key)
        created.append(key)
    if monthly:
        seen={}
        alerts=[]
        for rid,r in db.rows('rule'):
            if db.get('ban',rid):
                continue
            slot=sha([r['area'],r['key'],r['except'],r.get('origin')])
            if slot in seen:
                alerts.append(dict(id=rid,related=seen[slot],reason='核对重复、冲突和偏好变化'))
            if (today-date.fromisoformat(r['created'])).days>=90:
                alerts.append(dict(id=rid,reason='复核时效'))
            seen[slot]=rid
        db.put('meta','alerts',alerts)
    if only is None:
        db.put('meta','cadence',dict(week=week,month=month))
        for k,r in list(db.rows('receipt')):
            if (today-date.fromisoformat(r['date'])).days>2:
                db.drop('receipt',k)
        from .revisions import expire
        expire(db,today)
        for k,r in list(db.rows('opportunity')):
            if (today-date.fromisoformat(r['date'])).days>2:
                db.drop('opportunity',k)
                db.put('opportunity_closed',k,True)
    return dict(created=created,weekly=weekly,monthly=monthly,alerts=db.get('meta','alerts',[]))


def attributed(db,p,today,resolve):
    require(type(p['receipts']) is list and 0<len(p['receipts'])<=40,'请提供当前任务的执行收据',2)
    step=co.label(p['step'])
    entries=[db.need('receipt',k) for k in p['receipts']]
    require(len({r['root'] for r in entries})==1,'不同任务不能合并归因',3)
    matches={}
    for r in entries:
        if r['step']!=step:
            continue
        if r['id'] in matches and matches[r['id']]!=r['role']:
            return None
        matches[r['id']]=r['role']
    actor=co.responsible(matches,p.get('actor'))
    candidates=[r for r in entries if r['step']==step and r['id']==actor]
    if not actor or len(candidates)!=1:
        return None
    receipt=candidates[0]
    t=db.need('target',actor)
    require(0<=(today-date.fromisoformat(receipt['date'])).days<=2 and t['mode'] in ACTIVE
            and t['generation']==receipt['generation'] and receipt['snapshot']==resolve(t,receipt['area']),
            '来源版本、授权或实际步骤已变化，不补学旧记录',3)
    return receipt,t


def feedback(db,p,today,resolve,*,verified_feature=False,behavior=None,historical=None):
    fields={'receipts','step','actor','note','cause','stage','key','value','scope','generalizable',
            'remember','except','reason','strength','alternatives','counterexample','verify'}
    require(set(p)<=fields and type(p['receipts']) is list and 0<len(p['receipts'])<=40,
            '反馈需提供本轮执行收据，不接受完整对话或未声明字段',2)
    found=historical[:2] if historical else attributed(db,p,today,resolve)
    if not found:
        return dict(status='ambiguous')
    receipt,t=found
    actor,step=receipt['id'],receipt['step']
    original=db.get('root_link',receipt['root'],receipt['root'])
    require(not db.get('blind_root',original),'独立盲题不能用于学习',5)
    stage=p.get('stage','讨论')
    cause=p.get('cause','待核')
    scope=p.get('scope','personal')
    remember=p.get('remember',False)
    require(stage in STAGES and cause in ROUTE and type(remember) is bool
            and scope in ('personal','project','domain','global','turn'),'请明确反馈阶段、归因和适用范围',2)
    signal,body=co.intent(note(p['note']),remember)
    if scope=='turn' or signal in ('temporary','unknown','execution') or stage in ('试用','选稿'):
        return dict(status='ignored',reason=signal)
    if cause!='缺失':
        return dict(status='redirected',reason=ROUTE[cause])
    explicit=signal=='remember'
    if not explicit and (stage not in ('用户认可','验证有效') or not receipt['success']):
        return dict(status='unconfirmed')
    field=p['key']
    require(field!='earlier' or (verified_feature and scope=='personal'),
            '提前建议需要核实本次执行、效果、成本及本人反馈',3)
    value=p['value']
    policy({field:value},t)
    if field=='format' and not explicit and stage!='用户认可' and not behavior:
        return dict(status='unconfirmed')
    a=receipt['area']
    if scope!='personal':
        require(t['share'] and p.get('generalizable') is True and field not in ('format','layout') and
                not any(co.PRIVATE.search(str(x)) for x in (body,value,p.get('reason',''),p.get('counterexample',''),p.get('verify',''))),
                '未授权共享或包含个人风格和私有内容',3)
    if scope=='global':
        a=dict(a,domain='')
    flags=sorted(names(p.get('except',[])))
    origin=actor if scope=='personal' else ''
    key=sha([origin,scope,a,field,value,flags])
    if behavior or historical:
        require(not db.get('ban','revision:'+sha([origin,scope,a,field,value])),
                '同范围结论已失效，不能通过修改例外重新学习',3)
    require(not db.get('ban',key),'此结论已撤回或更正，不能重新学习',3)
    evidence_row=dict(id=actor,generation=t['generation'],snapshot=receipt['snapshot'],
                      stage=stage,remember=explicit,step=step)
    if historical:
        evidence_row.update(recorded=historical[2],domain=receipt['area']['domain'])
    if behavior:
        evidence_row.update(behavior)
    approved=db.get('rule',key)
    if approved:
        if scope!='personal' and not approved.get('portable') and original not in approved['proof']:
            info=evidence(db,approved)
            # 已过期的授权不可由增补线索复活。有效候选允许继续累积到更严格的目标门槛。
            if info['eligible'] and not info['explicit'] and info['tasks']<1000:
                approved['proof'][original]=dict(evidence_row,remember=False)
                approved.update(evidence(db,approved))
                db.put('rule',key,approved)
        return dict(id=actor,status='existing',rule=key)
    strength=p.get('strength','偏好')
    alternatives=p.get('alternatives',[])
    require(strength in ('强烈','偏好','轻微','可接受') and type(alternatives) is list
            and len(alternatives)<=6 and (field in ('format','prompt') or not alternatives),'请只提供确认过的偏好强度和备选',2)
    for v in alternatives:
        policy({field:v},t)
        require(scope=='personal' or not co.PRIVATE.search(str(v)),'共享备选中包含私有内容',3)
    r=db.get('topic',key) or dict(origin=origin,area=a,scope=scope,key=field,value=value,
            reason=note(p.get('reason',body)),counterexample=note(p.get('counterexample','范围外保持原行为')),
            verify=note(p.get('verify','按独立用例复核')),strength=strength,alternatives=alternatives,proof={},
            **{'except':flags})
    proof=r['proof']
    if historical:
        require(original not in proof,'同一根任务已记录',3)
        r['historical']=True
    current=proof.get(original)
    same_change=behavior and current and current.get('revision')==behavior['revision']
    if not current or same_change or explicit and not current['remember']:
        proof[original]=evidence_row
        if behavior:
            r['from_revision']=True
        db.put('topic',key,r)
        db.put('dirty',key,True)
    info=evidence(db,r)
    if info['eligible']:
        organize(db,today,key)
    return dict(id=actor,status='candidate' if info['eligible'] else 'pending',rule=key,**info)


def stop_pending(db,actor):
    from .revisions import expire
    expire(db,actor=actor)
    used={rid for _,v in db.rows('version') for rid in v['refs']}
    for key,r in list(db.rows('rule')):
        if key not in used and any(row['id']==actor for row in r['proof'].values()):
            if r.get('explicit'):
                db.put('draft',key,r)
            db.drop('rule',key)
            db.put('topic',key,r)
    for key,r in list(db.rows('topic')):
        remaining={k:v for k,v in r['proof'].items() if v['id']!=actor}
        if not remaining:
            db.drop('topic',key)
            db.drop('dirty',key)
        elif remaining!=r['proof']:
            clean={k:v for k,v in r.items() if k not in ('eligible','tasks','created','origins',
                   'owners','sources','minimum','explicit')}
            db.put('topic',key,dict(clean,proof=remaining))
            db.put('dirty',key,True)
    for k,r in list(db.rows('receipt')):
        if r['id']==actor:
            db.drop('receipt',k)
