"""过程复盘。解释、归因、评估与授权分开，所有写入经原分区预览事务。"""
from collections import Counter
from graphlib import TopologicalSorter, CycleError
import re

from .agent_policy import names, note
from .agent_versions import transition
from .coordination import label
from .core import require, sha, Block
from .retrospective import decision, necessity

ACTIONS=('维持现状','引用复用','纠正执行','补测试','调整入口','删除','精简','合并','迁移','修订','新增')
LEVELS=('逻辑推断','场景推演','历史记录','隔离实测','真实使用')
STATE={'同意':'方向采纳','采纳':'方向采纳','通过':'方向采纳','批准执行':'执行请求',
       '拒绝':'拒绝','不采用':'拒绝','等等':'暂缓','暂缓':'暂缓','先不改':'暂缓','撤回':'撤回'}


def annotate(client,p):
    """本次文档与选区由宿主绑定，批注文字永远不构成批准。"""
    task=label(p['task'])
    choices=p['items']
    require(type(choices) is list and 0<len(choices)<=50,'请逐条提交批注',2)
    seen=Counter(x['fragment'] for x in choices)
    out=[]
    for x in choices:
        k=label(x['fragment'])
        version=x['version'] if re.fullmatch('[a-f0-9]{32}',x['version']) else label(x['version'])
        action=label(x['action'])
        scope=label(x['scope'])
        text=x.get('text','').strip(' 。')
        condition=label(x.get('condition','无'))
        ref=p.get('current',{}).get(k)
        intent=STATE.get(text,'未表态')
        if text and text not in STATE:
            d=decision(dict(task=task,text=text))
            if d['intent'] in ('咨询','解释','比较'):
                intent='询问'
            elif re.match('因为|理由是|原因是',text):
                intent='补充原因'
            elif re.search('先看|先审|不要写|不改文件|禁止写',text):
                intent='只看'
            elif re.search('暂缓|下次再|晚些|稍后',text):
                intent='暂缓'
            elif re.search('不同意|拒绝|不采纳',text):
                intent='拒绝'
            elif re.search('同意执行|批准执行|可以执行',text):
                intent='执行请求'
            else:
                intent=d['intent']
        binding=sha([client.vault.owner,task,k,version,action,scope,condition,x.get('proposal')])
        reason=None
        if seen[k]>1 or x.get('ambiguous') or x.get('conflict'):
            reason='指代或决定冲突'
        elif ref!=version:
            reason='版本变化或缺失'
        elif p.get('review_only') is not False:
            reason='仅审阅'
        elif intent!='执行请求':
            reason=intent
        elif condition!='无' and p.get('met',{}).get(condition) is not True:
            reason='条件未满足'
        elif p.get('approved',{}).get(k)!=binding:
            reason='缺少逐项批准'
        out.append(dict(fragment=k,intent=intent,binding=binding,reason=reason,ready=not reason,
                        keep_task=intent!='撤回',executed=False))
    return dict(items=out,task=task,roots=1,explain_first=[x['fragment'] for x in out if x['intent']=='询问'])


def causes(f):
    keys=('covered','read','timely','available','planned','executed','verified','ambiguous',
          'misread','changed','harm','combined','conflict','temporary')
    require(set(f)<=set(keys) and all(v is None or type(v) is bool for v in f.values()),'各环节需提供独立事实',2)
    found=[]
    for key,result in [('ambiguous','表述不清'),('misread','误读'),('changed','目标变化'),
                       ('conflict','冲突'),('temporary','临时尝试')]:
        if f.get(key):
            found.append(result)
    if f.get('available') is False:
        found.append('环境')
    if f.get('covered') is False:
        found.append('缺失')
    elif f.get('covered'):
        if f.get('read') is False or f.get('timely') is False:
            found.append('漏读')
        elif f.get('read') and f.get('available') and f.get('timely'):
            if f.get('executed') is False or f.get('planned') is False:
                found.append('未执行')
            elif f.get('executed') and f.get('verified') is False:
                found.append('验收遗漏')
            elif f.get('executed') and f.get('verified') and f.get('harm'):
                found.append('组合有害' if f.get('combined') else '方案有害')
    if not found and all(f.get(k) is True for k in keys[:6]) and f.get('harm') is False:
        found.append('已执行有效')
    return found or ['待核']


