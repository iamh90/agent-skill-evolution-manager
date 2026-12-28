"""独立经验。文档是唯一生效正文，资料库只校验批准过的投影、来源和版本。"""
from difflib import unified_diff
import re
from time import perf_counter_ns

from . import agent_versions as versions
from . import standard_changes as sc
from .agent_policy import applies, label, note
from .coordination import PRIVATE
from .core import Block, require, sha
from .standards import encode, parse, normalized, slug, PROTECTED, URGENCY, MAX_BYTES

LIMIT='仅核对获准的本地文件。已复制、移动或外发的副本须另行核对，不能远程撤销。'
FIELDS=('范围','建议','程度','备选','例外','理由','反例','验证')
NAMES={'layout':'段落位置','format':'输出格式','check':'结果检查','workflow':'执行顺序','prompt':'表达偏好'}
UNSAFE=re.compile(r'[\[\]{}<>|\x60~\\/#]|(?:[a-z]+:|管理器|自进化系统|〔规范|命令行|终端|脚本|API|[a-f0-9]{24})',re.I)


def _clean(value):
    note(value)
    require(not (PROTECTED.search(value) or URGENCY.search(value) or UNSAFE.search(value)
                 or PRIVATE.search(value)), '含私有信息、强制要求或外部依赖，仅在库内审阅',3)
    return value


def _fields(t,r):
    kind=r['key']
    require(kind in NAMES and r['scope'] in ('personal','domain','project'),
            '此范围或操作不能独立表达，请保留原入口',3)
    area=r['area']
    for value in (t['name'],*area.values(),*r['except']):
        _clean(value)
    scene=' / '.join(area[k] for k in ('domain','ability','scene'))
    owner='本项目的「'+t['name']+'」' if r['scope']=='personal' else '本项目中由入口指定的执行者'
    action=r['value'] if kind=='prompt' else sc.describe(r)
    if kind=='format' and r['value']=='json':
        action='将各行输出为 JSON（结构化文本）字符串数组'
    if kind=='check':
        action={'numbered':'逐行检查从 1 开始递增的编号、句点和空格',
                'nonempty':'检查结果去掉首尾空白后仍有内容','unique':'检查至少一行且各行互不重复'}[r['value']]
    require(action,'缺少能独立理解的行为',3)
    alt='、'.join(_clean(k) if kind=='prompt' else sc.EFFECTS['format'].get(k,'原样输出')
                 for k in r['alternatives'])
    return dict(zip(FIELDS,(owner+'，仅在「'+scene+'」',_clean(action),r['strength'],
                alt or '未指定','、'.join(r['except']) or '无',_clean(r['reason']),
                _clean(r['counterexample']),_clean(r['verify']))))


def option(t,r):
    try:
        _fields(t,r)
    except Block:
        return '仅库内审阅'
    return '先审阅偏好与范围，再核对原文' if r['key']=='prompt' else '优先复用原文或预览独立正文'


def _section(doc,title):
    """只定位单个平级段落。遇到重复锚点、嵌套或不完整段落不猜测。"""
    rows=doc['rows']
    hits=[i for i,s in enumerate(rows) if s.startswith('#') and slug(s)==slug(title)]
    if not hits:
        return None
    require(len(hits)==1,'存在同名章节，请核对原文',3)
    i=hits[0]
    require(re.fullmatch(r'#{1,6} +'+re.escape(title),rows[i].rstrip()),'章节锚点歧义',3)
    j=next((k for k in range(i+1,len(rows)) if rows[k].startswith('#')),len(rows))
    while j>i+1 and not rows[j-1].strip():
        j-=1
    return (i,j,sha([s.rstrip('\r\n') for s in rows[i:j]]))


