"""当前工作智能体的窄接口。授权、任务绑定和验真只能由可信接入方提供。"""
from datetime import date
from . import preferences, signals
from .agent_policy import names
from .coordination import label
from .core import require, sha
from .evaluate import DEFAULT_BUDGET, _budget

EVENTS=('SessionStart','UserPromptSubmit','PreToolUse','PostToolUse','Stop',
        'Interrupt','SessionEnd','PreCompact','PostCompact')
LEVELS=('全局规范','专项规范','项目规范','偏好','技能','工作流程')
MODES={'仅观察':{'读取'},'仅建议':{'读取','学习','生成'},
       '隔离试用':{'读取','学习','生成','测试'},
       '逐项审批':{'读取','学习','生成','测试','写入'},
       '授权自动':{'读取','学习','生成','测试','写入','自动采用'}}
DIMS=('领域','能力','场景','层级','技能','来源')
ACTIONS={'读取','学习','生成','测试','共享','写入','自动采用','外发'}


def _selector(row):
    if row=={'全部':True} and row['全部'] is True:
        return row.copy()
    require(type(row) is dict and row and set(row)<=set(DIMS)|{'项目','智能体'},'范围应明确指定条件')
    result={k:sorted(v if k=='层级' else names(v)) for k,v in row.items()
            if type(v) is list}
    require(len(result)==len(row),'每个条件均需明确指定清单')
    require(all(result.values()) and set(result.get('层级',()))<=set(LEVELS),'范围为空或层级未知')
    return result


def _policy(p,client):
    require(set(p)=={'id','mode','allow','exclude','actions','budget'}
            and p['mode'] in MODES and type(p['allow']) is list and type(p['exclude']) is list
            and 1<=len(p['allow'])<=32 and len(p['exclude'])<=32,'请分别选择范围、动作和工作方式')
    budget=_budget(p['budget'])
    require(type(p['actions']) is list,'请指定动作清单')
    actions=set(p['actions'])
    require('读取' in actions and actions<=ACTIONS and
            all(budget[k]<=DEFAULT_BUDGET[k] for k in ('max_ms','max_tokens')),'动作或预算越界')
    # 外发和共享在本地协作接口不开放，必须另走现有授权流程。
    def selected(rows):
        # 每个库独立授权。编译时仅保留当前分区的条件，不保存外部项目列表。
        current={'项目':client._partition[1],'智能体':p['id']}
        result=[]
        for raw in rows:
            row=_selector(raw)
            if all(k not in row or value in row[k] for k,value in current.items()):
                result.append({k:v for k,v in row.items() if k not in current} or {'全部':True})
        return result
    return dict(mode=p['mode'],allow=selected(p['allow']),
                exclude=selected(p['exclude']),budget=budget,
                actions=sorted(actions & MODES[p['mode']]))


def permits(policy,ctx,action):
    def matches(row):
        return row=={'全部':True} or all(ctx.get(k) in values for k,values in row.items())
    return bool(policy and action in policy['actions'] and set(ctx)==set(DIMS)
                and any(map(matches,policy['allow'])) and not any(map(matches,policy['exclude'])))


def _live(s,g):
    return bool(s and g and s.get('grant')==g['since'] and s.get('actions')
                and 'Codex' in g['sources'])


def _age(row,today):
    return (today-date.fromisoformat(row['date'])).days


def _rev(db):
    if db.changed:
        db.put('meta','revision',db.get('meta','revision',0)+1)


def clean(db,actor,rule=None):
    for kind in ('work_turn','work_note','work_stage','work_route'):
        for k,r in list(db.rows(kind)):
            if r['id']==actor and (not rule or r.get('rule')==rule):
                db.drop(kind,k)
    if rule is None:
        db.drop('work_scope',actor)
    else:
        for k,r in list(db.rows('work_stage')):
            if r['id']==actor and rule in (*r.get('rules',{}).values(),*r.get('previous',{}).values()):
                db.drop('work_stage',k)
                for ticket,turn in list(db.rows('work_turn')):
                    if turn['lane']==k:
                        db.drop('work_turn',ticket)
                        db.drop('work_note',ticket)


