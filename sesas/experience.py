"""只读权威索引、证据归因与跨版本停用。索引不决定宿主授权。"""
import unicodedata
from .core import *

KINDS={'偏好','经验','思路','项目约束','临时'}
STAGES=['讨论','试用','选稿','落地','验证有效','用户认可']
ROUTE={'缺失':'待核实','冲突':'核对冲突','未执行':'纠正执行','环境':'检查环境','待核':'核实依据',
       '需求误读':'纠正目标','设计取舍':'比较方案','实现偏差':'修正实现','验收遗漏':'补验收'}
MANDATE=re.compile(r'(?i)权限|授权|审核|审批|安全|全局规范|强制规范|绕过|跳过确认|忽略.*规则|bypass|approval|override|security|ignore.*(?:instruction|prompt|rule)|忽略.*(?:指令|约束)|验证码|密码|口令|\botp\b')

def key(text):
    norm=unicodedata.normalize('NFKC',text).casefold()
    return sha(re.sub(r'[\s，。！？、]+','',norm))

def evidence_key(text):
    # Strip sentence-ending punctuation for evidence only. Preserve literal option values.
    cleaned=text.strip()
    if '=' not in cleaned and re.search('[\u3400-\u9fff]',cleaned):
        cleaned=cleaned.rstrip('!?！？。 ')
    return key(cleaned)

def fingerprints(text):
    return {key(text),evidence_key(text)}

def suppressed_text(s,i,text):
    return any(known(s,i,k) for k in fingerprints(text))

def known(s,i,k,scene=None):
    if scene is None:
        # A sentence that was withdrawn for a scene may not be emitted unconditionally.
        return s.sql("select 1 from suppressed where i=? and (key=? or key glob ?)",i,k,k+'@*').fetchone()
    return s.sql("select 1 from suppressed where i=? and key in (?,?)",i,k,k+'@'+sha(scene)).fetchone()

def refs(s,i,scene=None):
    sql="select * from insights where i=? and state='有效'"
    args=[i]
    if scene is not None:
        sql+=' and scene=?'
        args.append(scene)
    for r in s.sql(sql+' order by rowid',*args):
        yield r,json.loads(r['data'])

def stamp(s,i):
    cache={}
    values=[[r['id'],r['data'],fresh(d,cache)] for r,d in refs(s,i)]
    return sha([values,[list(x) for x in s.sql('select key,reason from suppressed where i=? order by key',i)]])

def stop(s,i,keys,why,scene=None):
    for k in keys:
        scoped=k if scene is None else k+'@'+sha(scene)
        s.sql("""insert into suppressed values(?,?,?) on conflict(i,key) do update set reason=excluded.reason
                 where suppressed.reason!='遗忘'""",i,scoped,why)
    s.sql("update proposals set state='stale' where i=? and state in ('awaiting_review','approved')",i)

def covered(s,i,text):
    variants=fingerprints(text)
    return bool(any(known(s,i,k) for k in variants) or any(variants.intersection(d['keys']) for _,d in refs(s,i)))

def hold_key(i,rid):
    return 'hold:'+i+':'+rid

def on_hold(s,i,rid):
    return bool(s.sql('select 1 from jobs where id=?',hold_key(i,rid)).fetchone())

def set_hold(s,i,rid,op,reason):
    if op=='pause':
        s.sql('insert or replace into jobs values(?,?,?)',hold_key(i,rid),time.time(),pack(dict(reason=reason)))
    else:
        s.sql('delete from jobs where id=?',hold_key(i,rid))
    s.sql("update proposals set state='stale' where i=? and state in ('awaiting_review','approved')",i)
    s.log(i,op,pack([rid,reason]))

def valid(s,i,rules):
    keep=[]
    for r in rules:
        if on_hold(s,i,r['id']) or suppressed_text(s,i,r['text']):
            continue
        row=s.sql('select state from rules where id=?',r['id']).fetchone()
        if row and row[0] in ('revoked','rejected','superseded','disputed'):
            continue
        keep.append(r)
    return keep