def _verified(doc,section,fields):
    i,j,_=section
    aliases={'适用范围':'范围','做法':'建议','偏好强度':'程度','可选':'备选','排除':'例外',
             '原因':'理由','不适用':'反例','验证办法':'验证'}
    actual={}
    # 已有完整自然段可直接沿用。不能仅按关键词判断否定、条件和例外。
    prose=''.join(s.strip() for s in doc['rows'][i+1:j] if s.strip())
    expected=(f"{fields['范围']}。{fields['程度']}，{fields['建议']}。"
              +('' if fields['备选']=='未指定' else f"也可用{fields['备选']}。")
              +('' if fields['例外']=='无' else f"{fields['例外']}除外。")
              +f"因为{fields['理由']}。{fields['反例']}。{fields['验证']}。")
    if normalized(prose)==normalized(expected):
        return
    for row in doc['rows'][i+1:j]:
        if not row.strip():
            continue
        match=re.fullmatch(r'(?:[-*+] )?([^ ：:]+)[ ：:]+(.+)',row.strip())
        key=aliases.get(match[1],match[1]) if match else ''
        require(key in fields and key not in actual,'原文结构需人工核对，保留现场',3)
        actual[key]=normalized(match[2])
    actual.setdefault('备选','未指定')
    actual.setdefault('例外','无')
    require(actual=={k:normalized(v) for k,v in fields.items()},
            '原文的范围、要求、强度、备选、例外或验证有差异，保留现场',3)


def _locations(lib,docs,record):
    return [k for k,d in docs.items() if (sec:=_section(d,record['heading'])) and sec[2]==record['body']]


def state(lib,docs,link):
    """只在显式核对时寻找同一正文的其他位置，普通任务只检查两个已绑定的文件。"""
    a=link['file']
    n=link['native']
    b=n['target']
    if a not in docs or b not in docs:
        return '文件未绑定'
    if link['binding']!=lib.sources[a].binding() or n['binding']!=lib.sources[b].binding():
        return '位置变化'
    if docs[b]['raw'] is None or docs[a]['raw'] is None:
        return '原件缺失'
    try:
        section=_section(docs[b],n['heading'])
        if not section:
            return '正文移除'
        if section[2]!=n['body']:
            return '正文变化'
    except Block:
        return '章节歧义'
    if len([s for s in docs[a]['rows'] if sc._line_id(s)==n['route']])!=1:
        return '入口变化'
    if docs[a]['hash']!=link['hash'] or docs[b]['hash']!=n['hash']:
        return '其他内容变化'
    return '一致'


def records(client,db,p):
    lib=client.standards
    require(set(p)<={'id','rule'},'仅按目标或经验筛选',2)
    docs,reads=lib.load()
    result=[]
    for slot,link in db.rows('norm_link'):
        n=link.get('native')
        if not n or link.get('stopped') or ('id' in p and n['id']!=p['id']) or (
                'rule' in p and link['rule']!=p['rule']):
            continue
        status=state(lib,docs,link)
        try:
            matches=_locations(lib,docs,n)
        except Block:
            status,matches='章节歧义',[]
        if len(matches)>1:
            status='多份正文'
        elif matches and matches!=[n['target']]:
            status='疑似移动'
        blocked=bool(db.get('ban',link['rule']) or db.get('block',slot))
        t=db.need('target',n['id'])
        active,_=versions.resolve(db,t,db.need('version',t['head']),client._external)
        result.append(dict(id=n['id'],rule=link['rule'],file=link['file'],target=n['target'],
                      status=status,found=matches,retired=blocked,managed=link['rule'] in dict(active),
                      detached=bool(link.get('detached')),change=n['change'],executed=False))
    return dict(items=result,reads=reads,warning=LIMIT)