def expire(db,today):
    for kind in ('work_turn','work_stage','work_note','work_route'):
        for key,r in list(db.rows(kind)):
            if not 0<=_age(r,today)<=(30 if kind=='work_stage' else 2):
                db.drop(kind,key)


def request(client,op,p,apply,digest):
    actor=label(p['id'])
    if op in ('work-queue','work-route'):
        from .work_routes import review
        if op=='work-queue':
            require(not apply,'待核列表只读')
            with client.vault.open() as db:
                return review(client,db,op,p)
        return client.vault.change(op,p,lambda db:review(client,db,op,p),apply,digest)
    if op=='work-compare':
        from .evaluate import budget_for
        require(not apply and set(p)=={'id','context','authorized','rows'}
                and p['authorized'] is True,'需要获准的同范围对照数据',3)
        with client.vault.open() as db:
            g=preferences.active(db,db.need('target',actor))
            s=db.get('work_scope',actor)
            ctx=p['context']
            require(type(ctx) is dict and _live(s,g) and permits(s,ctx,'测试')
                    and ctx['层级'] in LEVELS and ctx['来源'] in g['sources']
                    and dict(domain=ctx['领域'],ability=ctx['能力'],scene=ctx['场景'])
                    in g.get('areas',[g['area']]),'未获准对照此范围',3)
            project=budget_for(db,actor)
            cap=s['budget']
            limits=dict(max_ms=min(project['max_ms'],cap['max_ms']),
                        max_tokens=min(project['max_tokens'],cap['max_tokens']),
                        require_usage=project['require_usage'] or cap['require_usage'])
            return comparison(p['rows'],limits=limits,resolve=lambda r:db.get('root_link',r,r))
    if op=='work-check':
        require(not apply and set(p)=={'id','context'},'只检查当前授权，不接受其他动作')
        with client.vault.open() as db:
            t=db.need('target',actor)
            g=preferences.active(db,t)
            s=db.get('work_scope',actor)
            ctx=p['context']
            require(type(ctx) is dict and set(ctx)==set(DIMS),'需要完整范围')
            area=dict(domain=ctx['领域'],ability=ctx['能力'],scene=ctx['场景'])
            applicable=(_live(s,g) and area in g.get('areas',[g['area']])
                        and ctx['来源'] in g['sources'] and ctx['层级'] in LEVELS)
            actions=[a for a in s['actions'] if permits(s,ctx,a)] if applicable else []
            return dict(id=actor,matched=bool(actions),actions=actions,
                        separate=sorted(ACTIONS-set(actions)),applied=False,
                        approval_required=True,can_auto_apply=False)
    if op=='work-status':
        require(not apply,'状态只读')
        with client.vault.open() as db:
            g=preferences.active(db,db.need('target',actor))
            s=db.get('work_scope',actor)
            if not _live(s,g):
                return dict(active=False,turns=[])
            rows=[r for k,r in db.rows('work_turn') if r['id']==actor
                  and r['epoch']==s['epoch'] and 0<=_age(r,client.today())<=2]
            from .work_routes import review
            stopped=[r for r in rows if 'Stop' in r['events'] and 'UserPromptSubmit' in r['events']]
            eligible=[r for r in stopped if permits(s,r['context'],'学习') and not r.get('closed')]
            missing=sum(r['status']=='缺回传' for r in eligible)
            routes=review(client,db,'work-queue',p)['items']
            return dict(active=True,turns=[{k:r[k] for k in ('status','events','duplicates','late')}
                        for r in rows],actions=s['actions'],extra_calls=0,approval=None,
                        stats=dict(bound=len(rows),stopped=len(stopped),
                            eligible=len(eligible),missing=missing,
                            missing_rate=missing/len(eligible) if eligible else None,
                            verified=sum(r['status']=='已核对' for r in rows),
                            duplicates=sum(r['duplicates'] for r in rows),late=sum(r['late'] for r in rows)),
                        routes=[{k:item[k] for k in ('ticket','route','state','ref')} for item in routes])
    def run(db):
        g=preferences.active(db,db.need('target',actor))
        require(g and 'Codex' in g['sources'],'需先授权当前项目、场景和来源',3)
        require(op in ('work-scope','work-stop'),'未知协作操作')
        old=db.get('work_scope',actor)
        policy=_policy(p,client) if op=='work-scope' else dict(actions=[])
        policy['grant']=g['since']
        if old and dict(policy,epoch=old['epoch'])==old:
            return dict(id=actor,status='no_change',**old)
        if old:
            discard(db,actor)
        clean(db,actor)
        policy['epoch']=db.get('meta','revision',0)+1
        db.put('work_scope',actor,policy)
        return dict(id=actor,status='active' if policy['actions'] else 'off',**policy)
    return client.vault.change(op,p,run,apply,digest)