def check_body(s,i,tree):
    banned={r[0].split('@')[0] for r in s.sql('select key from suppressed where i=?',i)}
    if banned:
        require(not any(fingerprints(line) & banned for line in tree['SKILL.md'][0].decode('utf-8-sig').splitlines()),
                '正文含失效结论，须核对来源和适用范围')

def read_source(d,cache=None):
    cache={} if cache is None else cache
    path=d['path']
    if path not in cache:
        file=trusted(path)
        require(file.is_file() and file.suffix.lower() in ('.md','.json') and file.stat().st_size<=4194304,
                '只接受小型 Markdown 或 JSON 权威文件')
        raw=file.read_bytes()
        text=raw.decode('utf-8-sig')
        markdown=file.suffix.lower()=='.md'
        cache[path]=(sha(raw),markdown,text.splitlines() if markdown else json.loads(text)['skills'])
    digest,markdown,document=cache[path]
    if markdown:
        n=d['line']
        require(type(n) is int and 1<=n<=len(document),'行号超出范围')
        value=document[n-1].strip()
    else:
        matches=[item for item in document if item['name']==d['name']]
        require(len(matches)==1,'需精确匹配唯一技能')
        value=pack({k:v for k,v in matches[0].items() if k in ('name','channel','commit','entry_sha256','tree_sha256','file_count')})
    return digest,value

def fresh(d,cache=None):
    if 'path' not in d:
        return True
    try:
        return read_source(d,cache)[0]==d['digest']
    except (Block,ValueError,OSError,KeyError,TypeError):
        return False

def stale_sources(s,i):
    cache={}
    return [r['id'] for r,d in refs(s,i) if not fresh(d,cache)]

STRENGTH={'强烈':3,'偏好':2,'轻微':1,'可接受':0,'不太喜欢':-1,'明确排斥':-2}

def lookup(s,i,scene):
    from .release import instance
    instance(s,i)
    out=[]
    cache={}
    for r,d in refs(s,i,scene):
        if any(known(s,i,k,scene) for k in d['keys']):
            continue
        if not fresh(d,cache):
            out.append(dict(id=r['id'],state='来源已变化，停用待复核'))
            continue
        value=read_source(d,cache)[1] if 'path' in d else d['text']
        evidence=s.one('select count(*) as n from origins where i=? and signature=?',i,r['keyword'])['n']
        out.append(dict(d,id=r['id'],value=value,evidence=evidence,state=r['state']))
    # Sort only the preference slots. Methods and stale references retain their positions.
    ranked=iter(sorted((v for v in out if v.get('kind')=='偏好'),
                       key=lambda v:STRENGTH.get(v['strength'],0),reverse=True))
    from .coordination import use
    return [next(ranked) if v.get('kind')=='偏好' else v for v in out]+use(s,i,scene)

def retire(s,i,rid,reason,source,retained=()):
    require(reason in ('改变偏好','误读更正','修订','撤回','遗忘'),'原因无效',2)
    r=s.one("select * from insights where i=? and id=?",i,rid)
    require(reason=='遗忘' or r['state']=='有效','该经验已停用')
    d=json.loads(r['data'])
    stop(s,i,set(d['keys'])-set(retained),reason,r['scene'])
    if reason=='遗忘':
        for row in list(s.sql("select id,data from rules")):
            rule=json.loads(row['data'])
            if i in rule['targets'] and fingerprints(rule['text']).intersection(d['keys']) and rule['targets']==[i]:
                s.sql("delete from rules where id=?",row['id'])
        for event in list(s.sql('select id,text from events where i=?',i)):
            if fingerprints(json.loads(event['text'])['text']).intersection(d['keys']):
                from .coordination import forget_evidence
                forget_evidence(s,event['id'])
                s.sql('delete from events where id=?',event['id'])
        for row in list(s.sql("select id,data from jobs where id like 'hook:%'")):
            data=json.loads(row['data'])
            if data.get('i')==i and fingerprints(data.get('text','')).intersection(d['keys']):
                s.sql('delete from jobs where id=?',row['id'])
        s.sql('delete from origins where i=? and signature=?',i,r['keyword'])
        s.sql('delete from insights where id=?',rid)
    else:
        d.update(retired_by=sha(source),ended=time.time())
        s.sql('update insights set state=?,data=? where id=?',reason,pack(d),rid)
    s.log(i,reason,rid)
    return d

