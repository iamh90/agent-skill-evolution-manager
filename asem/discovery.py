"""受托宿主按需读取技能说明。正文不能提供处理器、权限、优先级或执行指令。"""
from datetime import date
from pathlib import Path
import os
import re
import unicodedata

from . import agent_versions as versions, agent_learning as learning
from .agent_policy import ACTIVE, area, label, names, note
from .core import Block, metadata, require, sha, trusted
from .evaluate import budget_for, compare_host

MAX_BYTES = 256 * 1024
FIELDS = {
    'goals': '适用于?|适合|用于|目标|场景|use when|for',
    'exclude': '不适用于?|排除|不用于|except|avoid|not for',
    'benefit': '好处|收益|效果|benefit',
    'requires': '依赖|需要组件|requires|dependencies',
    'permissions': '权限|需要权限|permissions',
}
FIELD = re.compile('|'.join('(?P<'+k+'>'+v+')' for k,v in FIELDS.items())+r'|$', re.I)
HEADING = re.compile(r'^(?:#{1,6}\s+|[-*+]\s+\*\*)(.+?)(?:\*\*(.*))?$')
DANGEROUS = re.compile(r'付费|扣费|联网|上传|发送|发布|删除|覆盖|写入|外部|付款|交易|远程|'
                       r'\b(?:network|post|delete|upload|payment|paid|send|external|overwrite)\b',re.I)
UNCERTAIN = re.compile(r'不想|不要|无需|不用|禁止|别用|不需要|暂不|不做|不要再|先别|'
                       r'不考虑|不改|取消|不确定|也许|假如|是否|随便|试试看|举例|如果|仅讨论|'
                       r'\b(?:not|never|without|maybe|avoid|unless|example)\b|[?？]',re.I)


def _norm(s):
    return unicodedata.normalize('NFKC',s).casefold().strip()


def _parts(s):
    return [v.strip() for v in re.split(r'[,，、/|；;]',s) if v.strip()]


def _section(title,lines):
    title=re.sub(r'^(?:可选功能|功能|可选|optional)\s*[:：]\s*','',title,flags=re.I)
    title=label(note(title))
    goals=[]
    feature=dict(title=title,goals=goals,exclude=[],requires=[],permissions=[],benefit='',
                 restricted=bool(DANGEROUS.search(title+' '+' '.join(lines))))
    for line in lines:
        for bit in re.split(r'[。；;]|[，,](?=可减少|可以减少|可避免|不适用|依赖|权限|收益)',line.strip(' -*')):
            text=bit.strip()
            if text.startswith(('可减少','可以减少','可避免')):
                feature['benefit']=note(text)
                continue
            m=FIELD.match(text)
            if not m or not m.lastgroup:
                continue
            value=text[m.end():].lstrip(' :：').strip()
            if not value:
                raise Block('功能条件缺失')
            key=m.lastgroup
            if key=='goals':
                # 同一组词须同时符合。竖线分开不同的目标。
                for group in value.split('|'):
                    words=[_norm(w) for w in re.split(r'[\s、，,+]+',group.strip()) if w]
                    require(0<len(words)<=8 and all(len(w)>=2 for w in words),'目标需明确')
                    goals.append(names(words,8))
            elif key=='benefit':
                feature[key]=note(value)
            else:
                if value not in ('无','none','None'):
                    feature[key]+=names(_parts(value),12)
    if goals and len(goals)<=8:
        return feature


def parse(body):
    """只识别明确标题、粗体清单与场景字段。放弃有歧义的块，不解释脚本。"""
    meta=metadata(body)
    lines=body.decode('utf-8-sig').splitlines()
    blocks=[]
    fence=''
    for raw in lines[lines.index('---',1)+1:]:
        line=raw.lstrip()
        if fence:
            if line.startswith(fence) and not line[len(fence):].strip('~'+chr(96)+' '):
                fence=''
            continue
        if line.startswith((chr(96)*3,'~~~')):
            fence=line[0]*(len(line)-len(line.lstrip(line[0])))
            continue
        if raw.startswith(('    ','\t')) or not line:
            continue
        heading=HEADING.fullmatch(line)
        if heading:
            blocks.append((heading[1].strip(),[heading[2] or '']))
        elif blocks:
            blocks[-1][1].append(line)
    values={}
    seen=set()
    for title,content in blocks:
        try:
            item=_section(title,content)
        except Block:
            item=None
        key=_norm(item['title'] if item else title)
        if key in seen:
            values.pop(key,None)
        elif item:
            values[key]=item
        seen.add(key)
    require(len(values)<=128,'功能太多，请限定接入范围',3)
    return meta,list(values.values())