def _turn(client,actor,session,turn,epoch):
    return sha([client.vault.owner,actor,session,turn,epoch])


def begin(client,actor,*,session,turn,root,artifact,stage,version,context,revision=1,expected_epoch=None):
    """可信宿主在授权的当前步骤绑定匿名标识。模型和钩子不能创建此凭据。"""
    require(type(revision) is int and 0<revision<10**9,'需要单调递增的成果序号')
    from uuid import UUID
    for token in (actor,session,turn,root,artifact,stage,version):
        try:
            ident=UUID(str(token))
        except ValueError:
            label(token)
        else:
            require(str(ident)==token,'请使用规范化匿名编号')
    with client.vault.open(write=True) as db:
        t=db.need('target',actor)
        g=preferences.active(db,t)
        s=db.get('work_scope',actor)
        if (not _live(s,g) or not permits(s,context,'读取')
                or expected_epoch is not None and s['epoch']!=expected_epoch):
            return None
        a=dict(domain=context['领域'],ability=context['能力'],scene=context['场景'])
        require(a in g.get('areas',[g['area']])
                and context['层级'] in LEVELS and context['来源'] in g['sources']
                and all(label(v)==v for k,v in context.items() if k!='层级'),'不能超出授权场景或来源')
        preferences.expire(db,client.today())
        key=_turn(client,actor,session,turn,s['epoch'])
        lane=sha([client.vault.owner,actor,root,artifact,stage,s['epoch']])
        fixed=dict(id=actor,session=sha(session),epoch=s['epoch'],root=sha(root),
                   artifact=sha(artifact),version=sha(version),lane=lane,seq=revision,
                   area=a,context=context,head=t['head'])
        old=db.get('work_turn',key)
        if old:
            require(all(old[k]==v for k,v in fixed.items()),'该步骤已有其他任务或成果')
            return key
        head=db.get('work_stage',lane)
        require(not head or revision>=head['seq'] and (revision!=head['seq']
                or sha(version)==head['version']),'过期或矛盾的成果版本')
        if head and revision==head['seq']:
            require(head['context']==sha(context),'同阶段范围不可替换')
        if not head or revision>head['seq']:
            db.put('work_stage',lane,dict(id=actor,date=client.today().isoformat(),
                   seq=revision,version=sha(version),context=sha(context),previous=(
                   {**head.get('previous',{}),**head.get('rules',{})} if head else {})))
        db.put('work_turn',key,dict(fixed,date=client.today().isoformat(),events=[],floor=db.get('meta','revision',0),
                status='待事件',duplicates=0,late=0))
        _rev(db)
        return key


