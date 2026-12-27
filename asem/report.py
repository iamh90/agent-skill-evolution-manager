from html import escape
from .learning import *

CSS="""*{box-sizing:border-box}body{margin:0;background:#f5f8f8;color:#192f35;font:1rem/1.6 "Segoe UI","Microsoft YaHei",sans-serif;font-variant-numeric:tabular-nums}main,aside{overflow-wrap:anywhere;max-width:1010px;margin:auto;padding:32px 24px}h1{font-size:1.6rem;margin:0 0 4px}p{margin:4px 0 20px;color:#4c666d}button,input,select{font:inherit;color:inherit;background:white;border:1px solid #789295;border-radius:7px;min-height:44px;padding:7px 12px;max-width:100%}input{min-width:0;caret-color:#155b56}button,select{cursor:pointer}html{scrollbar-color:#789295 #e6efef}button:hover,button[aria-pressed=true]{background:#155b56;color:white}button[aria-pressed=true]{font-weight:700}button:active{background:#123b38}:focus-visible{outline:3px solid #2872bc;outline-offset:3px}nav,header{max-width:100%;min-width:0;display:flex;gap:10px;align-items:center;flex-wrap:wrap}header{justify-content:space-between;margin:12px 0 24px}section{background:white;border-top:3px solid #18645e}.row{padding:18px;display:grid;grid-template-columns:minmax(0,1.05fr) minmax(0,1fr) minmax(0,2fr) minmax(0,1fr);gap:16px;align-items:baseline;border-bottom:1px solid #d7e2e3;overflow-wrap:anywhere}.head{background:#e6efef;color:#3d595e;padding-block:10px;font-size:.9rem}small{display:block;color:#50676b;font-size:.85rem}strong{color:#12615b}.issue{color:#993a18}code{font-size:.9rem}footer{padding-top:20px;color:#526567}::selection{background:#b7e5dc;color:#112c29}[hidden]{display:none!important}@media(max-width:700px){.head{display:none}.row{grid-template-columns:1fr 1fr;gap:8px}.row span{grid-column:1/-1}main,aside{padding:18px 14px}} input::placeholder{color:#52676d} .row>span small{margin-top:4px} .row code{color:#354f55} @media(max-width:700px){.row code{grid-column:1/-1}.row code:before{content:'当前版本 '}} p{display:flex;flex-wrap:wrap;gap:2px .8em}time,output{display:inline-block;white-space:nowrap}section{container-type:inline-size}@container(max-width:19rem){.row{grid-template-columns:minmax(0,1fr)}}@media(max-width:475px){nav{width:100%;justify-content:flex-end}input{width:100%}h1{font-size:1.3rem;text-wrap:balance}.row{padding:14px}}"""
JS="""const q=document.querySelector('input'),f=document.querySelector('select'),rows=[...document.querySelectorAll('article')];
function filter(){let n=0;for(const row of rows){row.hidden=(![row.textContent,row.dataset.id,row.dataset.version].join(' ').toLowerCase().includes(q.value.trim().toLowerCase())||(f.value&&f.value!==row.dataset.status));if(!row.hidden)n++}
document.querySelector('output').textContent=n+' / '+rows.length+' 个技能';document.querySelector('section').hidden=!n;document.querySelector('#empty').hidden=!!n}
q.oninput=f.onchange=filter;document.querySelector('button').onclick=()=>{q.value=f.value='';filter();q.focus()};filter()"""

HANDLING={
    'round':'取整方向相反，已保留当前版',
    'semantic':'个人规则与新版冲突，先核对两者的适用范围',
    'conflict':'合并有冲突，保留当前文件并核对差异',
    'authority':'经验来源有变，请核对原文',
    'drift':'发现外部改动，请核对现场',
    'readonly':'目录为只读，请核对安装位置',
    'access':'文件权限有变，请重新审阅',
    'missing':'无法找到文件，请核对安装位置',
    'source':'作者来源未核实，请先检查来源',
    'sensitive':'疑似含敏感内容，未保存新版本',
    'other':'同步未完成，请在本机预览同步并核对原因'
}