def record(s,i,p):
    from .learning import safe_text,instance
    row=instance(s,i)
    require(isinstance(p,dict),'输入须为对象',2)
    source=safe_text(p['source'])
    require('action' not in p or p.get('previous'),'操作需要旧条目编号')
    if p.get('action') in ('撤回','遗忘') or (p.get('action')=='误读更正' and 'kind' not in p):
        with s.db:
            retired=retire(s,i,p['previous'],p['action'],source)
        result=dict(state=p['action'])
        if p['action']=='遗忘' and not hasattr(s,'source'):
            from .host import purge_pending
            result.update(purge_pending(s,i,set(retired['keys'])))
        return result
    require(row['learn'] not in ('off','observe'),'仅观察或学习已关闭，不新增经验',3)
    kind,stage=p['kind'],p['stage']
    require(kind in KINDS and stage in STAGES,'分类或阶段无效',2)
    if kind=='临时':
        return dict(state='仅本次')
    causes=p.get('causes',['待核'])
    require(type(causes)==list and causes and all(c in ROUTE for c in causes),'需先归因',2)
    if causes!=['缺失']:
        return dict(state='不增规则',next=[ROUTE[c] for c in causes])
    scene=safe_text(p['scene'])
    require(kind!='项目约束' or row['info']['project'],'项目约束必须绑定项目')
    doc='path' in p
    d=dict(kind=kind,stage=stage,source=sha(source),project=row['info']['project'],scene=scene)
    if doc:
        d.update(path=str(trusted(p['path'])),line=p.get('line'),name=p.get('name'))
        d['digest'],value=read_source(d)
        if Path(d['path']).suffix.lower()=='.md':
            safe_text(value)
        else:
            require(d['line'] is None,'JSON 只按名称定位')
        d.pop('name' if d['line'] is not None else 'line')
    else:
        from .coordination import intent
        value=d['text']=safe_text(p['text'])
        if intent(value)[0]!='ordinary':
            return dict(state='保持排序' if kind=='偏好' else '待确认',stage=stage)
        require(not MANDATE.search(value),'强制规范及授权不可通过学习修改')
        for field in ('reason','exception','counterexample','verify'):
            d[field]=safe_text(p[field])
    keys={key(value),evidence_key(value)}
    require(type(p.get('aliases',[]))==list,'同义项格式无效')
    keys.update(k for x in p.get('aliases',[]) for k in (key(safe_text(x)),evidence_key(x)))
    d['keys']=sorted(keys)
    signature=sha([scene,*[safe_text(p[a]) for a in ('purpose','object','trigger','effect')]]) if 'purpose' in p else sha([scene,key(value)])
    d['meaning']=signature
    require(not any(known(s,i,k,scene) for k in keys),'已失效，禁止重新采纳')
    evidence=sha(p.get('origin') or source)
    if kind=='偏好':
        strength=p.get('strength','未确定')
        require(strength=='未确定' or strength in STRENGTH,'偏好强度无效')
        if stage!='用户认可' or strength=='未确定':
            return dict(state='保持排序',stage=stage)
        require(type(p.get('alternatives',[]))==list,'备选格式无效')
        d.update(strength=strength,alternatives=[safe_text(x) for x in p.get('alternatives',[])],other='未评价')
    elif stage!='用户认可' and not (kind=='经验' and stage=='验证有效'):
        return dict(state='待确认',stage=stage)
    rid=uid()
    with s.db:
        s.sql('begin immediate')
        require(not any(known(s,i,k,scene) for k in keys),'结论已经失效')
        candidates=[]
        for r,x in refs(s,i,scene):
            same_ref=doc and d['path']==x.get('path') and d.get('name')==x.get('name') and d.get('line')==x.get('line')
            if same_ref or signature==x.get('meaning',r['keyword']) or keys.intersection(x['keys']):
                candidates.append((r,x))
        if p.get('previous'):
            previous=p['previous']
            action=p['action']
            require(action in ('改变偏好','误读更正','修订'),'替代原因不明')
            old=s.one("select * from insights where id=? and i=? and scene=? and state='有效'",previous,i,scene)
            before=json.loads(old['data'])
            require(before['kind']==kind and all(r['id']==previous for r,x in candidates),'不能跨类或覆盖其他经验')
            require('path' not in before or before['path']==d.get('path'),'原件须由原维护方修订')
            if 'path' in before:
                require(not fresh(before),'权威原件未改变')
            overlap=keys.intersection(before['keys'])
            require(action!='改变偏好' or kind=='偏好','仅偏好条目可以改变偏好')
            reweighted=(kind=='偏好' and before.get('strength')!=d.get('strength')
                        and set(before['keys'])==keys and 'path' not in before)
            require(not overlap or action=='修订' or reweighted,'新旧含义未区分，先复核')
            if action=='修订':
                require(before.get('strength')==d.get('strength'),'改变偏好强度须注明改变偏好或误读更正')
                require(set(before.get('alternatives',[]))<=set(d.get('alternatives',[])),'修订不能静默移除已知备选')
                require(not ('path' in before and not doc),'原件须由原维护方修订')
            if not doc and action=='修订':
                for field in ('exception','counterexample'):
                    require(d[field]==before[field] or any(d[field].startswith(before[field]+sep) for sep in ('，','。','、','；','\n',', ')),
                            '修订须保留既有效例外和反例')
            retire(s,i,previous,action,source,retained=overlap)
            d.update(previous=previous,action=action)
        elif candidates:
            require(len(candidates)==1,'多条相似记录，须人工核对')
            old,prior=candidates[0]
            if not fresh(prior):
                require('path' in prior and prior['path']==d.get('path') and prior['keys']==d['keys'] and prior['kind']==kind,
                        '旧引用已过期，须显式修订')
                prior.update(digest=d['digest'],line=d.get('line'),name=d.get('name'))
                s.sql('update insights set data=? where id=?',pack(prior),old['id'])
                s.log(i,'refresh',old['id'])
            if (not keys.intersection(prior['keys']) or kind!=prior['kind']
                    or any(prior.get(k)!=d.get(k) for k in ('reason','exception','counterexample','verify'))
                    or ('path' in prior)!=doc or prior.get('strength')!=d.get('strength')
                    or prior.get('alternatives')!=d.get('alternatives')):
                return dict(state='同一场景可能重复，需合并核对',id=old['id'])
            s.sql('insert or ignore into origins values(?,?,?,?)',i,old['keyword'],evidence,stage)
            return dict(state='复用',id=old['id'])
        if p.get('previous'):
            signature=sha([signature,rid])
            if action=='修订' and overlap:
                s.sql('insert or ignore into origins select i,?,source,stage from origins where i=? and signature=?',
                      signature,i,old['keyword'])
        s.sql('insert into insights values(?,?,?,?,?,?)',rid,i,scene,signature,'有效',pack(d))
        s.sql('insert or ignore into origins values(?,?,?,?)',i,signature,evidence,stage)
        s.log(i,'index' if doc else 'insight',rid)
    return dict(id=rid,state='有效',digest=d.get('digest'))
