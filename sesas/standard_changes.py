"""规范提案和独立恢复。文件能力由可信接入方传入，预览和执行共用同一验证路径。"""
from contextlib import ExitStack
from difflib import unified_diff
from pathlib import Path
import os
import re
import tempfile
from time import perf_counter_ns

from . import agent_versions as versions
from .agent_learning import evidence, attributed, feedback, organize
from .agent_policy import ACTIVE, applies, label
from .core import Block, require, sha, uid
from .evaluate import compare_host
from .standards import (Library, Source, parse, encode, diagnose, normalized, topic, suggest,
                        exception, selected, URGENCY, MAX_BYTES)

READ={'norm-audit','norm-lookup','norm-diagnose','norm-history','norm-candidates'}
WRITE={'norm-adopt','norm-compact','norm-revise','norm-move','norm-undo','norm-retire'}
# 不从原文生成可执行代码。入口只引用当前资料库内仍有效的批准项。
EFFECTS={
    'format':{'brief':'仅保留首行','list':'改为列表','json':'结构化输出'},
    'workflow':{'dedupe':'去掉重复行','sort':'排序','strip':'整理空白','number':'编号','reverse':'倒序'},
    'check':{'unique':'检查重复行','nonempty':'检查空结果','numbered':'检查编号'},
}


def describe(rule):
    kind=rule['key']
    if kind=='layout':
        from .signals import LABELS
        return LABELS.get(rule.get('value'),'')
    choices=EFFECTS.get(kind,{})
    value=rule.get('value')
    if kind=='workflow':
        return '再'.join(choices[k] for k in value)
    if isinstance(value,str):
        return choices.get(value,'')
    return ''


def eligible(db,t,rid,r):
    if not r or r.get('portable') or r.get('bridge') or r.get('public') or not versions.allowed(db,t,rid,r):
        return False
    if r['scope']=='personal' and r['origin']!=t['id']:
        return False
    info=evidence(db,r)
    return info['eligible'] and (info['explicit'] or info['tasks']>=t['minimum'])


def placement(lib,docs,t,r,p):
    count=r['tasks']
    important,early=p.get('important',False),p.get('early',False)
    require(type(important) is bool and type(early) is bool,'重要程度与读取时机需为明确状态',2)
    hint=suggest(r['scope'],count,important,early)
    if r['scope']=='personal' and t['kind']!='skill':
        hint='project'
    area=r['area']
    locations=[]
    for k,src in lib.sources.items():
        if lib.match(k,area['scene']) and (src.scope==hint or
            (hint=='topic' and src.scope=='project') or
            (hint=='project' and src.scope=='topic' and src.scene==area['scene'])):
            locations.append(k)
    if r.get('work_scope'):
        hint=r['work_scope']
        locations=[k for k in locations if lib.sources[k].scope==hint]
    effect=describe(r)
    existing=[]
    wanted=topic(normalized(effect or str(r.get('value',''))))
    for entry in lib.entries(docs):
        if lib.match(entry['file'],area['scene']) and (wanted in entry['norm'] or
                (r['key']=='format' and r['value']=='brief' and
                 re.search('结论|简短|简洁|首行|明细|全文|摘要',entry['body']))):
            existing.append(dict(file=entry['file'],line=entry['pos']+1,ref=entry['ref']))
    return dict(scope=hint,files=locations,existing=existing,effect=effect,
                reason='先复用已有要求或核实冲突' if existing else
                       '只提供建议，无法确定性验证该行为' if not effect else
                       '请先绑定合适范围的文件' if not locations else '可预览')


def _read(client,op,p):
    lib=client.standards
    if op=='norm-lookup':
        from .native import lookup
        return lookup(client,p)
    if op=='norm-diagnose':
        return diagnose(lib,p)
    if op=='norm-audit':
        require(set(p)<={'limit'},'只读检查不接受修改要求',2)
        limit=p.get('limit',32768)
        require(type(limit) is int and 1<=limit<=MAX_BYTES,'加载量上限无效',2)
        docs,reads=lib.load()
        alerts=lib.audit(docs,client.today(),limit)
        with client.vault.open() as db:
            for _,link in db.rows('norm_link'):
                if link.get('native') and not link.get('stopped'):
                    from .native import state
                    reason=state(lib,docs,link)
                    if db.get('ban',link['rule']) or db.get('block',link['slot']):
                        reason='库内已停用，独立正文仍须核实'
                    if reason!='一致':
                        alerts.append(dict(reason=reason,file=link['file'],ref=link['slot']))
                    continue
                if link['file'] in docs and (link.get('stopped') or not lib.active(link)
                        or db.get('ban',link['rule']) or db.get('block',link['slot'])):
                    if link['slot'] in docs[link['file']]['slots']:
                        alerts.append(dict(reason='系统引用已失效',file=link['file'],ref=link['slot']))
        return dict(alerts=alerts,reads=reads,files=len(docs),
                    context_bytes=sum(len(d['raw'] or b'') for d in docs.values()))
    with client.vault.open() as db:
        t=db.need('target',p['id'])
        if op=='norm-history':
            return dict(items=[dict(change=k,action=e['action'],files=list(e['patches']),
                        version=e['version'],date=e['date'],impact=db.get('norm_impact',k),
                        undone=bool(db.get('norm_undone',k)),current=all(db.get('norm_head',f)==k for f in e['patches']))
                        for k,e in db.rows('norm_event') if e['id']==t['id']])
        docs,reads=lib.load()
        items=[]
        for rid,r in db.rows('rule'):
            if eligible(db,t,rid,r) and rid not in db.need('version',t['head'])['refs']:
                from .native import option
                items.append(dict(rule=rid,area=r['area'],tasks=r['tasks'],native_option=option(t,r),
                                  **placement(lib,docs,t,r,p)))
        return dict(items=items,reads=reads)