def gaps(client,db,*,remember=False):
    """按当前生效版本查旧编号。同一缺口只在提交整理时标记一次。"""
    lib=client.standards
    items=[]
    for i,t in db.rows('target'):
        if not t['enabled'] or t['mode'] not in ('review','auto') or t['access']=='closed':
            continue
        for rid in db.need('version',t['head'])['refs']:
            slot=sha([i,rid])
            link=db.get('norm_link',slot)
            if not link or link.get('native') or link.get('stopped') or not lib.active(link):
                continue
            r=db.get('rule',rid)
            if not sc.eligible(db,t,rid,r):
                continue
            condition=db.get('validity',slot)
            if condition and (condition['state']!='可用' or condition['depends'].get('author',
                    db.need('version',t['head'])['author'])!=db.need('version',t['head'])['author']):
                continue
            try:
                fields=_fields(t,r)
            except Block:
                continue
            key='native:'+slot
            stamp=sha([link['binding'],fields])
            if remember and db.get('norm_seen',key)==stamp:
                continue
            if remember:
                db.put('norm_seen',key,stamp)
            items.append(dict(id=i,rule=rid,file=link['file'],scene=r['area']['scene'],
                              effect=fields['建议'],reason='文档仅有编号，先核对可复用的正文'))
    return items


def refresh(db,lib,docs,after,changes,*,skip=()):
    """共享文件上的其他引用必须先有效，且其实际段落和入口均未改变。"""
    for slot,link in list(db.rows('norm_link')):
        if slot in skip or link.get('stopped'):
            continue
        a=link['file']
        n=link.get('native')
        b=n['target'] if n else a
        if not {a,b}.intersection(changes):
            continue
        require(a in docs and b in docs and link['binding']==lib.sources[a].binding() and
                link['hash']==docs[a]['hash'],'不可覆盖已失效或其他目标的引用',3)
        new=dict(link,hash=after[a]['hash'])
        if n:
            new['native']=dict(n,hash=after[b]['hash'])
            require(state(lib,docs,link)==state(lib,after,new)=='一致','不可覆盖其他已绑定的独立经验',3)
        else:
            require(len(after[a]['slots'].get(slot,[]))==1,'不可覆盖其他编号',3)
        db.put('norm_link',slot,new)


def _files(lib,docs,t,r,a,b):
    require(a in docs and b in docs and a!=b,'请分别绑定项目入口和专项正文',3)
    entry,body=lib.sources[a],lib.sources[b]
    approved_entry=entry.scope=='project' and entry.path.name.casefold()!='skill.md'
    if entry.scope=='skill' and t['kind']=='skill':
        approved_entry=True
    require(approved_entry and body.scope in ('topic','project') and body.path.name.casefold()!='skill.md'
            and all(lib.match(k,r['area']['scene']) and docs[k]['editable'] for k in (a,b)),
            '仅支持本项目获准的简明入口和对应场景的独立文档',3)
    require(body.path.is_relative_to(entry.path.parent),'专项须在入口目录内，不能跨项目',3)
    path=body.path.relative_to(entry.path.parent)
    require(all(re.fullmatch(r'[\w.-]+',x) and not x.startswith('.') for x in path.parts),
            '相对路径需可直接阅读和迁移',3)
    return path.as_posix()