def evaluate_options(p):
    reasons=causes(p['facts'])
    routing={'目标变化':'核对新旧条件','组合有害':'拆分验证组合','方案有害':'复核原方案','待核':'补事实'}
    next_steps=[routing.get(r,necessity({'cause':r})['action']) for r in reasons]
    options=p.get('options',[])
    names([v['action'] for v in options])
    safe={'维持现状':(0,0)}
    discarded={}
    for option in options:
        k=option['action']
        require(k in ACTIONS and k!='维持现状','未知方案',2)
        if (option.get('protected') is not True or option.get('verified') is not True
                or option.get('enough') is not True or option.get('regression') is not False):
            discarded[k]='保护条件、依据或正反例不足'
        elif k=='新增' and reasons!=['缺失']:
            discarded[k]='不能靠新条款纠正执行或环境问题'
        elif any(r in reasons for r in ('待核','临时尝试','环境','目标变化','冲突','误读')):
            discarded[k]='先核对原因或新条件'
        else:
            quality,gain=option['quality'],option['net_steps']
            require(type(quality) is type(gain) is int,'质量与净节省请提供实测整数',2)
            if quality<0 or (not quality and gain<=0):
                discarded[k]='没有净收益'
            else:
                safe[k]=(quality,gain)
    best=max(safe,key=lambda k:(safe[k],-ACTIONS.index(k)))
    for k in ACTIONS:
        if k!=best and k not in discarded:
            discarded[k]='未提供验证依据' if k not in safe else '收益较低或改动范围较大'
    return dict(causes=reasons,next=next_steps,preferred=best,rejected=discarded,
                recovery='退化时停用本次变更，复验原版本及现有批准后恢复',executed=False)


def combinations(p):
    """按依赖顺序检查本次能否复用。前置条件、版本和权限都参与匹配。"""
    rows=p['steps']
    require(type(rows) is list and len(rows)<=128,'步骤过多',2)
    index={label(r['id']):r for r in rows}
    require(len(index)==len(rows),'步骤编号重复',2)
    graph={k:names(r.get('needs',[])) for k,r in index.items()}
    require(all(set(v)<=index.keys() for v in graph.values()),'缺少前置步骤',3)
    try:
        order=list(TopologicalSorter(graph).static_order())
    except CycleError:
        return dict(status='blocked',reason='循环依赖')
    seen={}
    run=[]
    reuse={}
    extra=[]
    touched=set(p.get('changed',[]))
    for k in order:
        r=index[k]
        if touched.intersection(graph[k]):
            touched.add(k)
        if r.get('design') and p.get('scope')=='错字' and not r.get('required'):
            continue
        if r.get('new'):
            extra.append(k)
        keys=('check','input','version','conditions','permission')
        sig=sha([r.get(j) for j in keys])
        if (k not in touched and sig in seen and not r.get('required') and not r.get('side_effect')
                and r.get('valid') is True):
            reuse[k]=seen[sig]
        else:
            run.append(k)
            if all(r.get(j) for j in keys) and r.get('valid') is True and r.get('passed') is True and not (
                    r.get('required') or r.get('side_effect')):
                seen[sig]=k
    modes=p.get('groups',{})
    harms=[]
    if set(modes)=={'原流程','单甲','单乙','联合'}:
        harms=[k for k,v in modes.items() if v is False and modes['原流程'] is True]
    return dict(order=order,run=run,reuse=reuse,added=extra,affected=sorted(touched),
                extra_ms=sum(index[k]['ms'] for k in extra) if all('ms' in index[k] for k in extra) else None,
                attribution='组合有害' if harms==['联合'] else '对照不足' if not harms else '逐项复核',
                harms=harms,executed=False)