def _append(rows,text,nl):
    if rows and not rows[-1].endswith('\n'):
        rows[-1]+=nl
    rows.append(text+nl)


def _adopt(db,t,p,lib,docs):
    rid=p['rule']
    r=db.need('rule',rid)
    require(eligible(db,t,rid,r),'没有可采用的有效证据或权限',3)
    info=placement(lib,docs,t,r,p)
    if info['existing'] or not info['effect'] or not info['files']:
        return {},info
    k=p['file']
    require(k in info['files'],'不能扩大适用范围或跨场景写回',3)
    slot=sha([t['id'],rid])
    require(not db.get('norm_link',slot) and not any(slot in d['slots'] for d in docs.values()),
            '此规范已登记，请先核对原引用',3)
    a=r['area']
    doc=docs[k]
    rows=list(doc['rows'])
    # 可撤销经验正文仅在个人库保存。原生文件中的入口在缺少当前授权时没有独立效力。
    line=(f"- 仅在「{a['domain'] or '通用'} / {a['ability']} / {a['scene']}」开始前，"
          f"为「{t['id']}」查阅自进化系统的有效条款〔规范 {slot}〕，不可用时沿用原做法。")
    if doc['headings'] and doc['headings']!=('按场景查阅',):
        _append(rows,'# 按场景查阅',doc['nl'])
    _append(rows,line,doc['nl'])
    return {k:encode(doc,rows)},dict(info,slot=slot,exceptions=r['except'],rule=rid)


def _compact(lib,docs,p):
    primary=p['file']
    require(primary in docs,'未绑定权威文件',3)
    eligible_files={primary,*p.get('others',[])}
    require(eligible_files<=docs.keys(),'未绑定去重目标',3)
    def key(r):
        return (r['scope'],r['scene'],r['section'],r['norm'])
    rows=[r for r in lib.entries(docs) if r['file'] in eligible_files and r['simple'] and not r['protected']]
    primary_rows={key(r) for r in rows if r['file']==primary}
    seen=set()
    drop={}
    for r in sorted(rows,key=lambda r:r['file']!=primary):
        token=key(r)
        if token in seen and token in primary_rows:
            drop.setdefault(r['file'],set()).add(r['pos'])
        seen.add(token)
    changes={}
    for k,positions in drop.items():
        doc=docs[k]
        kept=[line for j,line in enumerate(doc['rows']) if j not in positions]
        if k!=primary:
            src=lib.sources[k].path
            dst=lib.sources[primary].path
            # 跨文件去重必须保证剩余原文能在同一时机到达。
            require(src.parent==dst.parent and re.fullmatch(r'[\w.-]+\.md',dst.name),'引用位置不明确',3)
            link=f'- 事前查阅 [规范]({dst.name})。'
            if link not in (s.rstrip() for s in kept):
                first=min(positions)
                kept.insert(first,link+doc['nl'])
        changes[k]=encode(doc,kept)
    return changes,dict(removed=sum(map(len,drop.values())),authority=primary)


def _revise(lib,docs,p):
    k=p['file']
    doc=docs[k]
    row=next((r for r in lib.entries({k:doc}) if r['pos']+1==p['line']),None)
    require(row and row['simple'] and not row['protected'],'该条只支持人工核对',3)
    rows=list(doc['rows'])
    old=rows[row['pos']]
    new='- '+row['norm'].replace(',','，').replace(';','；')+'。'+old[len(old.rstrip('\r\n')):]
    if len(new.encode())>=len(old.encode()):
        return {},dict(reason='没有精简收益')
    rows[row['pos']]=new
    return {k:encode(doc,rows)},dict(reason='只缩短已核准同义句式')