def candidates(s,i):
    result=[]
    stale=0
    for record in s.sql("""select id,state,seal from proposals where i=? and
                          state in ('awaiting_review','approved') order by rowid desc""",i):
        try:
            p=record['id']
            proposal(s,p,inspect=True)
            if record['state']=='approved':
                approval_evidence(s,i,p)
        except (Block,ValueError,OSError,KeyError,TypeError):
            stale+=1
            continue
        test=s.sql("""select data from runs where i=? and json_extract(data,'$.proposal')=?
                     and json_extract(data,'$.digest')=? order by rowid desc limit 1""",i,p,record['seal']).fetchone()
        last=json.loads(test[0]) if test else {}
        from .evaluate import meter_stamp,RUNNER
        if (last.get('runner')!=RUNNER or 'comparison' not in last or
                last.get('meter_stamp')!=meter_stamp(s,i,last['comparison']['ticket'])):
            last={}
        result.append(dict(record,i=i,passed=last.get('passed'),comparison=last.get('comparison')))
    return result,stale

def overview(s,i):
    """Read current signals without running a sync, taking a drift snapshot or trusting a hook."""
    row=instance(s,i)
    name=row['info']['name']
    if SECRET.search(name) or SENSITIVE.search(name) or '/' in name or '\\' in name:
        name='已隐藏名称'
    rel=current(s,row)
    n=s.sql('select count(*) from events where i=? and stamp>?',i,time.time()-604800).fetchone()[0]
    data=dict(id=i,name=name,path=row['path'],learn=row['learn'],updating=row['updating'],active=row['active'],
              last_week=n,rule_count=len(rel['R']),thresholds=thresholds(s,i),pending=[],invalid_count=0,available=False)
    def result(status,note):
        return dict(data,status=status,reason=note)
    if s.sql('select 1 from jobs where id=?','detach:'+i).fetchone():
        return result('已解除','保留版本和经验，停止管理')
    if row['learn']==row['updating']=='off':
        return result('已关闭','学习和升级均已关闭')
    try:
        check_live(s,row,record=False)
    except Block as exc:
        return result('需核对',HANDLING['drift'] if '外部修改' in str(exc) else '无法核对当前目录，请检查路径和权限')
    except OSError:
        return result('需核对','无法读取技能，请检查路径和权限')
    if xp.stale_sources(s,i):
        return result('需核对','经验来源已变化，旧引用已停用')
    sync=s.sql("select data from jobs where id=?",'sync-result:'+i).fetchone()
    latest=json.loads(sync[0]) if sync else {}
    if latest.get('version')!=[row['active'],row['learn'],row['updating']]:
        latest={}
    data['available']=latest.get('available',False)
    pending,stale=candidates(s,i)
    data.update(pending=pending,invalid_count=stale)
    if latest.get('status')=='blocked':
        if latest.get('impact'):
            data['impact']=latest['impact']
        return result('需核对',HANDLING.get(latest.get('category'),HANDLING['other']))
    if pending:
        item=pending[0]
        if item['passed'] is False:
            return result('需核对','候选未通过回归，请查看失败用例')
        if item['state']=='approved':
            return result('待发布','已批准，文件尚未切换')
        if item['passed'] is None:
            return result('待审阅','先查看候选差异并运行回归')
        return result('待审阅','回归通过，请核对候选差异')
    if s.sql('select 1 from jobs where id=?','rebuild:'+i).fetchone():
        return result('需核对','重建未完成，保留现场并重新同步')
    if stale:
        return result('需核对','候选已失效，请重新同步并审阅')
    if xp.valid(s,i,rel['R'])!=rel['R']:
        return result('需核对','有规则已停用，文件仍待同步')
    if data['available']:
        return result('有新版','请预览作者变更，现有文件未改动')
    action=s.sql("""select action from audit where i=? and detail=? and action in
                  ('deploy','rollback','drift_import','bind_source','filtered_restore') order by rowid desc limit 1""",
                 i,row['active']).fetchone()
    if action:
        return result(*{'rollback':('已回滚','已按历史版本恢复，排除失效规则'),
                        'deploy':('已更新','已写入文件，等待宿主验证'),
                        'filtered_restore':('已恢复','恢复时已排除失效规则'),
                        'drift_import':('已记录','已保存外部修改，保留此前版本'),
                        'bind_source':('已核对','已记录作者基准，保留当前文件')}[action[0]])
    if row['learn']=='observe':
        return result('观察中','原件已保存，仅记录使用情况')
    if row['learn']=='off':
        return result('学习已关','仅按升级设置检查作者版本')
    return result('已接管','已保存原件，尚未发布新版本')