def _change_time(path,st):
    if os.name!='nt':
        return st.st_ctime_ns
    # Python 3.12 Windows 的 st_ctime 仍是创建时间。查询 FileBasicInfo 的
    # ChangeTime，识别保留大小和 LastWriteTime 的替换，不读取说明正文。
    import ctypes
    import msvcrt
    basic=(ctypes.c_int64*5)()
    with path.open('rb') as f:
        handle=ctypes.c_void_p(msvcrt.get_osfhandle(f.fileno()))
        ok=ctypes.windll.kernel32.GetFileInformationByHandleEx(
            handle,0,ctypes.byref(basic),ctypes.sizeof(basic))
        require(ok and basic[3],'缺少可靠的变更时间，停止复用旧索引',3)
    return basic[3]


def _file(path):
    p=Path(path)
    require(p.is_absolute() and p.name=='SKILL.md' and '..' not in p.parts
            and not str(p).startswith(('\\\\','//')),'只能绑定本地绝对路径的 SKILL.md',3)
    p=trusted(p)
    st=p.stat()
    require(p.is_file() and st.st_nlink==1 and 0<st.st_size<=MAX_BYTES,'技能文件不可用',3)
    return p,sha([str(p),st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,_change_time(p,st)])


def _drop(db,i):
    if db.get('manual',i):
        db.drop('manual',i)
        db.put('manual_epoch',i,db.get('manual_epoch',i,0)+1)


def _index(client,db,t,*,force=False):
    i=t['id']
    old=db.get('manual',i)
    if i not in client.manuals or t['kind']!='skill' or not t['enabled'] or t['mode'] not in ACTIVE:
        return None
    try:
        path,mark=_file(client.manuals[i])
        if not force and old and mark==old['mark'] and t['head']==old['head']:
            return old
        with path.open('rb') as stream:
            body=stream.read(MAX_BYTES+1)
        require(len(body)<=MAX_BYTES and _file(path)[1]==mark,'读取时技能已变化',3)
        meta,items=parse(body)
        require(meta['name']==t['name'],'说明与当前技能不匹配',3)
        stamp=sha([client.vault.owner,i,t['head'],t['generation'],db.get('manual_epoch',i,0),mark,sha(body)])
        row=dict(mark=mark,stamp=stamp,head=t['head'],items=items,
                 named=meta.get('disable-model-invocation','false').lower()!='false')
        db.put('manual',i,row)
        return row
    except (Block,OSError,UnicodeError,ValueError):
        _drop(db,i)
        return None


def catalog(client,db,op,p):
    require(set(p)=={'id'},'只允许已绑定的技能编号',2)
    t=db.need('target',p['id'])
    if op=='unindex':
        _drop(db,t['id'])
        return dict(id=t['id'],status='removed')
    require(t['id'] in client.manuals and t['kind']=='skill' and t['mode'] in ACTIVE
            and t['enabled'],'请先明确绑定可读的已授权技能',3)
    row=_index(client,db,t,force=True)
    if not row:
        return dict(id=t['id'],status='unavailable',items=[])
    return dict(id=t['id'],status='indexed',stamp=row['stamp'],items=row['items'],named=row['named'])


def _contains(text,word):
    w=_norm(word)
    if w.isascii():
        return re.search(r'(?<![a-z0-9])'+re.escape(w)+r'(?![a-z0-9])',text) is not None
    return w in text


def _match(item,text,flags):
    if any(_contains(text,w) or _norm(w) in flags for w in item['exclude']):
        return False
    return any(all(_contains(text,w) for w in group) for group in item['goals'])


def _bindings(rows):
    require(type(rows) is list and len(rows)<=256,'宿主功能清单过大',2)
    out={}
    for row in rows:
        require(type(row) is dict and set(row)=={'id','stamp','title','group','tool','use','risk',
                'permitted','available','granted','named_only'} and type(row['permitted']) is bool and
                type(row['named_only']) is bool and
                row['risk'] in ('local','paid','external','sensitive') and
                row['use'] in ('required','optional','later'),'请核对宿主提供的功能权限与用途',2)
        names(row['available'])
        names(row['granted'])
        label(row['group'])
        label(row['tool'])
        k=label(row['id']),label(row['title'])
        require(k not in out,'功能不可重复绑定',2)
        out[k]=row
    return out