def _move(lib,docs,p):
    a,b=p['file'],p['target']
    src,dst=lib.sources[a],lib.sources[b]
    scene=src.scene
    require({src.scope,dst.scope}=={'project','topic'} and scene==dst.scene!='*'
            and src.path.parent==dst.path.parent,'仅能在同一项目、同一明确场景内拆分或归并',3)
    split=src.scope=='project'
    name=(dst if split else src).path.name
    require(re.fullmatch(r'[\w.-]+\.md',name),'请使用可直接定位的文件名',3)
    link=f'- 在「{scene}」开始前查阅 [专项]({name})。'
    positions=p['lines']
    require(type(positions) is list and positions and all(type(x) is int and x>0 for x in positions)
            and len(positions)==len(set(positions)),'请核对原文行号',2)
    chosen={x-1 for x in positions}
    indexed={r['pos']:r for r in lib.entries({a:docs[a]})}
    require(chosen<=indexed.keys() and all(indexed[n]['simple'] and not indexed[n]['protected']
            and not indexed[n]['section'] and not URGENCY.search(indexed[n]['body']) for n in chosen)
            and not any(line.startswith('#') for line in docs[b]['rows']),
            '不移动强制、复杂、受保护或有章节依赖的要求',3)
    left=[line for i,line in enumerate(docs[a]['rows']) if i not in chosen]
    right=docs[b]['rows'].copy()
    if split:
        if len(chosen)<3:
            return {},dict(reason='少量条款保留原位')
        if link not in (line.rstrip() for line in left):
            left.insert(min(chosen),link+docs[a]['nl'])
    else:
        require(not any(x.strip() for x in left) and any(line.rstrip()==link for line in right),
                '专项还有其他内容或原入口不存在',3)
        right=[line for line in right if line.rstrip()!=link]
    for pos in sorted(chosen):
        _append(right,docs[a]['rows'][pos].rstrip('\r\n'),docs[b]['nl'])
    return {a:encode(docs[a],left),b:encode(docs[b],right)},dict(reason='拆分专项' if split else '归并专项')


def _summary(lib,docs):
    rules=set()
    count=0
    for r in lib.entries(docs):
        if re.fullmatch(r'事前查阅 \[规范\]\([\w.-]+\.md\)。',r['body']):
            continue
        scope='project' if r['scope']=='topic' else r['scope']
        rules.add((scope,r['scene'],r['section'],r['norm'],r['protected']))
        count+=1
    return rules,dict(clauses=count,duplicates=count-len(rules),
                      context_bytes=sum(len(d['raw'] or b'') for d in docs.values()),
                      entry_bytes=sum(len(doc['raw'] or b'') for k,doc in docs.items()
                                      if lib.sources[k].scope!='topic'))


def _inverse(doc,new):
    # 所有允许的操作都保留未动行的顺序。避免大量相同行的二次比较，
    # 也避免把只增加换行的私人末行写入恢复记录。
    old,after=doc['rows'],new['rows']
    from collections import defaultdict,deque
    positions=defaultdict(deque)
    for i,line in enumerate(old):
        positions[line].append(i)
    edits=[]
    i=j=0
    for y,line in enumerate(after):
        matches=positions[line]
        while matches and matches[0]<i:
            matches.popleft()
        if matches:
            x=matches.popleft()
            if x>i or y>j:
                edits.append([j,y,old[i:x]])
            i,j=x+1,y+1
        elif i==len(old)-1 and i>=0 and old[i]+doc['nl']==line:
            edits.append([j,y+1,None])
            i,j=i+1,y+1
    if i!=len(old) or j!=len(after):
        edits.append([j,len(after),old[i:]])
    return edits


def _line_id(text):
    return sha(text.rstrip('\r\n'))


def _anchors(doc,edits):
    # 只保存变更后片段与相邻位置的指纹，未修改的原文不进入历史。
    rows=doc['rows']
    return [dict(lines=[_line_id(s) for s in rows[start:end]],
                 left=_line_id(rows[start-1]) if start else None,
                 right=_line_id(rows[end]) if end<len(rows) else None)
            for start,end,_ in edits]


def _locate(rows,patch):
    """中间变更只允许唯一定位，依赖有交叉或歧义则整批退出。"""
    anchors=patch.get('anchors')
    require(anchors and len(anchors)==len(patch['reverse']),'缺少定位依据，不能跨版本恢复',3)
    marks=[_line_id(s) for s in rows]
    positions={}
    for j,f in enumerate(marks):
        positions.setdefault(f,[]).append(j)
    resolved=[]
    for (_,_,original),anchor in zip(patch['reverse'],anchors):
        seq=anchor['lines']
        length=len(seq)
        if seq:
            candidates=positions.get(seq[0],[])
            require(len(candidates)*length<=50000,'重复片段过多，需核对依赖',3)
            hits=[j for j in candidates if marks[j:j+length]==seq]
        else:
            hits=[j for j in range(len(rows)+1)
                  if (marks[j-1] if j else None)==anchor['left']
                  and (marks[j] if j<len(rows) else None)==anchor['right']]
        require(len(hits)==1 and (not resolved or hits[0]>=resolved[-1][1]),
                '改动已有依赖或无法唯一定位，保留现场',3)
        j=hits[0]
        require(original is not None or j+length==len(rows),'后续正文依赖原换行，保留现场',3)
        resolved.append((j,j+length,original))
    return resolved