def trace(client,db,p):
    """只记录已登记候选的匿名决策依据。不把复盘结果写回训练数据。"""
    rid=p['rule']
    r=db.get('rule',rid) or db.need('topic',rid)
    t=db.need('target',p['id'])
    require(r['origin']==t['id'] and t['enabled'] and t['mode'] in ('review','suggest','auto')
            and p.get('authorized') is True and not db.get('ban',rid),'需要单独授权且候选仍有效',3)
    evidence=p['level']
    require(evidence in LEVELS and p['source'] in ('用户明说','观察行为','系统推测','仅现文')
            and p['operation'] in ACTIONS,'证据类别或行动无效',2)
    fields=('problem','goal','available','tried','correction','veto','decision','result','omitted','protect',
            'cost','limits','means','alternative','counter','verify','untested','next','audience','primary',
            'secondary','floor','exception','prior_condition','new_condition')
    facts={k:note(p[k]) for k in fields if p.get(k)}
    if p['source'] in ('仅现文','系统推测','观察行为'):
        for k in ('veto','decision','primary','secondary'):
            facts.pop(k,None)
    root=sha(label(p['task']))
    root=db.get('root_link',root,root)
    require(not db.get('blind_root',root),'保留用例不能混作学习材料',5)
    when=date_value(p.get('date',client.today().isoformat()))
    require(when<=client.today(),'不能以未来样本作为依据',3)
    boundary=p.get('authority','先看')
    require(boundary in ('先看','用户决定','自行选择'),'决定权不明确',3)
    valid=(evidence in LEVELS[-2:] and p.get('conflict') is False and p.get('current') is True
           and p['source'] not in ('仅现文','系统推测') and p.get('whole') is True)
    row=dict(id=t['id'],rule=rid,version=t['head'],root=root,area=r['area'],level=evidence,
             source=p['source'],date=when.isoformat(),action=p['operation'],facts=facts,authority=boundary,
             status='可复核' if valid else '待核',authorized=False)
    history=db.get('study_trace',rid,[])
    if row not in history:
        require(len(history)<128,'请分批审阅已积累的决策依据',3)
        history.append(row)
        db.put('study_trace',rid,history)
    return dict(rule=rid,changes=len(history),samples=len({x['root'] for x in history}),**{'latest':row})


def date_value(s):
    from datetime import date
    return date.fromisoformat(s)


def placement(p):
    scope=p['scope']
    require(scope in ('本次','个人资料','项目','技能','专项','全局'),'范围无效',2)
    cross=p.get('projects',1)>1
    destination='工具专项' if cross and p.get('tool') and scope not in ('项目','技能','个人资料','本次') else scope
    if scope=='全局' and not (p.get('mandatory') or p.get('early') or p.get('frequent')) and destination==scope:
        destination='专项'
    early=bool(p.get('early') or destination in ('工具专项','专项') and cross)
    return dict(scope=scope,destination=destination,entry=early,
                suggest_only=destination not in ('专项','项目') or not p.get('writable') or cross,
                related=names(p.get('related',[])),executed=False)


def priority(p):
    # 只依据本次可验证的目标顺序。未给主次关系时不靠字数作决定。
    audience=label(p['audience'])
    options=p['choices']
    require(type(options) is list and 1<=len(options)<=32,'候选数量不符',2)
    floor=set(names(p.get('floor',[])))
    primary=set(names(p.get('primary',[])))
    secondary=set(names(p.get('secondary',[])))
    if not primary or p.get('basis') not in ('用户明确','可核实条件'):
        return dict(audience=audience,choice=None,status='待核')
    accepted=[]
    rejected=[]
    for choice in options:
        goals=set(names(choice['meets']))
        key=label(choice['id'])
        if choice.get('verified') is not True or not (floor|primary)<=goals:
            rejected.append(key)
        else:
            accepted.append((len(goals&secondary),key))
    return dict(audience=audience,choice=max(accepted,key=lambda x:x[0])[1] if accepted else None,
                rejected=rejected,executed=False)