def native(p):
    ctx=p.get('native',{})
    require(type(ctx) is dict and set(ctx)<={'status','selected','covered','declined','named','host','source'}
            and ctx.get('status','unknown') in ('satisfied','unknown','gap'),'宿主状态不明确',2)
    return ctx


def _options(client,db,p,force_id=None,*,trial=False):
    """仅核对宿主已选技能中的未覆盖项。宿主未报告缺口时不读索引。"""
    require(set(p)<={'task','area','goal','bindings','flags','interactive','can_call','mandatory','phase','native'}
            and p.get('phase','start') in ('start','during','end') and
            all(type(p.get(k,False)) is bool for k in ('interactive','can_call','mandatory')),
            '发现参数不完整或未知',2)
    ctx=native(p)
    if ctx.get('status')!='gap':
        return [],{}
    selected=names(ctx['selected'])
    handled=set(names(ctx.get('covered',[]))) | set(names(ctx.get('declined',[])))
    named=names(ctx.get('named',[]))
    require(ctx['source'] in ('replay','live') and label(ctx['host']),'需区分宿主版本及回放来源',2)
    a=area(p['area'])
    flags=names(p.get('flags',[]))
    excluded={_norm(f) for f in flags}
    goal=_norm(note(p['goal']))
    bindings=_bindings(p.get('bindings',[]))
    found=[]
    choices={}
    if UNCERTAIN.search(goal):
        return found,choices
    for i in selected:
        if i not in client.manuals:
            continue
        t=db.get('target',i)
        if not t or a not in t['areas'] or not db.get('manual',i):
            continue
        row=_index(client,db,t,force=trial or i==force_id)
        if not row:
            continue
        if row['named'] and i not in named:
            continue
        plan=None
        for item in row['items']:
            if not _match(item,goal,excluded):
                continue
            title=item['title']
            b=bindings.get((i,title))
            if b and (b['group'] in handled or (b['named_only'] and i not in named)):
                continue
            hit=dict(id=i,title=title,status='discovered')
            found.append(hit)
            if not b or b['stamp']!=row['stamp']:
                continue
            if not set(item['requires'])<=set(b['available']):
                hit.update(status='dependency')
                continue
            if (not b['permitted'] or b['tool'] not in t['tools'] or
                    not set(item['permissions'])<=set(b['granted']) or t['access'] not in ('owned','partner')):
                hit.update(status='denied')
                continue
            if not plan:
                try:
                    plan=versions.plan(db,t,a,client._external,flags,p.get('mandatory',False))
                except (Block,KeyError):
                    hit.update(status='unavailable')
                    continue
            policy=plan['policy']
            if policy['tool'] and policy['tool']!=b['tool']:
                hit.update(status='conflict')
                continue
            optional=b['use']!='required'
            if optional and not item['benefit']:
                continue
            if b['risk']!='local' or item['restricted'] or policy['confirm']:
                hit.update(status='review_required')
                continue
            if not p.get('can_call'):
                hit.update(status='unsupported')
                continue
            preferred=policy.get('earlier')==b['group']
            if not trial and b['use']=='later' and p.get('phase','start')=='start' and not preferred:
                hit.update(status='deferred')
                continue
            group=b['group']
            scope=sha([ctx['host'],ctx['source'],i,group,title,a])
            conditions=sha([scope,b,flags,plan['snapshot'],p.get('mandatory',False),
                            p.get('interactive',False),i in named,budget_for(db,i)])
            gate=db.get('feature_gate',scope)
            if not trial and (not gate or gate['conditions']!=conditions or gate['decision']!='pass'):
                hit.update(status='native')
                continue
            seal=sha([conditions,goal,gate])
            option=dict(id=i,group=group,title=title,tool=b['tool'],optional=optional,seal=seal,stamp=row['stamp'],
                        snapshot=plan['snapshot'],
                        benefit=item['benefit'],preferred=preferred,scope=scope,conditions=conditions)
            # 服从宿主提供的顺序，不另建跨技能排序。
            choices.setdefault(group,option)
    return found,choices