def _undo(db,t,lib,docs,p):
    key=p['change']
    event=db.need('norm_event',key)
    require(t['id']==event['id'] and not db.get('norm_undone',key)
            and event['action'] not in ('norm-undo','norm-retire','norm-exit','norm-reconnect'),
            '不能跨目标恢复或撤销撤回',3)
    for k,value in event.get('dependencies',{}).items():
        require(k in docs and [lib.sources[k].binding(),docs[k]['hash']]==value,
                '权威来源已经变更，不能恢复旧要求',3)
    changes={}
    partial=[]
    for k,item in event['patches'].items():
        require(k in docs and lib.sources[k].binding()==item['binding'],'原件或目标已变化，禁止覆盖',3)
        if event['action']=='norm-native' and not item['reverse']:
            continue
        rows=docs[k]['rows'].copy()
        direct=docs[k]['hash']==item['after'] and db.get('norm_head',k)==key
        if not direct:
            require(docs[k]['raw'] is not None and docs[k]['hash']!=item['before'],
                    '目标内容已被恢复或移除',3)
            partial.append(k)
        edits=item['reverse'] if direct else _locate(rows,item)
        for j,y,original in reversed(edits):
            if not direct and original:
                original=[line.rstrip('\r\n')+(docs[k]['nl'] if line.endswith('\n') or y<len(rows) else '')
                          for line in original]
            rows[j:y]=[rows[y-1].rstrip('\r\n')] if original is None else original
        changes[k]=encode(docs[k],rows) if item['present'] or rows else None
        require(not direct or sha(changes[k])==item['before'],'恢复内容校验失败',3)
    if event['action']=='norm-move' and partial:
        # 拆出的专项后来新增了独立内容，撤销原拆分时仍须保留它的查阅入口。
        a=next(k for k in changes if lib.sources[k].scope=='project')
        b=next(k for k in changes if lib.sources[k].scope=='topic')
        if b in partial and (changes[b] or b'').strip():
            link=f'- 在「{lib.sources[b].scene}」开始前查阅 [专项]({lib.sources[b].path.name})。'
            updated=parse(changes[a])
            if not any(line.rstrip()==link for line in updated['rows']):
                _append(updated['rows'],link,updated['nl'])
                changes[a]=encode(updated,updated['rows'])
    return changes,dict(reason='只撤销所选变更',previous=key,rule=event.get('rule'),
                        preserved=partial,original_version=event['version'],current_version=t['head'])


def _retire(db,t,docs,p):
    link=db.need('norm_link',sha([t['id'],p['rule']]))
    k=link['file']
    require(p['reason'] in ('撤回','遗忘','误读更正','改变偏好','修订'),'请明确撤回或更正原因',2)
    d=docs[k]
    require(d['hash']==link['hash'] and link['slot'] in d['slots'],'原件变化，需核对引用',3)
    rows=[line for j,line in enumerate(d['rows']) if j not in d['slots'][link['slot']]]
    return {k:encode(d,rows)},dict(rule=p['rule'],reason=p['reason'])


def _guard(lib,docs):
    return {k:[lib.sources[k].binding(),d['hash']] for k,d in docs.items()}


def _check_scope(lib,docs,t,op,p):
    if op in ('norm-adopt','norm-undo','norm-retire'):
        return
    for k in {p['file'],*p.get('others',[]),p.get('target',p['file'])}:
        require(k in docs,'文件未绑定',3)
        src=lib.sources[k]
        require(src.scene=='*' or any(a['scene']==src.scene for a in t['areas']),
                '不属于此目标的能力场景',3)


def _coverage(lib,docs,area):
    """隔离回放，无模型。对照指定场景与范围外条件，保留每个例外。"""
    flags=set()
    for r in lib.entries(docs):
        if r['simple'] and lib.match(r['file'],area):
            excluded=exception(r)
            require(selected(r,()) and (not excluded or not selected(r,[excluded])),
                    '正例或例外条件未能正确触发',5)
            flags.add((r['norm'],excluded))
    return sorted(flags)


def _measure(lib,docs,after,changes,t,op,started,today):
    prior,a=_summary(lib,docs)
    new,b=_summary(lib,after)
    require(prior==new,'规则对象、时机、约束、例外或作用域有损失',5)
    require(all(v['editable'] for k,v in after.items() if k in changes),'变更后出现不支持的结构',3)
    alarms=lib.audit(after,today,32768)
    require(not any(i['reason'] in ('循环引用','失效引用','失效章节引用','冲突')
                    and (i['file'] in changes or i['related'] in changes) for i in alarms),
            '有冲突或失效引用，请先处理',5)
    if op=='norm-compact':
        require(b['duplicates']<a['duplicates'] and b['context_bytes']<a['context_bytes'],
                '增加引用后没有精简收益，保留原件',5)
    if op=='norm-move':
        require(b['entry_bytes']<a['entry_bytes'] or b['context_bytes']<a['context_bytes'],
                '拆分或归并没有减少入口或总量，保留原件',5)
    scenes={x['scene'] for x in t['areas']}|{'范围外对照'}
    scenes.update(lib.sources[k].scene for k in changes)
    scenes.discard('*')
    # 原版与候选执行同一组场景。索引、归因、影响检查和候选构造的开销计入候选。
    ns=[0,perf_counter_ns()-started]
    metrics=[]
    for scene in sorted(scenes):
        results=[]
        for side,documents in enumerate((docs,after)):
            start=perf_counter_ns()
            results.append(_coverage(lib,documents,scene))
            ns[side]+=perf_counter_ns()-start
        require(results[0]==results[1],'场景行为或例外发生变化',5)
        metrics.append(dict(scene=scene,retained=len(results[1]),
                            exclusions=sum(bool(ex) for _,ex in results[1])))
    return dict(before=a,after=b,checks=metrics),ns