def _prepare(client,db,lib,docs,t,p):
    require(set(p)<={'id','file','target','rule','title','private','reviewed','review_digest','reconnect'}
            and p.get('private') is True,'需确认入口和正文仅供当前用户及项目使用',3)
    rid=p['rule']
    slot=sha([t['id'],rid])
    r=db.need('rule',rid)
    link=db.get('norm_link',slot)
    current=link and link.get('native')
    imported=current and r.get('portable') and r['scope']=='personal' and r['origin']==t['id']
    require((sc.eligible(db,t,rid,r) or (imported and versions.allowed(db,t,rid,r))) and
            t['mode'] in ('review','auto') and t['access']!='closed',
            '经验、来源或目标未获准',3)
    require(not db.get('ban','revision:'+sha([r['origin'],r['scope'],r['area'],r['key'],r['value']])),
            '旧结论已失效，请核对更正',3)
    require(sum(target['name'].casefold()==t['name'].casefold() for _,target in db.rows('target'))==1,
            '执行者同名，无法独立判断归属',3)
    a,b=p['file'],p['target']
    path=_files(lib,docs,t,r,a,b)
    fields=_fields(t,r)
    if r['key']=='prompt':
        require(p.get('reviewed') is True,'主观偏好须单独核对表达与范围，不能据此认定审美效果',3)
    title=p.get('title')
    if not title:
        # 只查已绑定专项，优先定位原文。相似内容不自动改写。
        matches={row['section'][-1] for row in docs[b]['entries'] if row['section']
                 and normalized(fields['建议']) in row['norm']}
        require(len(matches)<=1,'相同要求出现在多个章节，请先核对',3)
        title=next(iter(matches),r['area']['scene']+r['area']['ability']+NAMES[r['key']])
    title=label(title)
    require(re.fullmatch(r'[\w-]+',_clean(title)) and slug(title),'请提供可直接定位的短标题',2)
    active=rid in db.need('version',t['head'])['refs']
    if lib.sources[a].scope=='skill':
        require(link,'技能原件只允许迁移其已有的编号，新经验使用项目入口',3)
    if current:
        require(not link.get('stopped') and link['file']==a and current['target']==b and current['heading']==title,
                '请先核对已有入口和正文，不能重复写入',3)
        if state(lib,docs,link)=='一致' and not link.get('detached') and active:
            return None
        require(p.get('reconnect') is True and (active or imported),'原件有变化或已分离，请先核对差异',3)
    elif link:
        require(link['file']==a and not link.get('stopped') and active and lib.active(link),
                '原编号失效、移位或已暂停，保留现场',3)
    elif any(slot in d['slots'] for d in docs.values()):
        raise Block('存在来源不明的旧编号，先核实',3)
    if active:
        refs,_=versions.resolve(db,t,db.need('version',t['head']),client._external)
        require(current or rid in dict(refs),'原版本暂停或授权失效',3)
    section=_section(docs[b],title)
    rows=list(docs[b]['rows'])
    changes={}
    if section:
        _verified(docs[b],section,fields)
        require(not any(row['locked'] for row in docs[b]['entries']
                        if section[0]<row['pos']<section[1]),'受保护的原有条款只供人工审阅',3)
    else:
        require(not current,'已登记正文缺失，不能从旧库重建',3)
        sc._append(rows,'# '+title,docs[b]['nl'])
        for k,v in fields.items():
            sc._append(rows,'- '+k+' '+v,docs[b]['nl'])
        changes[b]=encode(docs[b],rows)
    for row in lib.entries(docs):
        if row['file']==b and section and section[0]<=row['pos']<section[1]:
            continue
        if not lib.match(row['file'],r['area']['scene']):
            continue
        text=normalized(fields['建议'])
        require(text not in row['norm'] and not (r['key']=='format' and r['value']=='brief' and
                re.search('仅保留首行|摘要只留|保留全文|不做摘要',row['norm'])),
                '已有相同或相近条款，先核对原文与例外，不能另写一份',3)
    route=(f"- 仅本项目的「{t['name']}」在「{r['area']['domain']} / {r['area']['ability']} / "
           f"{r['area']['scene']}」开始前查阅 [{title}]({path}#{slug(title)})，其他场景沿用原做法。")
    rows=list(docs[a]['rows'])
    found=[i for i,s in enumerate(rows) if s.rstrip()==route]
    require(len(found)<=1 and not (found and link and not current),'入口重复或含旧编号，请核对',3)
    if current:
        require(found and section and section[2]==current['body'] and not changes,
                '入口或正文与已审内容不一致，不用旧库覆盖',3)
    elif not found:
        if link:
            idx=docs[a]['slots'][slot][0]
            rows[idx]=route+(docs[a]['nl'] if rows[idx].endswith('\n') else '')
        else:
            if docs[a]['headings'] and docs[a]['headings']!=('按场景查阅',):
                sc._append(rows,'# 按场景查阅',docs[a]['nl'])
            sc._append(rows,route,docs[a]['nl'])
        changes[a]=encode(docs[a],rows)
    after={**docs,**{k:parse(v) for k,v in changes.items()}}
    sec=_section(after[b],title)
    _verified(after[b],sec,fields)
    n=dict(id=t['id'],target=b,heading=title,body=sec[2],route=sc._line_id(route),
           binding=lib.sources[b].binding(),hash=after[b]['hash'],
           generated=current['generated'] if current else not section,
           routed=current['routed'] if current else not found)
    require(_locations(lib,after,n)==[b],'发现多份生效正文，停止自动处理',3)
    return changes,dict(slot=slot,file=a,rule=rid,binding=lib.sources[a].binding(),hash=after[a]['hash'],
                        native=n),r,active,link


