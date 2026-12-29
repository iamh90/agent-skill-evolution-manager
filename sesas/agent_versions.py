"""目标版本和引用。每次变更只操作一个目标。"""
from .agent_policy import profile, policy, replay, area, label, names, render, applies, ACTIVE
from .agent_learning import evidence, stop_pending
from .core import Block, require, sha
from .evaluate import stable_test,check_cost


def commit(db,t,version):
    head=sha(version)
    db.put('version',head,version)
    t.update(head=head)
    db.put('target',t['id'],t)
    return head


def register(db,p):
    t=profile(p)
    require('earlier' not in p.get('base',{}),'提前建议须由已验证的个人经验产生',3)
    i=t['id']
    require(not db.get('target',i),'目标已登记，请单独调整授权')
    t.update(generation=1,enabled=True)
    v=dict(id=i,author=label(p['author']),base=policy(p.get('base',{}),t),refs=[],parent='',action='register')
    return dict(id=i,version=commit(db,t,v),profile=t,base=v['base'])


def configure(db,p):
    t=db.need('target',p['id'])
    require(set(p)<={'id','mode','share','tools','receive','minimum','holdout'} and len(p)>1,'调整策略需要明确列出变更项',2)
    old=dict(t)
    fields={k:v for k,v in t.items() if k not in ('head','generation','enabled')}
    options=profile(dict(fields,**p))
    if options==fields and t['enabled']:
        return dict(id=t['id'],status='no_change')
    fresh=not t['enabled']
    v=db.need('version',t['head'])
    policy(v['base'],options)
    t.update(options,enabled=True,generation=t['generation']+1)
    from .preferences import close
    close(db,t['id'])
    db.drop('pref_host',t['id'])
    stop_pending(db,t['id'])
    if fresh and t['share'] and t['mode'] in ACTIVE:
        # 迁入后每个原始贡献者都须重新允许共享。已失效的来源不能借迁移换批次。
        for key,rule in list(db.rows('rule')):
            if rule['scope']=='personal' or not rule.get('portable'):
                continue
            for item in rule['proof'].values():
                if item['id']==t['id'] and item['generation']==old['generation']:
                    item['generation']=t['generation']
            db.put('rule',key,rule)
    # 原版本和恢复记录仍在，重新授权不会自动带回共享、工具或待学线索。
    refs=[] if fresh else [rid for rid in v['refs'] if
          db.get('rule',rid,{}).get('origin')==t['id'] and
          db.get('rule',rid,{}).get('key') not in ('tool','earlier')]
    after=commit(db,t,dict(v,parent=t['head'],refs=refs,action='configure'))
    return dict(id=t['id'],before=old,after=t,version=after)


def matches(t,r):
    return any(applies(r,a,[]) for a in t['areas'])


def allowed(db,t,rid,r):
    if not r or db.get('ban',rid) or db.get('block',sha([t['id'],rid])):
        return False
    if not t['enabled'] or t['mode'] not in ACTIVE or not matches(t,r):
        return False
    if r.get('historical') and not evidence(db,r)['eligible']:
        return False
    if r.get('public'):
        return t['receive'] and t['access'] in ('owned','partner','result')
    if r['scope']!='personal':
        if not t['share']:
            return False
        if not r.get('bridge'):
            info=evidence(db,r)
            return info['eligible'] and (info['explicit'] or info['tasks']>=t['minimum'])
    return r.get('explicit') or r.get('tasks',0)>=t['minimum']


def resolve(db,t,v,external,*,area_filter=None):
    usable=[]
    waiting=[]
    for rid in v['refs']:
        r=db.get('rule',rid)
        if not allowed(db,t,rid,r):
            waiting.append(rid)
            continue
        link=db.get('norm_link',sha([t['id'],rid]))
        condition=db.get('validity',sha([t['id'],rid]))
        if condition and (condition['state']!='可用' or
                          ('author' in condition['depends'] and condition['depends']['author']!=v['author'])):
            waiting.append(rid)
            continue
        if link and area_filter is not None and not applies(r,area_filter,[]):
            continue
        if link and (link.get('stopped') or not external({'_norm':link})):
            waiting.append(rid)
            continue
        if r.get('bridge') or r.get('public'):
            value=external(r)
            if value is None:
                waiting.append(rid)
                continue
            r=dict(r,value=value)
        usable.append((rid,r))
    return usable,waiting