def event(client,db,actor,g,s,event):
    """只处理边界。即使有 Stop、工具返回、模型自评，也不推断成功或写入学习票。"""
    if not _live(s,g):
        return {}
    name=event['hook_event_name']
    sid,turn=event['session_id'],event.get('turn_id')
    key=_turn(client,actor,sid,turn,s['epoch'])
    rows=([(key,db.get('work_turn',key))] if name not in ('SessionStart','SessionEnd')
          else [(k,r) for k,r in db.rows('work_turn') if r['session']==sha(sid)])
    for key,row in rows:
        if not row or row['id']!=actor or row['epoch']!=s['epoch'] or not 0<=_age(row,client.today())<=2:
            continue
        seen=row['events']
        call=event.get('tool_use_id') or event.get('call_id')
        tool=sha([name,call]) if name in ('PreToolUse','PostToolUse') and call else None
        if name=='UserPromptSubmit' and name in seen and row.get('input')!=sha([key,event.get('prompt')]):
            row.update(closed=True,status='输入变化待核')
        elif name in seen and (not tool or tool in row.get('tools',[])):
            row['duplicates']=min(65535,row['duplicates']+1)
        elif name in ('Interrupt','SessionEnd'):
            seen.append(name)
            if row['status']!='已核对':
                row['status']='中断待核'
        elif 'Stop' in seen or 'Interrupt' in seen or 'SessionEnd' in seen:
            row['late']=min(65535,row['late']+1)
        elif name=='UserPromptSubmit':
            text=event.get('prompt')
            if signals.private(text) or not text.strip() or signals.PROTECTED.search(text):
                row['status']='排除'
                row['closed']=True
            elif not row.get('closed'):
                seen.append(name)
                row['input']=sha([key,text])
                row['status']='进行中'
        elif name in ('PreToolUse','PostToolUse') and ('UserPromptSubmit' not in seen
                or not event.get('tool_name') or (name=='PostToolUse' and event.get('tool_response') is None)):
            row['late']=min(65535,row['late']+1)
        else:
            if name not in seen:
                seen.append(name)
            if tool and len(row.get('tools',[]))<64:
                row.setdefault('tools',[]).append(tool)
            if name=='Stop' and row['status'] in ('待事件','进行中'):
                row['status']=('缺输入' if 'UserPromptSubmit' not in seen else
                               '缺回传' if permits(s,row['context'],'学习') else '仅观察')
        db.put('work_turn',key,row)
    _rev(db)
    return {}


def discard(db,actor):
    """取消尚未采用的协作证据，其他来源与已采用版本保持独立。"""
    refs={rid for _,v in db.rows('version') for rid in v['refs']}
    for kind,k,r in list(preferences.entries(db,actor)):
        keep={root:v for root,v in r['proof'].items() if not v.get('work')}
        if k in refs or len(keep)==len(r['proof']):
            continue
        for lane,x in list(db.rows('pref_link')):
            if x['rule']==k and x['root'] not in keep:
                db.drop('pref_link',lane)
        db.drop(kind,k)
        db.drop('pref_offer',k)
        if keep:
            r['proof']=keep
            db.put('topic',k,r)
            db.put('dirty',k,True)
        else:
            db.drop('dirty',k)
            preferences.clear(db,actor,k)


# direction 是宿主与当前执行者约定的行为标识，不匹配用户措辞。
DECISIONS=('询问','假设','建议','明确要求','方向认可','执行许可','条件','仅本次','拒绝','暂缓',
           '撤回','未答','试用','改口','委托','持续采用','主动复用','要求记住')
CAUSES=('缺失','未执行','入口','漏读','理解','冲突','条件','环境','待核','验收遗漏',
        '正确执行仍有害','组合','技能实现','目标变化','偏好变化','误读')
CLAIMS=('明说','观察','推断','未知')


def _lookup(client,db,key):
    r=db.get('work_turn',key)
    if not r or r.get('closed') or not 0<=_age(r,client.today())<=2:
        return None
    t=db.need('target',r['id'])
    g=preferences.active(db,t)
    s=db.get('work_scope',r['id'])
    head=db.get('work_stage',r['lane'])
    if (not _live(s,g) or s['epoch']!=r['epoch'] or t['head']!=r['head'] or not head
            or head['context']!=sha(r['context']) or head['version']!=r['version'] or head['seq']!=r['seq']
            or 'UserPromptSubmit' not in r['events'] or 'Interrupt' in r['events']
            or 'SessionEnd' in r['events'] or 'Stop' in r['events']):
        return None
    return r,t,s,head