def rule_list(s,i=None,rid=None):
    if i:
        instance(s,i)
    out=[]
    for row in s.sql("select * from rules order by rowid desc"):
        if rid and row['id']!=rid:
            continue
        r=json.loads(row['data'])
        if i and i not in r['targets']:
            continue
        # Do not return the body or origin of a suppressed binding in that scope.
        visible=[t for t in r['targets'] if not xp.suppressed_text(s,t,r['text'])]
        if (i and i not in visible) or not visible:
            out.append(dict(id=r['id'],state=row['state'] if row['state']=='revoked' else 'suppressed',targets=[i] if i else r['targets']))
            continue
        signals=[]
        for e in r['evidence']:
            event=s.sql('select i,kind,stamp,text from events where id=?',e).fetchone()
            if event:
                origin=json.loads(event['text']).get('attribution',{'confidence':'早期记录，未核实版本'})
                for field in ('root','grant','bucket'):
                    origin.pop(field,None)
                if i and i!=event['i']:
                    origin.pop('release',None)
                signals.append(dict(kind=event['kind'],stamp=event['stamp'],**origin))
        out.append(dict(r,state=row['state'],signals=signals,
                        paused=[t for t in r['targets'] if xp.on_hold(s,t,r['id'])]))
    if rid:
        require(out,'未找到此范围内的规则',2)
    return out

def review(s,i=None):
    ids=[i] if i else [r[0] for r in s.sql('select id from instances order by path')]
    instances=[overview(s,j) for j in ids]
    rules=rule_list(s,i)
    pending=[p for info in instances for p in info.pop('pending')]
    where=' where i=?' if i else ''
    args=[i] if i else []
    tests=[dict(json.loads(r['data']),i=r['i']) for r in
           s.sql('select i,data from runs'+where+' order by rowid desc limit 10',*args)]
    audit=[dict(r) for r in s.sql('select stamp,i,action,detail from audit'+where+' order by rowid desc limit 25',*args)]
    for event in audit:
        if event['action']=='drift':
            event['detail']='现场已保留，使用 reconcile 核对'
    from .evaluate import focus,followup_for
    current=followup_for(s,i,instance(s,i)['active']) if i else None
    return dict(instances=instances,proposals=pending,rules=rules,recent_tests=tests,
                followup=current,focus=focus([current]+[r.get('comparison') for r in tests]) if i else [],
                monthly=monthly(s,instance_id=i),audit=audit)

def write_report(target,raw):
    target=trusted(target)
    require(not any((p/'SKILL.md').exists() for p in target.parents),'报告不能写进技能目录')
    target.parent.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        staged=Path(tmp)/'report'
        atomic(staged,raw)
        for _ in range(4):
            try:
                if os.name=='nt':
                    staged.rename(target)
                else:
                    os.link(staged,target)
                return target
            except FileExistsError:
                if (target.is_file() and not linked(target) and target.stat().st_nlink==1
                        and target.stat().st_size==len(raw) and target.read_bytes()==raw):
                    return target
                target=target.with_name(target.stem+'-'+uid()[:8]+'.html')
    raise Block('报告文件名被占用，请重试',6)