def plan(db,t,a,external,flags=None,mandatory=False):
    require(t['enabled'] and t['access']!='closed','目标尚未重新授权或没有可用接入口',3)
    v=db.need('version',t['head'])
    rules,waiting=resolve(db,t,v,external,area_filter=a)
    values=render(t,v,rules,a,names(flags or []),mandatory)
    refs=[k for k,r in rules if applies(r,a,flags or [])]
    snapshot=sha([t['head'],t['generation'],a,[(k,r['value']) for k,r in rules]])
    return dict(id=t['id'],version=t['head'],snapshot=snapshot,policy=values,
                references=refs,paused=waiting,access=t['access'])


def ban(db,p):
    rid=p['rule']
    reason=p['reason']
    require(reason in ('撤回','遗忘','误读更正','改变偏好','修订'), '请明确撤回或更正原因',2)
    r=db.get('rule',rid) or db.get('topic',rid) or db.get('draft',rid)
    require(r and not db.get('ban',rid),'记录已失效或不存在')
    replacement=p.get('replacement')
    if replacement:
        new=db.need('rule',replacement)
        require(new['key']==r['key'] and new['area']==r['area'] and new['scope']==r['scope']
                and new['origin']==r['origin'] and rid!=replacement and not db.get('ban',replacement),
                '修正必须使用相同范围内的有效候选')
    affected=[i for i,t in db.rows('target') if rid in db.need('version',t['head'])['refs']]
    db.put('ban',rid,dict(reason=reason,replacement=replacement))
    db.drop('study_trace',rid)
    if 'value' in r:
        # 后续修改可能漏传原有例外。只留不可逆的范围摘要，不让同一结论借此重新入选。
        group=sha([r['origin'],r['scope'],r['area'],r['key'],r['value']])
        db.put('ban','revision:'+group,True)
    from .revisions import expire
    expire(db,rule=rid)
    if any(e.get('preference') for e in r.get('proof',{}).values()):
        from .preferences import clear
        clear(db,r['origin'],rid)
    for k in ('rule','topic','dirty','draft'):
        db.drop(k,rid)
    if reason=='遗忘':
        for k,c in list(db.rows('case')):
            if c['id'] not in (affected+[r['origin']]) or not applies(r,c['area'],c['flags']):
                continue
            expected=db.need('blind_grade',k) if 'blind' in c else c['expect']
            if r.get('value') and (r['value'] in expected.values()
                    or sha(r['value'])==expected.get('prompt_hash')):
                if 'blind' in c:
                    db.drop('blind_grade',k)
                db.drop('case',k)
                db.drop('retired',k)
    result=dict(id=rid,affected=affected,reason=reason,replacement=replacement)
    pending=[item['native']['id'] for _,item in db.rows('norm_link') if
             'native' in item and item['rule']==rid and not item.get('stopped')]
    if pending:
        result.update(native_pending=pending,warning='仅库内失效。独立正文仍可能生效，请核对原件并另行批准移除。')
    return result


def cases_for(db,i):
    return [dict(v,expect=db.need('blind_grade',k)) if 'blind' in v else v
            for k,v in db.rows('case') if v['id']==i and not db.get('retired',k)]