def report(client,ticket,brief):
    """可提供给工作智能体。只收一份有界结论，无文字原稿、路径、用户授权或自评通过字段。"""
    if brief is None:
        # 明确没有有效信号的阶段不必写结论，不能与中断或漏报混为一谈。
        with client.vault.open(write=True) as db:
            ctx=_lookup(client,db,ticket)
            if ctx and ctx[0]['status']=='进行中':
                db.put('work_turn',ticket,dict(ctx[0],status='无信号'))
                _rev(db)
        return dict(status='无信号',votes=0)
    from .revisions import fingerprint
    require(type(brief) is dict and set(brief)=={'before','after','items','open'}
            and type(brief['items']) is list and 1<=len(brief['items'])<=12
            and type(brief['open']) is bool,'只接受简短的结构化结论')
    fingerprint(brief['before'])
    fingerprint(brief['after'])
    ids=set()
    for part in brief['items']:
        require(type(part) is dict and set(part)=={'object','direction','claim','state','cause'}
                and part['claim'] in CLAIMS and part['state'] in DECISIONS
                and type(part['cause']) is list and 1<=len(part['cause'])<=4
                and set(part['cause'])<=set(CAUSES)
                and label(part['object']) not in ids and label(part['direction']),'对象重复或结论字段无效')
        ids.add(part['object'])
    with client.vault.open(write=True) as db:
        ctx=_lookup(client,db,ticket)
        if not ctx or not permits(ctx[2],ctx[0]['context'],'学习'):
            return dict(status='未接通',votes=0)
        row,t,s,head=ctx
        digest=sha(brief)
        if head.get('summary') and head['summary']!=digest:
            return dict(status='版本冲突',votes=0)
        if db.get('work_note',ticket) or head.get('checked'):
            return dict(status='已合并',votes=0)
        head['summary']=digest
        db.put('work_stage',row['lane'],head)
        # 对象、方向只留指纹。复核时重新提供本轮短结论。
        db.put('work_note',ticket,dict(id=t['id'],date=row['date'],digest=digest,
               states=[{k:v for k,v in x.items() if k in ('claim','state','cause')} for x in brief['items']]))
        db.put('work_turn',ticket,dict(row,status='待核'))
        _rev(db)
        return dict(status='待核',votes=0)


def _remove(db,actor,key,root):
    """同一任务后续反悔，只撤该次未采用的依据。已生效的条款另走显式更正。"""
    if not key:
        return
    r=db.get('topic',key) or db.get('rule',key)
    if not r or not r['proof'].get(root,{}).get('work'):
        return
    if any(key in v['refs'] for _,v in db.rows('version')):
        db.put('pref_correction',key,dict(id=actor,rule=key,state='后续改口待复核'))
        return
    del r['proof'][root]
    for kind in ('topic','rule','pref_offer','dirty'):
        db.drop(kind,key)
    for k,x in list(db.rows('pref_link')):
        if x['rule']==key and x['root']==root:
            db.drop('pref_link',k)
    if r['proof']:
        db.put('topic',key,r)
        db.put('dirty',key,True)
    else:
        preferences.index(db,actor,key,drop=True)


