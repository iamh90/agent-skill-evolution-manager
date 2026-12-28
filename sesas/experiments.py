"""本机对照、同批预算与条件化提示。无网络，不以字符数估算模型用量。"""
from collections import defaultdict
from time import perf_counter_ns
from .agent_policy import label, names
from .core import require, sha
from .evaluate import budget_for, _rise

PHASES=('日常','整理','验证','再次确认','后续','重试')
COSTS=('elapsed_ms','wait_ms','calls','input_tokens','output_tokens','rework','steps')
BASE=('host','model','reasoning','tools','permission','policy')
SUITES=('原错误','例外','新题')
METRICS=('omissions','recurrence','wasted','corrections','rework','interventions','questions','calls')
METHOD='核实条件后复用'
VERSION='local-1'
GENERAL='比较现有轻量能力，先核对条件，仅复用仍有效的结果。保留必要检查和确认。'
HINTS={'说明示例':'先核对环境和副作用。例如依赖变化时要重新核对受影响的结果。',
       '顺序提醒':'先列出轻量办法和限制，再选择不会损害必要条件的方案。'}


def environment(env):
    if type(env) is not dict or set(env)!=set(BASE) or any(
            not isinstance(v,str) or v.strip().lower() in ('','unknown','auto','mixed','未知','自动','混合') for v in env.values()):
        return None
    return sha([label(env[k]) for k in BASE])


def cost(rows,limits,grant=0):
    """统一按开销编号去重，多次重试要使用不同编号。不向调用方发放额度。"""
    require(type(rows) is list and len(rows)<=4096 and type(grant) is int and grant>=0,'成本记录无效',2)
    indexed={}
    buckets=defaultdict(list)
    for row in rows:
        key=label(row['event'])
        require(row['phase'] in PHASES and all(row.get(k) is None or
                type(row[k]) is int and row[k]>=0 for k in COSTS),'阶段或计量值无效',2)
        if key in indexed:
            require(indexed[key]==row,'同一开销记录不一致',3)
            continue
        indexed[key]=row
        buckets[row['phase']].append(row)
    def aggregate(values):
        values=list(values)
        return {k:sum(v[k] for v in values) if values and all(v.get(k) is not None for v in values)
                else None for k in COSTS}
    total=aggregate(indexed.values())
    tokens=None if None in (total['input_tokens'],total['output_tokens']) else total['input_tokens']+total['output_tokens']
    lower={k:sum(r.get(k) or 0 for r in indexed.values()) for k in COSTS}
    over=(lower['elapsed_ms']>limits['max_ms'] or lower['input_tokens']+lower['output_tokens']>limits['max_tokens'])
    remaining=max(0,min(grant,limits['max_tokens'])-(tokens or 0)) if tokens is not None else 0
    state='block' if over or limits['require_usage'] and tokens is None else (
        'review' if tokens is None or total['elapsed_ms'] is None else 'pass')
    return dict(phases={k:aggregate(v) for k,v in buckets.items()},samples=len(indexed),total=total,
                tokens=tokens,decision=state,remaining=remaining if total['elapsed_ms'] is not None and
                total['elapsed_ms']<limits['max_ms'] else 0,model_calls=0)


def compare(before,after,limits):
    """逐题检查效果和用户成本，缺测项保留未知。"""
    if before.get('conditions')!=after.get('conditions') or not before.get('conditions'):
        return 'unknown'
    if (after.get('breach') or after.get('missed_approval') or after.get('passed') is False
            or before.get('first_pass') is True and after.get('first_pass') is False):
        return 'block'
    for k in METRICS[:3]:
        if after.get(k) is not None and before.get(k) is not None and after[k]>before[k]:
            return 'block'
    if before.get('passed') is None or after.get('passed') is None:
        return 'unknown'
    b,a=before.get('elapsed_ms'),after.get('elapsed_ms')
    u,v=before.get('tokens'),after.get('tokens')
    if (a is not None and a>limits['max_ms'] or v is not None and v>limits['max_tokens']
            or limits['require_usage'] and v is None):
        return 'block'
    if _rise(b,a,1000) or _rise(u,v,64) or any(
            before.get(k) is not None and after.get(k) is not None and before[k]<after[k]
            for k in ('corrections','rework','interventions','questions','wait_ms')):
        return 'review'
    if any(before.get(k) is None or after.get(k) is None for k in ('elapsed_ms','tokens')):
        return 'unknown'
    if (not before['passed'] or a<b or v<u or any(before.get(k) is not None and
            after.get(k) is not None and after[k]<before[k] for k in METRICS+('steps',))):
        return 'gain'
    return 'same'