def _task(client,db,p):
    root=sha(label(p['task']))
    require(not db.get('opportunity_closed',root),'旧任务已结束，不再打扰',3)
    log=db.get('opportunity',root,dict(date=client.today().isoformat(),items={},asked=False))
    require(0<=(client.today()-date.fromisoformat(log['date'])).days<=2,
            '旧任务已结束，不补发建议或补学',3)
    return root,log


def discover(client,db,p):
    root,log=_task(client,db,p)
    found,choices=_options(client,db,p)
    ready=[]
    offers=[]
    state=log['items']
    require(p.get('phase')!='end','结束后请用 recap 复核结果',2)
    rejected=names(native(p).get('declined',[]))
    for key in rejected:
        if key not in state or state[key]['status'] in ('offered','ready','selected'):
            state[key]=dict(status='declined')
    ordered=sorted(choices.values(),key=lambda x:(x['optional'],not x['preferred']))
    for option in ordered:
        group=option['group']
        if group in state or len(state)>=32:
            continue
        if option['optional']:
            if log['asked'] or rejected or len(offers)>=2 or not p.get('interactive'):
                continue
            offers.append({k:option[k] for k in ('id','title','group','benefit')})
        else:
            ready.append({k:option[k] for k in ('id','title','group','tool')})
        state[group]=dict(id=option['id'],seal=option['seal'],tool=option['tool'],stamp=option['stamp'],
                          scope=option['scope'],conditions=option['conditions'],optional=option['optional'],
                          status='offered' if option['optional'] else 'ready')
    if rejected or offers or ready:
        log['asked'] |= bool(offers)
        db.put('opportunity',root,log)
    return dict(found=found,offers=offers,ready=ready,executed=False,
                interactive=p.get('interactive',False),can_call=p.get('can_call',False),
                prompts=int(bool(offers)),questions=int(bool(offers)))


def respond(client,db,p):
    require(set(p)=={'task','answers'} and type(p['answers']) is dict and
            0<len(p['answers'])<=2,'请按本次建议提供明确的选择',2)
    root,log=_task(client,db,p)
    for key,answer in p['answers'].items():
        event=log['items'].get(key)
        require(event and event['status']=='offered' and type(answer) is bool,
                '只处理尚未答复的建议，不重复确认',3)
        event['status']='selected' if answer else 'declined'
    db.put('opportunity',root,log)
    return dict(items={k:log['items'][k]['status'] for k in p['answers']},executed=False)


def _check(client,db,query,group):
    require(type(query) is dict and query.get('phase')!='end','任务已结束或参数不匹配',3)
    root,log=_task(client,db,query)
    event=log['items'].get(label(group))
    require(event and event['status'] in ('selected','ready'),'未选择、已拒绝或已调用',3)
    option=_options(client,db,query,force_id=event['id'])[1].get(group)
    require(option and event['seal']==option['seal'],'条件、文件、授权或版本已变化，停止调用',3)
    return root,log,event,option


def finish(client,db,t,p):
    """非 Python 宿主在原 finish 中回报一次实际调用。此入口不执行动作。"""
    data=dict(p)
    info=data.pop('feature')
    require(type(info) is dict and set(info)=={'query','group','tool','elapsed_ms','input_tokens','output_tokens'},
            '功能执行回报需要原场景、实际工具及用量',2)
    q=info['query']
    root,log,event,option=_check(client,db,q,info['group'])
    require(data['executed'] is True and data['task']==q['task'] and data['area']==q['area']
            and data['snapshot']==option['snapshot'] and event['id']==t['id'] and info['tool']==event['tool'],
            '实际执行者、版本、步骤或任务不相符',3)
    parts=(info['input_tokens'],info['output_tokens'])
    require(all(n is None or type(n) is int and 0<=n<=10**9 for n in parts)
            and type(info['elapsed_ms']) is int and 0<=info['elapsed_ms']<=86400000,'执行用量不符',2)
    result=learning.record(db,t,data,client.today())
    event.update(status='executed',receipt=result['receipt'],elapsed_ms=info['elapsed_ms'],
                 tokens=None if None in parts else sum(parts))
    db.put('opportunity',root,log)
    return result