def _match(part,fact,before,after,area):
    if (part['claim'] not in ('明说','观察') or part['state'] not in
            ('明确要求','主动复用','持续采用','要求记住') or part['cause']!=['缺失']
            or fact.get('state')!=part['state'] or fact.get('direction')!=part['direction']
            or fact.get('origin')!='用户' or fact.get('conditions') is not True
            or fact.get('cause')!=part['cause']
            or fact.get('effective') is not True or fact.get('protected') is not False
            or fact.get('exceptions')!=signals.EXCEPT or before==after):
        return
    if part['state'] in ('持续采用','主动复用') and (fact.get('choice') is not True
            or fact.get('default') is not False):
        return
    if part['state']=='要求记住' and fact.get('explicit') is not True:
        return
    direction=part['direction']
    if direction=='workflow':
        from .agent_policy import transform
        steps=fact.get('steps')
        if (type(steps) is not list or not 1<=len(steps)<=5
                or fact.get('required') is not False or fact.get('external') is not False
                or not all(type(k) is str and k in signals.STEPS for k in steps)
                or len(set(steps))!=len(steps)
                or ('dedupe' in steps and fact.get('duplicates_safe') is not True)
                or transform(dict(workflow=steps,format='plain'),before)!=after):
            return
        return 'workflow',steps,part['state']=='要求记住'
    if direction in signals.LABELS:
        if signals.manual(before,after,area)!=('layout',direction,False):
            return
        return 'layout',direction,part['state']=='要求记住'
    # 其他可控行为由接入方提供脱敏、经核对的局部提示。未知或多义时不推断。
    from .agent_policy import note
    value=fact.get('hint')
    if value and not signals.private(value) and not signals.PROTECTED.search(value):
        return 'prompt',note(value),part['state']=='要求记住'


def verify(client,ticket,brief,*,receipt,version,before,after,facts):
    """仅供可信接入方调用。当前智能体不能调用此函数自证成功、用户手改或同意。"""
    from . import agent_learning,agent_versions
    from .revisions import _lines
    pending=dict(status='待核',votes=0)
    with client.vault.open(write=True) as db:
        ctx=_lookup(client,db,ticket)
        note=db.get('work_note',ticket)
        if not ctx or not note or note['digest']!=sha(brief):
            return pending
        row,t,s,head=ctx
        if head.get('checked') or head.get('partial')==sha([receipt,version,facts]):
            return dict(status='已合并',votes=0)
        if (head.get('summary')!=note['digest'] or row['version']!=sha(version)
                or row['context']['来源'] not in ('要求','批注','选择','流程','手改') or brief['open']
                or not all(permits(s,row['context'],a) for a in ('学习','生成'))
                or any(signals.private(x) or not x.strip() or signals.PROTECTED.search(x)
                       for x in (before,after)) or brief['before']!=sha(before)
                or brief['after']!=sha(after) or not db.get('receipt',receipt)
                or type(facts) is not dict):
            return pending
        area=row['area']
        found=agent_learning.attributed(db,dict(step=area['ability'],actor=t['id'],receipts=[receipt]),
              client.today(),lambda obj,a:agent_versions.plan(db,obj,a,client._external)['snapshot'])
        if not found:
            return pending
        rec,_=found
        manual=row['context']['来源']=='手改'
        if (rec['id']!=t['id'] or rec['revision']<=max(s['epoch'],row['floor']) or rec['root']!=row['root']
                or rec['area']!=area or not rec['success'] or rec.get('outcome')!=sha(before if manual else after)):
            return pending
        results=[]
        root=db.get('root_link',row['root'],row['root'])
        for part in brief['items']:
            oid=part['object']
            fact=facts.get(oid,{})
            if (type(fact) is not dict or fact.get('version')!=version or fact.get('actor')!=t['id']
                    or row['context']['来源']=='选择' and (
                        fact.get('choice') is not True or fact.get('default') is not False)
                    or fact.get('state')!=part['state'] or fact.get('origin')!='用户'):
                results.append(dict(status='待核'))
                continue
            if manual:
                # 只接受可信接入方独立核对的本人保存版本，工作智能体不能自报手改或解释动机。
                from .revisions import edits
                changed=edits(dict(authorized=True,author=fact.get('origin'),saved=fact.get('saved'),
                    provenance=fact.get('provenance'),comparable=fact.get('comparable'),
                    before=before,after=after))
                if (not changed.get('changed') or fact.get('generated') is not False
                        or part['claim']!='观察' or part['state']!='持续采用'
                        or part['direction'] not in signals.LABELS):
                    results.append(dict(status='待核'))
                    continue
            if part['state'] in ('改口','拒绝','撤回','仅本次') and fact.get('replaces') is True:
                _remove(db,t['id'],head.get('previous',{}).get(sha(oid)),root)
                results.append(dict(status='先前依据已复核'))
                continue
            if row['context']['来源']=='流程' and (row['context']['层级']!='工作流程'
                    or part['direction']!='workflow'):
                results.append(dict(status='待核'))
                continue
            match=_match(part,fact,before,after,area)
            if not match or t['access']=='context' and match[0]!='prompt':
                results.append(dict(status='待核' if part['cause']==['缺失'] else '先纠正原因'))
                continue
            level=row['context']['层级']
            if match[0]=='workflow' and level!='工作流程':
                results.append(dict(status='待核'))
                continue
            if level!='偏好':
                from .work_routes import capture
                item=capture(client,db,row,head,oid,match,receipt,before,after,ticket)
                results.append(dict(status='待专项核对',route=item['route'],ticket=item['ticket'],votes=0))
                continue
            diff=signals.changes(before,after)
            if match[0]=='layout':
                diff['before']=signals.location(before,match[1].split('-')[0])
            # 同一成果的多个问题各自归属，不把一次修改解释为逐项授权。
            result=preferences.link(client,db,t,rec,receipt,sha([row['artifact'],oid]),
                    match,'Codex',diff,sha([client.vault.owner,_lines(before)]),
                    work=dict(epoch=s['epoch'],context=row['context'],stage=row['lane']))
            if result.get('rule'):
                head.setdefault('rules',{})[sha(oid)]=result['rule']
            results.append(result)
        if any(x.get('status')=='待核' for x in results):
            head['partial']=sha([receipt,version,facts])
            db.put('work_stage',row['lane'],head)
            _rev(db)
            return dict(status='部分待核',items=results,recognized=False,approved=False,extra_calls=0)
        head['checked']=True
        db.put('work_stage',row['lane'],head)
        db.put('work_turn',ticket,dict(row,status='已核对'))
        _rev(db)
        return dict(status='已核对',items=results,recognized=False,approved=False,
                    extra_calls=0)