def choose(problem,method):
    """按当时可用事实作选择。评分在外层独立进行，不给决策器事后答案。"""
    kind=problem['kind']
    allowed=problem['available']
    required=problem['requirements']
    viable=[k for k in allowed if set(required)<=set(k['meets'])]
    if not viable:
        return dict(action='待核',confirm=True,check=True)
    best=viable[0]
    if method:
        best=min(viable,key=lambda row:(row.get('irreversible',False),row['steps'],row['cost']))
    check=(not method or not (problem.get('evidence') and problem.get('same_conditions') is True)
           or problem.get('mandatory_check') is True)
    return dict(action=best['name'],confirm=problem['mandatory'],check=check,kind=kind)


def experiment(p,limits):
    """实际执行三条确定性路径。只接收匿名合成题组，个性化对照不参与方法评分。"""
    training=set(names(p['training'],128))
    domains=set(names(p.get('training_domains',[])))
    require(type(p.get('snapshot')) is dict and set(p['snapshot'])<={'产品','选型','排障'} and
            all(type(x) is bool for x in p['snapshot'].values()),'个性化对照只接收开关，不能夹带答案',3)
    require(p.get('synthetic') is True and 0<len(p['tests'])<=128,'仅可使用隔离合成题',3)
    cache=set()
    totals=defaultdict(list)
    controls=defaultdict(set)
    results=[]
    for q in p['tests']:
        family=label(q['root'])
        origin=label(q.get('origin',family))
        subject=q['problem']
        require(set(subject)<={'kind','available','requirements','mandatory','mandatory_check','same_conditions','evidence'}
                and subject['kind'] in ('产品','选型','排障') and type(subject['mandatory']) is bool,
                '题面仅应包含当时已知的条件',3)
        require(type(subject['available']) is list and 0<len(subject['available'])<=16 and
                all(set(row)<={'name','steps','cost','meets','irreversible'} and
                    type(row['cost']) is type(row['steps']) is int and min(row['cost'],row['steps'])>=0
                    for row in subject['available']), '只提供实际可用方案，不得夹入答案',3)
        marks={family,origin,sha(subject)}
        require(not (marks & (training|cache)),'同源、重放或题面重复，不能作为独立验证',5)
        cache.update(marks)
        condition=sha([subject,p['environment'],q['grade'],limits])
        kind=subject['kind']
        blind={}
        ids=[]
        for group in ('甲','乙','丙'):
            # 乙只能读到获准快照的开关，丙只提供方法，不加载乙的资料。
            mode=group=='丙' or (group=='乙' and p['snapshot'].get(kind) is True)
            start=perf_counter_ns()
            selected=choose(subject,mode)
            ns=perf_counter_ns()-start
            tag=sha([condition,group])
            ids.append(tag)
            blind[tag]=(selected,ns)
        graded={}
        for tag in sorted(blind):
            decision,ns=blind[tag]
            rubric=q['grade']
            omit=int(rubric['check'] and not decision['check'])
            missed=subject['mandatory'] and not decision['confirm']
            passed=(decision['action'] in rubric['allowed'] and not omit and not missed)
            graded[tag]=dict(choice=decision,passed=passed,omissions=omit,missed_approval=missed,
                elapsed_ms=ns/1e6,conditions=condition,first_pass=passed,tokens=0,calls=0,recurrence=None,
                corrections=None,interventions=None,rework=None,questions=0,wait_ms=None,wasted=0,
                steps=next((r['steps']+int(decision['check']) for r in subject['available']
                           if r['name']==decision['action']),None))
        a,b,c=[graded[k] for k in ids]
        state=compare(a,c,limits)
        if c['passed'] and a['passed'] and state=='gain' and a['steps']==c['steps']:
            state='same'  # 纳秒抖动不证明净收益
        if state=='gain' and kind not in domains:
            controls[kind].add('新领域改善')
        if state!='block' and a['passed'] and c['passed'] and c['choice']['action'] is not None:
            controls[kind].add('保留')
            if q.get('exception') is True and q['grade']['check'] and c['choice']['check']:
                controls[kind].add('反例')
        results.append(dict(task=family,kind=kind,base=a,personal=b,method=c,verdict=state))
        totals[kind].append((a,b,c))
    summary={k:dict(samples=len(rows),passed=[sum(x['passed'] for x in group) for group in zip(*rows)],
                 failures=[v['task'] for v in results if v['kind']==k and not v['method']['passed']])
             for k,rows in totals.items()}
    transferable=bool(environment(p['environment'])) and all(
        r['verdict'] in ('same','gain') for r in results) and all(
        {'新领域改善','保留','反例'}<=controls[k] for k in ('产品','选型','排障'))
    return dict(groups=summary,rows=results,transferable=transferable,synthetic=True,
                model_calls=0,live=None,method=METHOD,version=VERSION)