def transition(db,p,op,external,apply,*,norm=None,dry_run=False):
    i=p['id']
    t=db.need('target',i)
    require(t['enabled'] and t['access']!='closed','目标未授权',3)
    if op not in ('validate','pause','withdraw'):
        require(t['mode'] in ('review','auto'),'该目标不允许切换策略版本',3)
    old=db.need('version',t['head'])
    prior,paused=resolve(db,t,old,external)
    v=dict(old,parent=t['head'],action=op)
    refs=[k for k,r in prior]
    v['refs']=refs.copy()
    improve=False
    if op in ('enable','inherit','auto'):
        require(t['mode'] in ('review','auto'),'该目标只允许观察或建议',3)
        rid=p['rule']
        r=db.need('rule',rid)
        from .working import adoption
        adoption(db,t,r,op,dry_run)
        if any(e.get('preference') for e in r['proof'].values()):
            require(not db.get('pref_offer',rid,{}).get('state') in ('暂缓','拒绝'),
                    '须先单独重新审阅已暂缓或拒绝的建议',3)
        require(not r.get('standard') or norm is not None or
                (op in ('enable','inherit') and db.get('norm_link',sha([i,rid]))),
                '规范候选须先核对原文并通过规范提案',3)
        require(rid not in refs and allowed(db,t,rid,r),'已生效、未授权、已撤回或场景不符',3)
        if r['scope']=='personal' and (r['origin']!=i or r.get('portable')):
            require(op=='inherit' and p.get('from')==r['origin'] and not r.get('bridge')
                    and not db.get('block',sha([r['origin'],rid]))
                    and any(rid in x['refs'] and x['id']==r['origin'] for _,x in db.rows('version')),
                    '迁移只允许显式指定已经过验证的原目标经验',3)
        if not (r.get('portable') or r.get('bridge') or r.get('public')):
            info=evidence(db,r)
            require(info['eligible'] and (info['explicit'] or info['tasks']>=t['minimum']),
                    '来源授权或学习门槛改变，需重新核实',3)
        if op=='auto':
            require(not r.get('historical'),'历史提案需要审阅，不自动采用',3)
            require(not r.get('from_revision'),'行为证据须独立审阅，不能自动启用',3)
            require(t['mode']=='auto' and not r.get('explicit') and r['scope']=='personal'
                    and r['key']=='format' and not r.get('portable'),'自动采用仅允许获准的低风险个人格式',3)
        for _,other in prior:
            require(other['key']!=r['key'] or not any(applies(other,a,[]) and applies(r,a,[]) for a in t['areas']),
                    '已有同项经验，禁止覆盖个人选择')
        v['refs'].append(rid)
        improve=True
    elif op in ('pause','withdraw'):
        rid=p['rule']
        require(rid in old['refs'],'该实例没有此引用')
        v['refs']=[k for k in old['refs'] if k!=rid]
        if op=='withdraw':
            db.put('block',sha([i,rid]),True)
    elif op=='upgrade':
        require(p['previous']==old['author'],'作者基线已变化，请重新比较')
        require('earlier' not in p['base'],'作者版本不能代替用户决定提醒时机',3)
        author=label(p['author'])
        base=policy(p['base'],t)
        require(author!=old['author'] and not any(x['author']==author and x['base']!=base
                for _,x in db.rows('version') if x['id']==i),'作者版本重复或内容不一致')
        for _,r in prior:
            k=r['key']
            require(base.get(k)==old['base'].get(k) or base.get(k)==r['value'],
                    '作者更新和个人经验修改同一项，保留当前版本')
        v.update(author=author,base=base)
    elif op=='rollback':
        require(not any(s['decision']=='block' for s in db.get('meter','followup:impact:'+p['to'],{}).values()),
                '目标版本有逐项退化或超限记录，请选择经核实的其他版本',5)
        chosen=db.need('version',p['to'])
        require(chosen['id']==i,'不能跨目标回滚')
        require(t['head']!=p['to'],'目标已经在该版本上')
        require(not db.get('meta','imported') or db.get('local',p['to']),
                '迁移后只能回滚已在新环境验证的版本',3)
        approved,_=resolve(db,t,chosen,external)
        v.update(author=chosen['author'],base=chosen['base'],refs=[k for k,_ in approved])
    elif op=='validate':
        if norm and norm.get('remove'):
            v['refs']=[k for k in v['refs'] if k!=norm['remove']]
    else:
        raise Block('未知版本操作',2)
    rules,blocked=resolve(db,t,v,external)
    if improve:
        require(not blocked,'引用已失效或来源未核实',3)
    examples=cases_for(db,i)
    if improve:
        require(all(row.get('blind',sha(row['family'])) not in r.get('proof',{}) for row in examples
                    if row['split']=='holdout'),'学习任务不能兼作独立保留用例',5)
        if r.get('from_revision'):
            from .revisions import _lines
            owner=db.need('meta','identity')[1]
            training={x.get('before_hash') for x in r['proof'].values()}
            for row in examples:
                family=sha(row['family'])
                if row['split']=='holdout':
                    require(db.get('root_link',family,family) not in r['proof'] and
                            sha([owner,_lines(row['input'])]) not in training,'重复的学习任务或原稿不能充当独立保留用例',5)
    oldpair=(old,prior)
    newpair=(v,rules)
    for a in t['areas']:
        render(t,*newpair,a,[],True)
    test=replay(t,oldpair,newpair,examples,improvement=improve,db=db,norm=norm)
    if improve and r.get('historical') and test['passed']:
        from .standard_changes import _controls
        _controls(db,t,r,test)
        from .retrospective import transfer_guard
        transfer_guard(t,r,examples,test)
    if improve and r.get('standard') and norm is None and test['passed']:
        from .standard_changes import _controls
        _controls(db,t,r,test)
    if improve and r.get('from_revision'):
        metric='prompt_hash' if r['key']=='prompt' else 'output'
        rows=[item for item in test['metrics'] if item['split']=='holdout' and item['metric']==metric]
        controls={item['family'] for item in rows if item['before'] and item['after']}
        if r['except']:
            controls&={c['family'] for c in examples if applies(r,c['area'],[]) and
                       not applies(r,c['area'],c['flags'])}
        if any(e.get('preference') for e in r['proof'].values()):
            relevant={c['family'] for c in examples if c['area']==r['area'] and applies(r,c['area'],c['flags'])}
            rows=[row for row in rows if row['family'] in relevant]
        if not controls or not any(not item['before'] and item['after'] for item in rows):
            test['passed']=False
            test['failures'].append('行为经验需要独立正例和保持原行为的反例，声明例外时须验证例外')
    cost=test['comparison']
    if improve:
        from .working import check_budget
        check_budget(db,t,r,cost)
    if op=='auto':
        related=[x for x in examples if x['split']=='holdout' and applies(r,x['area'],x['flags'])
                 and 'output' in x['expect']]
        require(len(related)>=t['holdout'],'同一能力独立保留组不足',5)
        if test['passed'] and cost['decision']=='pass':
            again=replay(t,oldpair,newpair,examples,improvement=True,db=db)
            require(stable_test(again)==stable_test(test),'两轮独立回放不一致',5)
            test['rounds']=2
    result=dict(id=i,previous=t['head'],version=sha(v),author=v['author'],
                before=old['base'],after=v['base'],refs=v['refs'],paused=paused,test=test)
    if op=='validate':
        return dict(result,version=t['head'])
    if op in ('pause','withdraw'):
        result['warning']='仅停止本地引用，外部操作不会撤销'
        if db.get('norm_link',sha([i,p['rule']]),{}).get('native'):
            result['warning']+='独立文档仍可生效，请核实原件。'
    elif not test['passed']:
        require(not apply,'候选未通过逐项回归，已保留现行版',5)
        return dict(result,status='blocked')
    elif op!='rollback' and cost['decision']!='pass':
        if cost['blockers'] or op=='auto' or p.get('review_digest')!=cost.get('review_digest'):
            if apply:
                check_cost(cost,None)
            return dict(result,status='blocked' if cost['blockers'] else 'review')
    if dry_run:
        return dict(result,status='accepted')
    commit(db,t,v)
    db.put('assessment',t['head'],cost)
    db.put('local',t['head'],True)
    return dict(result,status='accepted')


def recover(db,p,external):
    """仅当当前行为已退化，才逐一找出最近的可用本地策略。由外层预览事务控制提交。"""
    require(set(p)=={'id'},'按目标编号恢复，无须提供外部动作',2)
    i=p['id']
    check=transition(db,p,'validate',external,False)
    alarms=db.get('meter','followup:impact:'+check['version'],{})
    degraded=any(s['decision']=='block' for s in alarms.values())
    require(degraded or not check['test']['passed'],'当前版本未出现退化')
    key=db.need('version',check['version'])['parent']
    seen=set()
    while key:
        require(key not in seen,'恢复链异常')
        seen.add(key)
        version=db.need('version',key)
        require(sha(version)==key and version['id']==i,'恢复来源不一致')
        try:
            result=transition(db,dict(id=i,to=key),'rollback',external,False)
        except Block:
            result=None
        if result and result['test']['passed']:
            return dict(result,recovered=key,failures=check['test']['failures']+
                        (['后续效果退化或成本超限'] if degraded else []))
        key=version['parent']
    raise Block('找不到通过当前全部用例的旧版本，保留现状，请核对失败原因',5)