def _controls(db,t,r,test):
    cases=[c for c in versions.cases_for(db,t['id']) if c['split']=='holdout']
    good={c['family'] for c in cases if applies(r,c['area'],c['flags'])}
    controls={c['family'] for c in cases if not applies(r,c['area'],c['flags'])}
    for flag in r['except']:
        require(any(flag in c['flags'] and applies(r,c['area'],[]) for c in cases),'请逐个验证声明的例外',5)
    metric={'prompt':'prompt_hash','check':'accepted'}.get(r['key'],'output')
    rows=[x for x in test['metrics'] if x['split']=='holdout' and x['metric']==metric]
    require(any(x['family'] in good and x['after'] and not x['before'] for x in rows)
            and any(x['family'] in controls and x['before'] and x['after'] for x in rows),
            '需要独立的有效正例和保持原行为的范围外或例外用例',5)


def _plan(client,db,op,p,changeset):
    started=perf_counter_ns()
    lib=client.standards
    t=db.need('target',p['id'])
    i=t['id']
    require(t['enabled'] and t['mode'] in ACTIVE and t['access']!='closed','目标未获准使用规范',3)
    expected={'norm-adopt':{'file','rule','important','early'},'norm-compact':{'file','others'},'norm-revise':{'file','line'},
              'norm-move':{'file','target','lines'},'norm-undo':{'change'},'norm-retire':{'rule','reason'}}
    require(set(p)<=expected[op]|{'id','review_digest'},'提案不接受额外内容',2)
    docs,_=lib.load()
    _check_scope(lib,docs,t,op,p)
    if op=='norm-adopt':
        changes,info=_adopt(db,t,p,lib,docs)
    elif op=='norm-undo':
        changes,info=_undo(db,t,lib,docs,p)
    elif op=='norm-retire':
        changes,info=_retire(db,t,docs,p)
    else:
        changes,info={'norm-compact':_compact,'norm-revise':_revise,'norm-move':_move}[op](lib,docs,p)
    if changes and op in ('norm-compact','norm-move'):
        delta={k:len(buf)-len(docs[k]['raw'] or b'') for k,buf in changes.items()}
        entry=sum(v for k,v in delta.items() if lib.sources[k].scope!='topic')
        if sum(delta.values())>=0 and (op=='norm-compact' or entry>=0):
            info=dict(reason='没有精简收益，保留原位')
            changes={}
    if not changes:
        return dict(id=i,status='unchanged',details=info)
    require(all(docs[k]['editable'] for k in changes),'复杂或敏感文档只支持人工核对',3)
    require(len(changes)<=16 and sum(len(docs[k]['raw'] or b'') for k in changes)<=MAX_BYTES,
            '请分批核对规范',3)
    after=dict(docs)
    changeset.update(before=docs,changes=changes)
    patches={}
    previews={}
    for k,raw in changes.items():
        src=lib.sources[k]
        doc=docs[k]
        updated=after[k]=parse(raw)
        require(src.path.name.casefold()!='skill.md' or src.scope=='skill','技能文件只能绑定为技能范围',3)
        require(not (src.scope=='skill' and t['kind']!='skill'),'该目标不能改写技能规范',3)
        patches[k]=dict(binding=src.binding(),before=doc['hash'],after=updated['hash'],
                        previous=db.get('norm_head',k),present=doc['raw'] is not None,
                        reverse=_inverse(doc,updated) if op not in ('norm-retire','norm-undo') else [])
        if patches[k]['reverse']:
            patches[k]['anchors']=_anchors(updated,patches[k]['reverse'])
        previews[k]=''.join(unified_diff(doc['rows'],updated['rows'],k,k,n=0))
    impact,ns=_measure(lib,docs,after,changes,t,op,started,client.today())
    rid=info.get('rule')
    snapshot=_guard(lib,docs)
    change=sha([client.vault.owner,i,t['head'],op,snapshot,patches,rid,db.get('meta','revision',0)])
    norm=dict(ns=ns,identity=[op,snapshot,_guard(lib,after),impact],
              remove=rid if op in ('norm-undo','norm-retire') else None)
    result=dict(id=i,change=change,diffs=previews,details=info,impact=impact,
                files=sorted(changes),basis=sha(snapshot),executed=False)
    can_write=all(lib.sources[k].writable for k in changes) and t['mode'] in ('review','auto')
    if not can_write and t['mode']=='suggest':
        return dict(result,status='advisory')
    if op=='norm-adopt':
        response=versions.transition(db,p,'enable',client._external,False,norm=norm)
        test=response['test']
        if test['passed']:
            _controls(db,t,db.need('rule',rid),test)
    else:
        response=versions.transition(db,p,'validate',client._external,False,norm=norm)
        test=response['test']
    report=test['comparison']
    result.update(test=test,version=response['version'])
    if not can_write:
        return dict(result,status='advisory')
    if not (rid and op in ('norm-undo','norm-retire')):
        if not test['passed'] or report['blockers'] or response.get('status')=='blocked':
            return dict(result,status='blocked')
        if report['review'] and p.get('review_digest')!=report['review_digest']:
            return dict(result,status='review')
    if rid and op in ('norm-undo','norm-retire'):
        slot=sha([i,rid])
        link=db.need('norm_link',slot)
        k=link['file']
        require(k in changes and not link.get('stopped') and link['binding']==lib.sources[k].binding()
                and len(docs[k]['slots'].get(slot,[]))==1 and slot not in after[k]['slots'],
                '原引用已变化，不能恢复或移除',3)
        db.put('norm_link',slot,dict(link,stopped=True))
        if op=='norm-retire' and not db.get('ban',rid):
            result['affected']=versions.ban(db,p)['affected']
        elif not db.get('ban',rid):
            db.put('block',slot,True)
    from .native import refresh
    refresh(db,lib,docs,after,changes)
    if op=='norm-adopt':
        k=p['file']
        slot=info['slot']
        db.put('meta','native_dirty',True)
        db.put('norm_link',slot,dict(slot=slot,file=k,rule=rid,binding=lib.sources[k].binding(),
                                    hash=after[k]['hash']))
    if op=='norm-undo':
        origin=db.need('norm_event',p['change'])
        db.put('norm_undone',p['change'],True)
        for k,item in origin['patches'].items():
            if db.get('norm_head',k)!=p['change']:
                continue
            prior=item['previous']
            while prior and db.get('norm_undone',prior):
                prior=db.need('norm_event',prior)['patches'][k]['previous']
            if prior:
                db.put('norm_head',k,prior)
            else:
                db.drop('norm_head',k)
    else:
        for k in patches:
            db.put('norm_head',k,change)
    dependencies={k:snapshot[k] for k in [info.get('authority')] if k and k not in patches}
    db.put('norm_event',change,dict(id=i,action=op,patches=patches,dependencies=dependencies,
                    date=client.today().isoformat(),
                    rule=rid,version=response['version'],comparison=report,impact=impact))
    return dict(result,status='ready')