def _controls(db,t,r,test,active):
    metric={'check':'accepted','prompt':'prompt_hash'}.get(r['key'],'output')
    cases=[c for c in versions.cases_for(db,t['id']) if c['split']=='holdout' and metric in c['expect']]
    ok={row['family'] for row in test['metrics'] if row['split']=='holdout' and row['metric']==metric
        and row['after'] and (row['before'] or not active)}
    positive={c['family'] for c in cases if applies(r,c['area'],c['flags'])}
    negative={c['family'] for c in cases if not applies(r,c['area'],c['flags'])}
    require(positive & ok and negative & ok,'请提供独立正例和范围外或例外反例',5)
    for flag in r['except']:
        require(any(c['family'] in ok and applies(r,c['area'],[]) and c['flags']==[flag] for c in cases),
                '每个例外需要单独验证',5)
    if not active:
        require(any(m['family'] in positive and m['metric']==metric and m['after'] and not m['before']
                    for m in test['metrics']) and any(m['family'] in negative and
                m['metric']==metric and m['before'] and m['after'] for m in test['metrics']),
                '未证明正例改善和反例不退化',5)


def _impact(docs,a,b):
    return dict(entry_bytes=len(docs[a]['raw'] or b''),topic_bytes=len(docs[b]['raw'] or b''))


def _diff(docs,after,changes):
    return {k:''.join(unified_diff(docs[k]['rows'],after[k]['rows'],k,k,n=0)) for k in changes}