MEETING_CSS="""
.minutes{margin-bottom:36px;border-bottom:1px solid #bdcdcd}
.minutes h2{font-size:1.55rem;line-height:1.4;margin:0 0 10px;text-wrap:balance}
.minutes p{display:block;margin:6px 0 16px}
.compare{display:grid;grid-template-columns:1fr 1fr;background:white;line-height:1.75}
.compare>div{padding:20px 24px}
.compare>div+div{background:#e1f2ec;color:#104e49}
.compare h3{font-size:1.125rem;margin:0 0 10px}
.compare dl{display:grid;grid-template-columns:6em 1fr;margin:0;row-gap:4px}
.compare dd{margin:0;font-weight:bold}
.minutes .updates{margin:15px 0 4px;color:#192f35}
.minutes small{margin-bottom:14px}
@media(max-width:700px){.compare{grid-template-columns:1fr}.compare>div{padding:14px}.minutes h2{font-size:1.3rem}}
"""

def meeting_preview(original,adopted):
    fields=''.join(f'<dt>{escape(k)}</dt><dd>{escape(v)}</dd>' for k,v in adopted.items())
    return f"""<div class="minutes">
<h2>第四场会议，不用再提醒格式</h2>
<p>前三场会议都确认了同一要求。先写结论，再列任务、负责人和截止时间。测试通过并获批后启用。</p>
<div class="compare"><div><h3>原来的纪要</h3>{escape(original)}</div>
<div><h3>采用经验后</h3><dl>{fields}</dl></div></div>
<p class="updates">两次作者更新都保留了这条经验。第三次更新会改回段落，管理器已拦截。</p>
<small>回滚前的离线演示 · 虚构会议和反馈 · 模拟审批 · 未调用模型</small></div>"""

def report(s,demo=False,*,meeting=None):
    preview=meeting_preview(*meeting) if demo and meeting else ''
    rows=[]
    for (i,) in s.sql('select id from instances order by path'):
        view=overview(s,i)
        name=escape(view['name'])
        status=escape(view['status'])
        note=escape(view['reason'])
        if view['available'] and view['status']!='有新版':
            note+='。另有作者更新'
        ident,version=escape(i),escape(view['active'])
        issue='issue' if status in ('需核对','待审阅') else ''
        n=view['last_week']
        count=view['rule_count']
        article=(f'<article class="row" data-status="{status}" data-id="{ident}" data-version="{version}">'
                 f'<b>{name}<small>{ident[:8]}</small></b><strong class="{issue}">{status}</strong>'
                 f'<span>{note}<small>近 7 天 {n} 条记录 · 当前 {count} 条规则</small></span>'
                 f'<code>{version[:8]}</code></article>')
        rows.append((status,article))

    options=''.join(f'<option>{x}</option>' for x in sorted(set(x for x,_ in rows)))
    body=''.join(x[1] for x in sorted(rows,key=lambda v:{'需核对':0,'待审阅':1,'待发布':2,'有新版':3}.get(v[0],4)))
    import base64
    digest=base64.b64encode(hashlib.sha256(JS.encode()).digest()).decode()
    doc=f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none';style-src 'unsafe-inline';script-src 'sha256-{digest}';base-uri 'none';form-action 'none'">
<title>Skill 变更报告</title><style>{CSS}{MEETING_CSS if preview else ''}</style><main>{preview}<header><h1>Skill 变更报告</h1><nav><input type="search" placeholder="搜索技能或版本" aria-label="搜索技能或版本"><select aria-label="筛选结果"><option value="">全部结果</option>{options}</select><button>重置</button></nav></header>
<p>{'<span>演示数据</span>' if demo else ''}<time>{time.strftime('%Y-%m-%d %H:%M')}</time><output>{len(rows)} 个技能</output></p>
<section><div class="row head">技能<span>处理结果</span><span>原因与记录</span>当前版本</div>{body}</section>
<div id="empty" hidden>{'没有匹配项，请重置筛选。' if rows else '尚未接管技能，请先扫描并预览。'}</div>
<footer>离线报告 · 宿主加载未验证</footer></main><script>{JS}</script></html>"""
    target=s.home/'reports'/('demo.html' if demo else time.strftime('%Y-%m-%d.html'))
    target=write_report(target,doc.encode())
    return dict(path=str(target),count=len(rows))