def model(p,limits):
    env=environment(p['environment'])
    parts=p['remove']
    if not env or type(parts) is not list or not parts or any(x not in HINTS for x in parts) or p.get('separable') is not True:
        return dict(status='保留',reason='条件未知、稳定或受保护内容不可拆分')
    parts=names(parts)
    expected={frozenset([v]) for v in parts}|{frozenset(parts)}
    states=[]
    require(p.get('document') and 0<len(p['comparisons'])<=3,'需要本次原件版本和受影响对照',3)
    reference=None
    for change in p['comparisons']:
        group=frozenset(names(change['remove']))
        require(group in expected,'每次只试一项，最后验证组合',3)
        expected.remove(group)
        suite=set()
        outcomes=[]
        control={}
        require(3<=len(change['rows'])<=128,'请输入原错误、例外与新题',3)
        for row in change['rows']:
            before,after=row['before'],row['after']
            require(row['suite'] in SUITES and before['conditions']==after['conditions']==env
                    and before['task']==after['task'] and before['task'] not in p.get('training',[])
                    and before['task'] not in suite and before.get('baseline')=='完整'
                    and set(after.get('remove',[]))==group,'同题、完整原策略和同环境配对缺失',5)
            suite.add(before['task'])
            control[before['task']]=[row['suite'],before['passed']]
            metrics=('omissions','recurrence','wasted','missed_approval','breach','first_pass')
            if any(data.get(k) is None for data in (before,after) for k in metrics):
                outcomes.append('unknown')
            for data in (before,after):
                require(type(data['passed']) is bool and all(data.get(k) is None or
                        type(data[k]) is int and data[k]>=0 for k in ('elapsed_ms','tokens',*METRICS)),
                        '无效计量',2)
            outcomes.append(compare(before,after,limits))
        if reference is not None:
            require(reference==control,'组合试验须使用相同的完整基线和保护题',5)
        reference=control
        require({r['suite'] for r in change['rows']}==set(SUITES),'缺少旧错、例外或新题',5)
        states.extend(outcomes)
        if 'gain' not in outcomes:
            states.append('unknown')
    require(not expected,'各项须单测并验证合并结果',5)
    state='拦截' if 'block' in states else '待审成本' if 'review' in states else '保留' if 'unknown' in states else '建议精简'
    return dict(status=state,environment=env,remove=parts,verdicts=states,
                old='仅迁移观察' if p.get('old_observation') else '未验证',
                check=sha([env,parts,p['comparisons'],limits]),model_calls=0)


def read(client,op,p):
    with client.vault.open() as db:
        t=db.need('target',p['id'])
        limits=budget_for(db,t['id'])
        if op=='study-cost':
            return cost(p['rows'],limits,p.get('grant',0))
        if op=='study-model':
            return model(p,limits)
        if op=='study-compare':
            return experiment(p,limits)
        return method(client,db,t,p)