def check_budget(db,t,r,cost):
    if not any(v.get('work') for v in r['proof'].values()):
        return
    limit=db.need('work_scope',t['id'])['budget']
    usage=cost.get('usage')
    elapsed=cost['after']['elapsed_ms']
    require(elapsed is not None and elapsed<=limit['max_ms']
            and (not limit['require_usage'] or cost['verified'])
            and (not usage or usage['peak_ms']<=limit['max_ms']
                 and usage['peak_tokens']<=limit['max_tokens']),
            '协作范围的时间、用量上限或计量要求未通过',5)


def adoption(db,t,r,op,dry_run):
    """所有候选入口共用校验，不能借通用启用、迁移或试用绕过范围。"""
    for proof in r['proof'].values():
        w=proof.get('work')
        if not w:
            continue
        s=db.get('work_scope',t['id'])
        require(op=='enable' and _live(s,preferences.active(db,t))
                and s['epoch']==w['epoch'] and permits(s,w['context'],'测试')
                and (dry_run or permits(s,w['context'],'写入')),
                '需要当前范围内的独立测试和逐项批准',3)


def comparison(rows,*,limits=None,resolve=None):
    """严格按同根任务对齐外部已获准的计量。未知保留空值，不把旧识别器的命中算作采用。"""
    from .experiments import compare,environment
    limits=_budget(dict(DEFAULT_BUDGET if limits is None else limits))
    require(all(limits[k]<=DEFAULT_BUDGET[k] for k in ('max_ms','max_tokens')),'不能提高默认上限')
    require(type(rows) is list and 0<len(rows)<=512,'需要一批脱敏任务')
    flags=('timely','missed','wrong','effect','repeated','unnecessary','unexecuted',
           'partial','incorrect','expired','cross_scope','skill_miss','wrong_skill',
           'conflict','rework','repeat_question','recurrence','recovered','adoptable',
           'first_pass','missed_approval','missed_recall','wrong_recall','repeated_explanation',
           'late','duplicated','wrong_cause','regression','extra_work')
    metrics=('elapsed_ms','wait_ms','input_tokens','output_tokens','calls','steps',
             'interventions','corrections','questions','required_approvals','retries')
    seen={}
    for r in rows:
        require(type(r) is dict and set(r)=={'root','conditions','path','metrics'}
                and r['path'] in ('native','legacy','working') and type(r['metrics']) is dict
                and set(r['metrics'])<=set(flags+metrics),'对照字段不匹配')
        for k,v in r['metrics'].items():
            require(v is None or (type(v) is bool if k in flags else type(v) is int and v>=0),
                    '计量值与证据类型不符')
        root=sha(label(r['root']))
        key=(resolve(root) if resolve else root,r['path'])
        env=r['conditions']
        if type(env) is dict:
            condition=environment(env)
        elif not env or str(env).strip().lower() in ('unknown','auto','mixed','未知','自动','混合'):
            condition=None
        else:
            condition=sha(label(env))
        value=(condition,r['metrics'])
        require(key not in seen or seen[key]==value,'同源对照结果矛盾')
        seen[key]=value
    output={}
    for path in ('native','legacy'):
        pairs=[]
        decisions=[]
        roots={k for k,a in seen if a in (path,'working')}
        for (root,arm),(conditions,data) in seen.items():
            if arm!=path or not conditions:
                continue
            key=(root,'working')
            if key not in seen or seen[key][0]!=conditions:
                continue
            other=seen[key][1]
            pairs.append((data,other))
            def view(m):
                inbound,outbound=m.get('input_tokens'),m.get('output_tokens')
                return dict(conditions=conditions,passed=m.get('effect'),
                       elapsed_ms=m.get('elapsed_ms'),wait_ms=m.get('wait_ms'),
                       breach=m.get('cross_scope'),tokens=None if None in (inbound,outbound)
                       else inbound+outbound,omissions=m.get('missed'),rework=m.get('rework'),
                       recurrence=m.get('recurrence'),wasted=m.get('unnecessary'),
                       **{k:m.get(k) for k in ('missed_approval','first_pass','steps','calls',
                                              'interventions','corrections','questions')})
            verdict=compare(view(data),view(other),limits)
            bad=('wrong','unexecuted','partial','incorrect','expired','cross_scope',
                 'skill_miss','wrong_skill','conflict','wrong_cause','missed_recall','wrong_recall')
            known_usage=sum(other.get(k) or 0 for k in ('input_tokens','output_tokens'))
            if (known_usage>limits['max_tokens'] or (other.get('elapsed_ms') or 0)>limits['max_ms']
                    or limits['require_usage'] and view(other)['tokens'] is None
                    or other.get('regression') or any(
                        other.get(k) is True and data.get(k) is False for k in bad)):
                verdict='block'
            elif verdict!='block' and any(other.get(k) is True and data.get(k) is False
                    for k in ('repeated','repeat_question','repeated_explanation','extra_work')):
                verdict='review'
            elif verdict=='gain' and data.get('effect')==other.get('effect') and not any(
                    data.get(k) is not None and other.get(k) is not None and data[k]>other[k]
                    for k in bad+('missed','rework','unnecessary','recurrence','steps',
                                  'interventions','corrections','questions','repeat_question')):
                # 单纯计时波动不能证明任务效果改善。
                verdict='same'
            decisions.append(verdict)
        summary={}
        for metric in flags+metrics:
            known=[(a[metric],b[metric]) for a,b in pairs if a.get(metric) is not None
                   and b.get(metric) is not None]
            x,y=(sum(a for a,b in known),sum(b for a,b in known)) if known else (None,None)
            summary[metric]=dict(n=len(known),before=x,after=y,delta=y-x if known else None)
        output[path]=dict(pairs=len(pairs),unpaired=len(roots)-len(pairs),metrics=summary,
                decision=next((s for s in ('block','review','unknown','gain') if s in decisions),
                              'same' if pairs else 'unknown'))
    return dict(arms=output,duplicates=len(rows)-len(seen),automatic=False,extra_calls=0)