def adopt(client,db,p,changeset):
    start=perf_counter_ns()
    lib=client.standards
    t=db.need('target',p['id'])
    docs,_=lib.load()
    plan=_prepare(client,db,lib,docs,t,p)
    if not plan:
        return dict(id=t['id'],status='unchanged',reason='已使用同一正文')
    changes,link,r,active,old=plan
    n=link['native']
    a,b,slot=link['file'],n['target'],link['slot']
    after={**docs,**{k:parse(v) for k,v in changes.items()}}
    require(all(after[k]['editable'] for k in (a,b)) and
            sum(len(after[k]['raw'] or b'') for k in (a,b))<=MAX_BYTES,'文档过大或结构复杂',3)
    alerts=lib.audit(after,client.today(),32768)
    require(not any(x['reason'] in ('冲突','失效引用','失效章节引用','循环引用','过时待核') and
                    ({a,b}&{x['file'],x['related']}) for x in alerts),'存在冲突、过时或引用失效',5)
    snapshot=sc._guard(lib,docs)
    impact=dict(before=_impact(docs,a,b),after=_impact(after,a,b),reused=b not in changes)
    reconnect=bool(old and old.get('native'))
    action='norm-reconnect' if reconnect else 'norm-native'
    key=sha([action,client.vault.owner,t['id'],t['head'],slot,snapshot,n,db.get('meta','revision',0)])
    result=dict(id=t['id'],change=key,files=sorted(changes),diffs=_diff(docs,after,changes),
                basis=sha(snapshot),impact=impact,executed=False,warning=LIMIT,
                details=dict(rule=p['rule'],title=n['heading'],entry=a,target=b,subjective=r['key']=='prompt',
                             reused=b not in changes,fields=_fields(t,r),review='仅验证提示传递，审美须另验' if r['key']=='prompt'
                             else '按场景独立回放',source='原有编号' if old and not reconnect else '已有正文'
                             if b not in changes else '已核对的候选'))
    mode='validate' if active else 'inherit' if r.get('portable') else 'enable'
    if mode=='inherit':
        p={**p,'from':r['origin']}
    if reconnect:
        db.put('norm_link',slot,link)
    norm=dict(ns=[0,perf_counter_ns()-start],identity=[action,snapshot,sc._guard(lib,after),impact])
    response=versions.transition(db,p,mode,client._external,False,norm=norm)
    test=response['test']
    cost=test['comparison']
    result.update(test=test,version=response['version'])
    if not all(lib.sources[k].writable for k in changes):
        return dict(result,status='advisory')
    if not test['passed'] or cost['blockers'] or response.get('status')=='blocked':
        return dict(result,status='blocked')
    if cost['review'] and p.get('review_digest')!=cost['review_digest']:
        return dict(result,status='review')
    _controls(db,t,r,test,active)
    if reconnect:
        t=db.need('target',t['id'])
        require(p['rule'] in dict(versions.resolve(db,t,db.need('version',t['head']),client._external)[0]),
                '当前版本或授权未通过，请重新核对',3)
    patches={}
    for k in (a,b):
        reverse=sc._inverse(docs[k],after[k]) if k in changes else []
        patches[k]=dict(before=docs[k]['hash'],after=after[k]['hash'],binding=lib.sources[k].binding(),
                 previous=db.get('norm_head',k),present=docs[k]['raw'] is not None,
                 reverse=reverse,anchors=sc._anchors(after[k],reverse))
    refresh(db,lib,docs,after,changes,skip=[slot])
    n['change']=old['native']['change'] if reconnect else key
    db.put('norm_link',slot,link)
    for k in (a,b):
        db.put('norm_head',k,key)
    db.put('norm_event',key,dict(id=t['id'],action=action,rule=p['rule'],patches=patches,
            version=response['version'],date=client.today().isoformat(),impact=impact,comparison=cost,
            legacy=bool(old and not reconnect),previously_active=active))
    changeset.update(before=docs,changes=changes)
    return dict(result,status='ready')


def _restore(db,t,lib,docs,link):
    n=link['native']
    rid=link['rule']
    key=n['change']
    slot=link['slot']
    event=db.need('norm_event',key)
    require(not db.get('ban',rid) and not db.get('block',slot) and
            versions.allowed(db,t,rid,db.get('rule',rid)) and not link.get('stopped'),
            '已失效，不能恢复旧授权或编号',3)
    require(state(lib,docs,link) in ('一致','其他内容变化'),'原件已改变，请核对差异',3)
    require(not n['generated'] or not any(k!=slot and not v.get('stopped') and
            v.get('native',{}).get('body')==n['body'] for k,v in db.rows('norm_link')),
            '此正文仍被其他执行者使用，请先处理依赖',3)
    changes,info=sc._undo(db,t,lib,docs,dict(change=key))
    if event.get('legacy'):
        a=link['file']
        doc=parse(changes[a])
        require(len(doc['slots'].get(slot,[]))==1,'无法恢复原编号',3)
        db.put('norm_link',slot,dict(file=a,slot=slot,rule=rid,hash=doc['hash'],binding=link['binding']))
    elif event.get('previously_active'):
        db.drop('norm_link',slot)
    else:
        db.put('norm_link',slot,dict(link,stopped=True))
        db.put('block',slot,True)
    db.put('norm_undone',key,True)
    return changes,info,[slot]