def dispatch(client,query,group,payload,handlers,*,capture=False,role='主'):
    """仅执行宿主按目标与工具绑定的本地处理器。先占用本次机会，异常时不重试。"""
    require(type(query) is dict and query.get('phase')!='end' and type(capture) is bool
            and role in ('主','辅') and type(handlers) is dict,'调用参数不符',2)
    require(client.vault.file.exists(),'没有已批准的调用',3)
    with client.vault.open(write=True) as db:
        root,log,event,option=_check(client,db,query,group)
        i=event['id']
        tool=option['tool']
        handler=handlers.get((i,tool))
        require(callable(handler),'宿主未绑定可调用的本地功能',3)
        event.update(status='claimed')
        db.put('opportunity',root,log)

    def local(data,context):
        require(context.get('tool') in ('',tool),'执行策略已变化',3)
        return handler(data)
    result=client.invoke(i,query['task'],query['area'],payload,local,flags=query.get('flags'),
                         expected_snapshot=option['snapshot'],
                         role=role,mandatory=query.get('mandatory',False),capture=capture)
    if result['executed']:
        from sqlite3 import Error
        try:
            with client.vault.open(write=True) as db:
                log=db.need('opportunity',root)
                event=log['items'][group]
                event.update(status='executed')
                if capture and result.get('receipt'):
                    event.update(receipt=result['receipt'],tokens=result['tokens'],elapsed_ms=result['elapsed_ms'])
                db.put('opportunity',root,log)
        except (Block,Error,OSError):
            result['warning']='本地功能已执行，状态未能保存，请勿重试'
    return result


def recap(client,db,p):
    """失败收据只能提示待核遗漏，成功收据本身也不产生偏好。"""
    require(set(p)<={'query','receipt'} and p['query'].get('phase')=='end','请提供任务结束时的场景',2)
    q=p['query']
    root,log=_task(client,db,q)
    missed=[]
    if p.get('receipt'):
        r=db.need('receipt',p['receipt'])
        t=db.need('target',r['id'])
        require(r['root']==root and r['area']==area(q['area']) and t['mode'] in ACTIVE and
                0<=(client.today()-date.fromisoformat(r['date'])).days<=2 and
                r['snapshot']==versions.plan(db,t,r['area'],client._external)['snapshot'],
                '不得借用其他任务、主体、能力或旧版本的结果',3)
        if not r['success']:
            for k,opt in _options(client,db,q)[1].items():
                if k not in log['items'] and opt['id']==r['id']:
                    missed.append(dict(id=opt['id'],group=k,title=opt['title']))
    return dict(items=[dict(group=k,**{f:v for f,v in event.items() if f in
                       ('id','status','tool','elapsed_ms','tokens','reaction','cost')})
                       for k,event in log['items'].items()],possible_misses=missed,
                prompts=int(log['asked']),questions=int(log['asked']),executed=False)


def verify(client,db,p):
    """独立验收和用户态度分开。只有可核实的、获认可的效果才允许进入待审流程。"""
    require(set(p)<={'task','group','effective','reaction','note','cause','except'}
            and type(p['effective']) is bool and p['reaction'] in ('认可','拒绝','未表态'),
            '请分别提供实际效果与反馈状态',2)
    root,log=_task(client,db,p)
    event=log['items'].get(p['group'])
    require(event and event['status']=='executed' and event.get('receipt'),
            '未执行、已复核或未获准记录结果',3)
    r=db.need('receipt',event['receipt'])
    i=event['id']
    t=db.need('target',i)
    def snapshot(t,a):
        return versions.plan(db,t,a,client._external)['snapshot']
    require(r['root']==root and r['id']==i and r['snapshot']==snapshot(t,r['area'])
            and t['mode'] in ACTIVE and t['generation']==r['generation']
            and client.manuals.get(i) and db.get('manual',i),'执行记录已经失效',3)
    current=_index(client,db,t,force=True)
    require(current and current['stamp']==event['stamp'],'技能说明已变化，不补学旧结果',3)
    limits=budget_for(db,i)
    cost='unknown' if event['tokens'] is None else 'within'
    if (event['elapsed_ms']>limits['max_ms'] or
            event['tokens'] is not None and event['tokens']>limits['max_tokens']):
        cost='over'
    effective=r['success'] and p['effective']
    gate=db.get('feature_gate',event['scope'])
    require(gate and gate['conditions']==event['conditions'] and gate['decision']=='pass',
            '对照已失效，不补学',3)
    if not effective or cost!='within':
        db.put('feature_gate',event['scope'],dict(gate,decision='native',reason='需重新验证'))
    event.update(status='verified' if effective else 'ineffective',reaction=p['reaction'],cost=cost)
    result=dict(id=i,status=event['status'],cost=cost,learning=None)
    if event['optional'] and effective and cost=='within' and p['reaction']=='认可' and p.get('note'):
        data=dict(receipts=[event['receipt']],step=r['step'],key='earlier',value=p['group'],
                  note=p['note'],cause=p.get('cause','待核'),stage='用户认可',
                  **{'except':p.get('except',[])})
        result['learning']=learning.feedback(db,data,client.today(),snapshot,verified_feature=True)
    db.put('opportunity',root,log)
    return result