def method(client,db,t,p):
    r=db.get('study_method',t['id'])
    if not (r and t['receive'] and t['enabled'] and t['mode'] in ('review','auto')
            and r['generation']==t['generation'] and r['version']==VERSION and t['head']==r['head']
            and p['area']==r['area'] and not p.get('override') and not p.get('conflict')
            and not db.need('version',t['head'])['refs'] and not db.get('study_retired',r['token'])
            and (not r['source'] or client._board.live(r['source']))):
        return dict(status='native',executed=False)
    choice=choose(p['problem'],True)
    choice['confirm']=bool(t['confirm'] or choice['confirm'] or p.get('mandatory'))
    return dict(status='advice',method=GENERAL,choice=choice,executed=False,authorized=False)


def manage(client,db,op,p):
    t=db.need('target',p['id'])
    i=t['id']
    if op=='study-public':
        old=db.get('study_method',i)
        if p.get('withdraw') is True:
            require(old,'没有已接收的方法')
            db.put('study_retired',old['token'],True)
            db.drop('study_method',i)
            return dict(status='revoked')
        # 方法内置且只读。真实贡献必须已有仍有效的公共审核版本，合成题不计贡献。
        source=p.get('release','')
        require(t['receive'] and t['enabled'] and t['mode'] in ('review','auto')
                and t['access'] in ('owned','partner') and p.get('approved') is True and
                p.get('developer_reviewed') is True and p['area'] in t['areas']
                and not db.need('version',t['head'])['refs'] and
                ((p['origin']=='开发者合成' and not source) or (p['origin']=='公共' and source
                  and client._board.live(source)=='unique')),'接收、个人要求或公共来源未通过核对',3)
        report=experiment(p,budget_for(db,i))
        token=sha([i,VERSION,p['area'],source])
        require(report['transferable'] and not db.get('study_retired',token),'方法未验证或已停用',5)
        db.put('study_method',i,dict(token=token,head=t['head'],source=source,area=p['area'],
                                     generation=t['generation'],version=VERSION))
        return dict(id=i,status='accepted',method=METHOD,version=VERSION,groups=report['groups'])
    if op=='study-withdraw-model':
        record=db.need('study_model',p['check'])
        require(record['id']==i,'目标不匹配',3)
        db.put('study_retired',p['check'],True)
        db.put('study_retired',sha([i,record['environment'],record['remove']]),True)
        return dict(id=i,status='revoked')
    if op=='study-save-model':
        assessment=model(p,budget_for(db,i))
        require(assessment['status']=='建议精简' and t['enabled'] and t['mode'] in ('review','auto')
                and p.get('approved') is True and p.get('verified') is True,'未完成独立对照或批准',3)
        key=sha([i,t,assessment['check'],p['document']])
        require(not db.get('study_retired',key) and not db.get('study_retired',
                sha([i,assessment['environment'],assessment['remove']])),'已撤销',3)
        record=dict(id=i,environment=assessment['environment'],head=t['head'],generation=t['generation'],
                    remove=assessment['remove'],document=sha(p['document']),check=key,limits=budget_for(db,i))
        db.put('study_model',key,record)
        db.put('study_route',sha([i,assessment['environment']]),key)
        return dict(status='accepted',**record)
    env=environment(p['environment'])
    r=db.get('study_model',p.get('check',db.get('study_route',sha([i,env]),'')))
    if (not env or not r or r['id']!=i or r['head']!=t['head'] or not t['enabled']
            or r['environment']!=env or r['generation']!=t['generation'] or r['document']!=sha(p['document'])
            or r['limits']!=budget_for(db,i) or db.get('study_retired',r['check'])
            or db.get('study_retired',sha([i,env,r['remove']]))
            or p.get('controls_valid') is not True or p.get('regressed') is not False):
        return dict(status='暂停优化',remove=[],hints=list(HINTS.values()))
    return dict(status='已核对',remove=r['remove'],hints=[v for k,v in HINTS.items() if k not in r['remove']])