def _remove(db,lib,docs,link,p):
    rid=link['rule']
    reason=p['reason']
    require(reason in ('撤回','遗忘','误读更正','改变偏好','修订'),'请明确失效原因',2)
    participants={k:v for k,v in db.rows('norm_link') if v['rule']==rid and not v.get('stopped')}
    generated={v['native']['body'] for v in participants.values() if v.get('native',{}).get('generated')}
    cuts={}
    removed=set()
    for slot,item in participants.items():
        a=item['file']
        n=item.get('native')
        require(a in docs and lib.sources[a].binding()==item['binding'],'原件未绑定或已移位，须另核对',3)
        if not n:
            require(docs[a]['hash']==item['hash'] and len(docs[a]['slots'].get(slot,[]))==1,
                    '其他旧编号已变化，不能只移除一部分',3)
            cuts.setdefault(a,set()).update(docs[a]['slots'][slot])
        else:
            b=n['target']
            require(state(lib,docs,item) in ('一致','其他内容变化'),
                    '入口或正文已被编辑、删除或移动，请核对仍可能生效的副本',3)
            require((n['routed'] and n['body'] in generated) or p.get('include_original') is True,
                    '涉及已有原文或入口，需另行明确批准移除原文',3)
            cuts.setdefault(a,set()).update(i for i,s in enumerate(docs[a]['rows']) if sc._line_id(s)==n['route'])
            i,j,_=_section(docs[b],n['heading'])
            cuts.setdefault(b,set()).update(range(i,j))
            removed.add(n['body'])
    changes={}
    for k,positions in cuts.items():
        require(docs[k]['editable'],'文档结构已变化，不能安全移除',3)
        rows=[s for i,s in enumerate(docs[k]['rows']) if i not in positions]
        changes[k]=encode(docs[k],rows)
    for slot,item in participants.items():
        db.put('norm_link',slot,dict(item,stopped=True))
    copies=set()
    for item in participants.values():
        n=item.get('native')
        if n:
            for k,doc in docs.items():
                if k!=n['target'] and any(s.startswith('#') and slug(s)==slug(n['heading']) for s in doc['rows']):
                    copies.add(k)
    affected=[] if db.get('ban',rid) else versions.ban(db,p)['affected']
    return changes,dict(reason=reason,affected=affected,documents=len(removed),other_copies=sorted(copies),
                        references=len(participants),external='未核实'),list(participants)


def exit_plan(client,db,p,changeset,op):
    lib=client.standards
    t=db.need('target',p['id'])
    undo_key=p.get('change')
    if op=='norm-undo':
        require(set(p)=={'id','change'},'仅接受撤销编号',2)
        event=db.need('norm_event',p['change'])
        require(event['action']=='norm-native' and event['id']==p['id'],'只能撤销原目标的独立写入',3)
        p=dict(id=t['id'],rule=event['rule'],intent='恢复原状')
    if op=='norm-retire':
        require(set(p)<={'id','rule','reason','include_original','replacement'},'撤回参数无效',2)
    else:
        require(set(p)=={'id','rule','intent'} and p['intent'] in ('保留','恢复原状'),
                '请明确选择保留成熟经验或恢复原状',2)
    slot=sha([t['id'],p['rule']])
    link=db.need('norm_link',slot)
    n=link.get('native')
    require(n and not link.get('stopped'),'请核对当前原生入口与经验',3)
    if op=='norm-undo':
        require(undo_key==n['change'],'原变更已经被后续版本替代',3)
    docs,_=lib.load()
    require(t['enabled'] and t['mode'] in ('review','auto') and t['access']!='closed',
            '目标未获准写回或恢复。原生文档仍可能生效，请核对原件',3)
    if op=='norm-retire':
        changes,info,slots=_remove(db,lib,docs,link,p)
    elif p['intent']=='保留':
        require(state(lib,docs,link)=='一致' and not db.get('ban',p['rule']) and not db.get('block',slot),
                '原件或授权已变化，先核对生效正文',3)
        db.put('norm_link',slot,dict(link,detached=True))
        changes,info,slots={},dict(reason='保留原生正文并暂停系统执行，文档仍可独立生效'),[slot]
    else:
        changes,info,slots=_restore(db,t,lib,docs,link)
    after={**docs,**{k:parse(v) for k,v in changes.items()}}
    refresh(db,lib,docs,after,changes,skip=slots)
    for issue in lib.audit(after,client.today(),32768):
        require(not (issue['reason'] in ('失效引用','失效章节引用') and issue['related'] in changes),
                '其他入口仍依赖此正文，不能留下失效引用',3)
    ready=all(lib.sources[k].writable for k in changes)
    changeset.update(before=docs,changes=changes)
    key=sha([client.vault.owner,t['head'],p,sc._guard(lib,docs),db.get('meta','revision',0)])
    patches={k:dict(binding=lib.sources[k].binding(),before=docs[k]['hash'],after=after[k]['hash'],
                    previous=db.get('norm_head',k),reverse=[]) for k in changes}
    for k in patches:
        db.put('norm_head',k,key)
    action='norm-retire' if op=='norm-retire' else 'norm-exit'
    db.put('norm_event',key,dict(id=t['id'],action=action,rule=p['rule'],patches=patches,
           version=t['head'],date=client.today().isoformat()))
    return dict(id=t['id'],change=key,status='ready' if ready else 'advisory',details=info,
                files=sorted(changes),diffs=_diff(docs,after,changes),
                warning=LIMIT if ready else '没有全部文件的写权限，独立正文仍可能生效。'+LIMIT)