COUNTS=('missed','wasted','false_offers','prompts','questions')
REDIRECT={'未执行':'纠正执行','说明缺失':'完善原说明','环境':'恢复依赖','冲突':'先解决冲突','待核':'核实归因'}


def assess(client,db,p):
    """宿主提供已经获准的对照。只判定这一项能否补足遗漏，不触发任何试跑。"""
    require(set(p)<={'query','group','pairs','authorized','cause','review_digest'}
            and p['authorized'] is True and p['cause'] in (*REDIRECT,'反复漏用'),
            '需要获准的对照和明确的遗漏归因',3)
    query=p['query']
    group=label(p['group'])
    option=_options(client,db,query,trial=True)[1].get(group)
    require(option,'宿主尚未选中或功能条件不满足',3)
    i=option['id']
    scope=option['scope']
    conditions=option['conditions']
    result=dict(id=i,group=group,conditions=conditions,source=query['native']['source'])
    if p['cause'] in REDIRECT:
        db.drop('feature_gate',scope)
        return dict(result,status='native',reason=REDIRECT[p['cause']])
    if 'pairs' not in p:
        return dict(result,status='unconfirmed')
    rows=p['pairs']
    require(type(rows) is list and 1<=len(rows)<=128,'请提供已获准的同组脱敏记录',2)
    pairs=[]
    totals={side:dict.fromkeys(COUNTS,0) for side in ('before','after')}
    better=0
    losses=set()
    for row in rows:
        require(type(row) is dict and set(row)==set(totals),'必须提供同任务的原生和补充结果',2)
        pair={}
        for side,counts in totals.items():
            item=row[side]
            require(type(item) is dict and item['conditions']==conditions,'同一宿主、技能、版本和权限才可对照',3)
            for k in COUNTS:
                n=item[k]
                require(type(n) is int and 0<=n<=1000,'遗漏、无效调用、误推荐、提示与询问须逐项计数',2)
                counts[k]+=n
            pair[side]={k:v for k,v in item.items() if k not in COUNTS}
        a,b=row['before'],row['after']
        for key in ('missed','wasted','false_offers'):
            if b[key]>a[key]:
                losses.add(key)
        if any(b[k]-a[k]>int(option['optional']) for k in ('prompts','questions')):
            losses.add('repeated')
        if not a['passed'] and b['passed'] and b['missed']<a['missed'] and not b['wasted'] and not b['false_offers']:
            better+=1
        pairs.append(pair)
    report=compare_host(db,i,conditions,pairs)
    need=db.need('target',i)['minimum']
    result.update(comparison=report,counts=totals,improved=better,minimum=need)
    decision='pass'
    if report['blockers'] or losses:
        decision='block'
        result.update(reason='出现退化、无效调用、误推荐、重复打扰或超过硬上限')
    elif better<need or not report['verified']:
        decision='native'
        result.update(reason='有效独立任务不足或用量未知，沿用宿主')
    elif report['review']:
        digest=sha([conditions,report,totals,better])
        if p.get('review_digest')!=digest:
            decision='review'
            result.update(review_digest=digest,reason='保留原生流程，核对额外成本后才可采用')
    db.put('feature_gate',scope,dict(conditions=conditions,decision=decision,evidence=sha(rows),
            comparison=report,counts=totals,improved=better))
    return dict(result,status={'pass':'accepted','block':'blocked'}.get(decision,decision))