def _unchanged(lib,docs):
    current,_=lib.load(docs,force=True)
    require(_guard(lib,current)==_guard(lib,docs),'审批期间原件或引用已变化，停止写回',3)


def _install(temp,dest):
    # Windows rename 在目标已存在时失败。其他平台通过独占建链接避免覆盖。
    if os.name=='nt':
        temp.rename(dest)
    else:
        os.link(temp,dest)
        temp.unlink()


def _swap(src,old,new):
    """移开后再核验，使用独占创建，绝不覆盖期间出现的新文件。"""
    path=src.path
    require(src.writable,'未授予文件写回权限',3)
    src.stamp()
    require((path.read_bytes() if path.exists() else None)==old,'文件在写入前被修改',3)
    stage=None
    backup=None
    try:
        if new is not None:
            with tempfile.NamedTemporaryFile(dir=path.parent,prefix='.sesas-stage-',delete=False) as f:
                stage=Path(f.name)
                f.write(new)
                f.flush()
                os.fsync(f.fileno())
        if old is not None:
            temp=path.with_name('.sesas-original-'+uid())
            path.rename(temp)
            backup=temp
            require(not backup.is_symlink() and backup.stat().st_nlink==1 and backup.read_bytes()==old,
                    '检测到并发修改，停止覆盖',3)
        if new is not None:
            _install(stage,path)
            stage=None
        else:
            require(not path.exists(),'原位置出现并发修改',3)
    except BaseException:
        if backup is not None:
            if path.exists() or path.is_symlink():
                raise Block('出现并发写入，原件已另存于同目录 '+backup.name,3)
            _install(backup,path)
        raise
    finally:
        if stage is not None:
            stage.unlink(missing_ok=True)
    if backup is not None:
        backup.unlink()


def _publish(lib,changeset,result,stack):
    require(result['status']=='ready','须通过验证、明确授权并核对全部差异',3)
    docs=changeset['before']
    changes=changeset['changes']
    _unchanged(lib,docs)
    for k,raw in changes.items():
        src=lib.sources[k]
        old=docs[k]['raw']
        _swap(src,old,raw)
        stack.callback(_swap,src,raw,old)
    _unchanged(lib,{**docs,**{k:parse(raw) for k,raw in changes.items()}})