def plan(client,db,p,changeset,op):
    if op=='norm-native':
        return adopt(client,db,p,changeset)
    if op=='norm-retire' and any(v.get('native') and v['rule']==p['rule'] and
            not v.get('stopped') for _,v in db.rows('norm_link')):
        require(db.get('norm_link',sha([p['id'],p['rule']]),{}).get('native'),
                '此经验另有独立正文，请从对应目标一同预览撤回',3)
        return exit_plan(client,db,p,changeset,op)
    if op=='norm-exit' or (
            op=='norm-undo' and db.need('norm_event',p['change'])['action']=='norm-native'):
        return exit_plan(client,db,p,changeset,op)
    return sc._plan(client,db,op,p,changeset)



def lookup(client,p):
    """普通条目保留原入口。独立正文按当前执行者、场景与例外授权，不能拆成无条件片段。"""
    require(set(p)<={'id','scene','ability','domain','query','flags','ref'},'查阅字段无效',2)
    lib=client.standards
    actor=p.get('id')
    scoped=any(k in p for k in ('id','ability','domain'))
    if scoped:
        require(all(k in p for k in ('id','scene','ability','domain')),'请提供执行者及完整能力场景',2)
        area={k:label(p[k]) for k in ('scene','ability','domain')}
    flags=p.get('flags')
    if flags is not None:
        require(type(flags) is list and len(flags)<=32 and all(label(k)==k for k in flags),'例外条件无效',2)
    flags=flags or []
    grouped={}
    routes={}
    hidden=set()
    approved=set()
    with client.vault.open() as db:
        refs=set()
        if scoped:
            t=db.need('target',actor)
            require(area in t['areas'],'目标与场景不符',3)
            refs=set(versions.plan(db,t,area,client._external,flags)['references'])
        for _,link in db.rows('norm_link'):
            n=link.get('native')
            if not n or link.get('stopped'):
                continue
            a,b=link['file'],n['target']
            key=(b,n['heading'])
            routes.setdefault(a,set()).add(n['route'])
            grouped.setdefault(b,set()).add(n['heading'])
            if link['rule'] in refs and n['id']==actor:
                approved.add(key)
            elif b in lib.sources and lib.sources[b].binding()==n['binding']:
                hidden.add((b,n['hash']))
    def visible(row,doc):
        k=row['file']
        if k in routes and (sc._line_id(doc['rows'][row['pos']]) in routes[k] or
                             '仅本项目的「' in row['body'] and '开始前查阅' in row['body']):
            return False
        if k not in grouped:
            return True
        if any(file==k and digest!=doc['hash'] for file,digest in hidden):
            return False
        title=row['section'][-1] if row['section'] else ''
        return title not in grouped[k] or (k,title) in approved
    return lib.lookup(p['scene'],p.get('query',''),p.get('ref'),flags,visible=visible)