def request(client,op,p,apply,digest):
    if op=='study-route':
        require(not apply,'仅核对适用的策略，不修改原件',3)
        from .experiments import manage
        with client.vault.open() as db:
            return manage(client,db,op,p)
    if op=='study-goal':
        require(not apply,'目标准备不修改配置',2)
        return priority(p)
    if op=='study-move':
        # 写回、逆补丁、并发保护与撤销共用 norm-move 的唯一事务。
        if 'topics' in p:
            from .standards import topic
            lib=client.standards
            require(lib and p['file'] in lib.sources and 'lines' not in p,'请绑定原件并按主题一起预览',3)
            docs,_=lib.load([p['file']])
            requested=set(names(p['topics']))
            matches=[r for r in lib.entries(docs) if topic(r['norm']) in requested]
            require({topic(r['norm']) for r in matches}==requested,'待迁移的关联条款不全',3)
            p=dict(p,lines=[r['pos']+1 for r in matches])
            del p['topics']
        return client.request('norm-move',p,apply=apply,digest=digest)
    if op in ('study-review','study-combine','study-decisions','study-place','study-history',
              'study-cost','study-compare','study-model','study-method'):
        require(not apply,'评估与判断不授予执行权限',3)
        if op=='study-decisions':
            return annotate(client,p)
        if op=='study-history':
            with client.vault.open() as db:
                history=db.get('study_trace',p['rule'],[])
                rule=db.get('rule',p['rule']) or db.get('topic',p['rule'],{})
                proof=rule.get('proof',{})
                return dict(items=history,samples=len({x['root'] for x in history}),
                            linked_tasks=len(proof),versions=sorted({x['snapshot'] for x in proof.values() if x.get('snapshot')}),
                            before_removal=rule.get('counterexample'),verify=rule.get('verify'),
                            risks=sorted({x['facts'][k] for x in history for k in ('problem','protect','exception')
                                          if k in x['facts']}))
        if op in ('study-review','study-combine','study-place'):
            return {'study-review':evaluate_options,'study-combine':combinations,'study-place':placement}[op](p)
        from .experiments import read
        return read(client,op,p)
    def run(db):
        if op=='study-trace':
            return trace(client,db,p)
        if op=='study-handoff':
            k=sha([label(p['task']),label(p['handoff'])])
            done=db.get('study_handoff',k)
            valid=(p.get('signal')=='约定按钮' or p.get('signal') in ('交还控制','继续原任务','交还给智能体'))
            resume=bool(not done and valid and p.get('verified') is True)
            if resume:
                db.put('study_handoff',k,True)
            return dict(resume=resume,keep_task=True,executed=False)
        if op=='study-adopt':
            choice=annotate(client,p)
            results=[]
            for x,item in zip(choice['items'],p['items']):
                if x['ready'] and item['action']=='采用' and item['scope']=='本项目':
                    target=db.need('target',p['id'])
                    rid=item['proposal']
                    if sha([target['head'],rid,db.get('rule',rid)])[:32]!=item['version']:
                        x.update(ready=False,reason='提案或版本已变化')
                    else:
                        # 先在无副作用的视图复测，再由本次逐项批准的事务写入。
                        try:
                            payload=dict(id=p['id'],rule=rid)
                            trial=transition(db,payload,'enable',client._external,False,dry_run=True)
                        except Block:
                            trial={'status':'blocked'}
                        if trial['status']=='accepted':
                            result=transition(db,payload,'enable',client._external,apply)
                            require(result['status']=='accepted','成本或效果已改变，请重新预览',3)
                            x.update(version=result['version'],planned=True)
                        else:
                            x.update(ready=False,reason='待复验或需另审成本')
                results.append(x)
            return dict(items=results,roots=1)
        if op in ('study-save-model','study-route','study-withdraw-model','study-public'):
            from .experiments import manage
            return manage(client,db,op,p)
        raise Block('未识别的复盘操作',2)
    return client.vault.change(op,p,run,apply,digest)