def _followup(client,db,p):
    require(set(p)=={'id','change','authorized','source','pairs'} and p['authorized'] is True and
            p['source'] in ('live','replay'),'请明确反馈授权与来源',3)
    event=db.need('norm_event',p['change'])
    t=db.need('target',p['id'])
    require(t['id']==event['id'] and t['enabled'] and t['mode'] in ACTIVE and t['head']==event['version']
            and all(db.get('norm_head',k)==p['change'] for k in event['patches']),'仅能核对当前有效记录',3)
    if event.get('rule'):
        active,_=versions.resolve(db,t,db.need('version',t['head']),client._external)
        require(event['rule'] in dict(active),'引用已暂停、撤回或失效',3)
    current,_=client.standards.load(event['patches'])
    require(all(current[k]['hash']==v['after'] and client.standards.sources[k].binding()==v['binding']
                for k,v in event['patches'].items()),'原件已变化',3)
    key=p['change']
    totals=db.get('norm_impact',key,{})
    state=totals.setdefault(p['source'],dict(tasks=0,worse=0,better=0,unknown=0,decision='pass'))
    require(type(p['pairs']) is list and 1<=len(p['pairs'])<=128,'请提供授权配对',2)
    reports=[]
    for row in p['pairs']:
        require(set(row)=={'before','after'},'对照不完整',2)
        pair={s:dict(row[s]) for s in ('before','after')}
        counts=[]
        for x in pair.values():
            counts.append([x.pop('missed',None),x.pop('rework',None)])
        require(all(x is None or type(x) is int and 0<=x<=10000 for side in counts for x in side),
                '未知返工或漏执行请留空',2)
        task=pair['after']['task']
        root=db.get('root_link',task,task)
        require(not db.get('blind_root',root) and all(db.get('root_link',sha(c['family']),sha(c['family']))!=root
                    for c in versions.cases_for(db,t['id']))
                and root not in db.get('rule',event['rule'] or '',{}).get('proof',{}),'学习或验收任务不能充当后续任务',5)
        result=compare_host(db,t['id'],['standards',key,p['source'],task],[pair])
        token=sha([key,p['source'],root])
        prior=db.get('norm_seen',token)
        if prior:
            require(prior==sha(row),'同一后续任务不能替换结果',3)
            continue
        db.put('norm_seen',token,sha(row))
        state['tasks']+=1
        known=[b-a for a,b in zip(*counts) if None not in (a,b)]
        delta=result['usage']['delta']['passed_count']
        if delta<0 or any(x>0 for x in known):
            state['worse']+=1
            result['decision']='block'
        elif len(known)<2:
            state['unknown']+=1
            if result['decision']=='pass':
                result['decision']='review'
        elif delta>0 or any(x<0 for x in known):
            state['better']+=1
        state['decision']=max(state['decision'],result['decision'],key=('pass','review','block').index)
        reports.append(dict(usage=result['usage'],counts=counts,decision=result['decision']))
    if p['source']=='live':
        db.put('meter','observed:'+t['id'],True)
    db.put('norm_impact',key,totals)
    return dict(id=t['id'],source=p['source'],impact=state,reports=reports,
                advice='核对后单独撤销' if state['decision']=='block' else '保留原范围并继续复核')


def _learn(client,db,p):
    # 先通过旧收据核实任务和场景。诊断信息只用于路由，不保存原始问题。
    require(p.get('authorized') is True and set(p)-{'coverage'}=={'authorized','feedback','facts'},
            '需要已获准的收据、反馈与执行事实',3)
    f=p['feedback']
    facts=p['facts']
    require(type(f) is dict and type(facts) is dict and not set(facts)&{'query','scene','stage','cause'},
            '问题、阶段与场景须来自同一次反馈',2)
    def snapshot(t,a):
        return versions.plan(db,t,a,client._external)['snapshot']
    found=attributed(db,f,client.today(),snapshot)
    if not found:
        return dict(status='ambiguous')
    receipt,t=found
    diagnosis=diagnose(client.standards,dict(facts,query=f['note'],scene=receipt['area']['scene'],
                        cause=f['cause'],stage=f['stage']))
    if not diagnosis['eligible']:
        return dict(status='redirected',reason=diagnosis['reason'],details=diagnosis)
    if 'coverage' in p:
        from .retrospective import necessity
        coverage=p['coverage']
        require(type(coverage) is dict and set(coverage)<={'covered','recovery','old','new'},
                '请核对适用的恢复范围或已有能力',2)
        check=necessity(dict(coverage,cause=f['cause']))
        if coverage.get('covered') or check['changed']:
            return dict(status='redirected',reason=check['action'],details=check)
    require(facts.get('available') is True and facts.get('executed') is True and
            facts.get('verified') is True and receipt['success'],'缺少可核实的实际效果',3)
    from .coordination import intent
    signal,_=intent(f['note'],f.get('remember',False))
    if signal not in ('ordinary','remember') or (signal!='remember' and f['stage']!='用户认可'):
        return dict(status='unconfirmed')
    result=feedback(db,f,client.today(),snapshot)
    # 规范专用线索不能从普通版本开关绕开原文、反例与额外成本核对。
    kind={'pending':'topic','candidate':'rule'}.get(result['status'])
    if kind:
        rid=result['rule']
        db.put(kind,rid,dict(db.need(kind,rid),standard=True))
    return result


def _organize(client,db):
    now=client.today()
    result=organize(db,now)
    month=now.isoformat()[:7]
    if db.get('meta','norm_month',{}).get('month')!=month:
        docs,_=client.standards.load()
        findings=client.standards.audit(docs,now,32768)
        db.put('meta','norm_month',dict(month=month,basis=sha(_guard(client.standards,docs)),alerts=findings))
    result['standards']=db.get('meta','norm_month')
    from .native import gaps
    result['native_gaps']=[]
    week=now.strftime('%G-W%V')
    if db.get('meta','native_week')!=week or result['monthly'] or db.get('meta','native_dirty'):
        db.put('meta','native_week',week)
        result['native_gaps']=gaps(client,db,remember=True)
        db.drop('meta','native_dirty')
    return result


def request(client,op,p,apply,digest):
    lib=client.standards
    require(isinstance(lib,Library) and lib.owner==client.vault.owner,'请由宿主绑定当前用户与项目的规范文件',3)
    from . import native
    if op in ('norm-status','norm-gaps'):
        require(not apply,'此项仅供查阅',2)
        with client.vault.open() as db:
            if op=='norm-status':
                return native.records(client,db,p)
            require(not p,'按当前项目检查旧编号',2)
            return dict(items=native.gaps(client,db))
    if op in READ:
        require(not apply,'该操作只读',2)
        return _read(client,op,p)
    if op=='norm-feedback':
        return client.vault.change(op,p,lambda db:_learn(client,db,p),apply,digest)
    if op=='norm-organize':
        require(not p,'按当前日期轻量整理，不接收用户内容',2)
        return client.vault.change(op,p,lambda db:_organize(client,db),apply,digest)
    if op=='norm-review':
        return client.vault.change(op,p,lambda db:_followup(client,db,p),apply,digest)
    require(op in WRITE or op in ('norm-native','norm-exit'),'未知规范操作',2)
    changeset={}
    with ExitStack() as stack:
        result=client.vault.change(op,p,lambda db:native.plan(client,db,p,changeset,op),apply,digest,
            publish=lambda info:_publish(lib,changeset,info,stack))
        stack.pop_all()
    return result


def demo(*,standalone=False):
    """仅用临时文档、离线执行器和模拟的审批，不读取宿主配置。"""
    from .agents import Client,local_text
    with tempfile.TemporaryDirectory(prefix='规范对照 ') as root:
        base=Path(root).resolve()
        main=base/'说明.md'
        more=base/'检查.md'
        extra=base/'交付.md'
        more.write_bytes(('- 开发完成后必须进行验收，仅讨论方案时除外。\n'
                          '- 未经用户同意禁止对外发送。\n').encode())
        extra.write_bytes(('- 完成开发后务必执行验收，仅讨论方案时除外。\n'
                           '- 交付前核对引用。\n').encode())
        sources={'项目':Source(main,writable=True),'检查':Source(more,writable=True),
                 '交付':Source(extra,writable=True)}
        c=Client(base/'独立库','示例用户','示例项目',standards=Library('示例用户','示例项目',sources))
        area=dict(domain='写作',ability='汇总',scene='通知')
        def approve(op,**p):
            item=c.request(op,p)
            require(item.get('status') not in ('advisory','blocked','review','unchanged'),'示例提案未通过',5)
            return c.request(op,p,apply=True,digest=item['digest'])
        def run(task):
            return c.invoke('助手',task,area,'会议改到周六\n原定周日',local_text,capture=True)
        approve('register',id='助手',name='汇总助手',platform='本机',kind='agent',author='初版',
                areas=[area],access='owned',mode='review',confirm=False)
        before=run('基准')['output']
        for n in range(3):
            f=dict(receipts=[run('独立任务'+str(n))['receipt']],step='汇总',cause='缺失',
                   note='汇总只保留首行',stage='用户认可',key='format',value='brief',**{'except':['明细']})
            result=approve('norm-feedback',authorized=True,feedback=f,
                           facts=dict(available=True,executed=True,verified=True))
        for family,flags,body,expected in [('通知正例',[],'地点不变\n补充','地点不变'),
                                           ('明细例外',['明细'],'甲\n乙','甲\n乙')]:
            approve('case',id='助手',area=area,family=family,flags=flags,input=body,expect=dict(output=expected))
        adoption=approve('norm-adopt',id='助手',rule=result['rule'],file='项目')
        if standalone:
            params=dict(id='助手',rule=result['rule'])
            gaps=approve('norm-organize')['native_gaps']
            duplicate=approve('norm-organize')['native_gaps']
            plan=approve('norm-native',**params,file='项目',target='检查',private=True)
            after=run('后续任务')['output']
            approve('norm-exit',**params,intent='保留')
            detached=run('已分离')['output']
            require(len(gaps)==1 and not duplicate and before==detached and after==before.splitlines()[0],
                    '迁移演示不符合预期',5)
            return dict(before=before,managed=after,detached=detached,gaps=len(gaps),repeated=len(duplicate),
                        entry=main.read_text(encoding='utf-8'),document=more.read_text(encoding='utf-8'),
                        impact=plan['impact'],warning='临时样例，模拟审批。分离后仅展示保留文档，未验证真实宿主。')
        after=run('后续任务')['output']
        keep=extra.read_bytes()
        compaction=approve('norm-compact',id='助手',file='检查',others=['交付'])
        check=c.request('norm-diagnose',dict(query='明明规定开发完必须验收，为什么还没验收？',
                        scene='交付',entry='native',loaded=True,read=True,timely=True,executed=False))
        approve('norm-undo',id='助手',change=compaction['change'])
        require(extra.read_bytes()==keep and run('另一任务')['output']==after,'恢复影响其他规范',5)
        approve('norm-undo',id='助手',change=adoption['change'])
        restored=run('撤销后')['output']
        require(restored==before and not main.exists() and after==before.splitlines()[0],'演示行为不符合预期',5)
        return dict(before=before,after=after,paused=restored,tasks=result['tasks'],
                    removed=compaction['details']['removed'],reason=check['reason'],
                    warning='临时样例，模拟审批。未接入真实宿主或模型。')
