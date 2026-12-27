"""恢复到新位置时要求逐实例核对，恢复后不自动沿用旧权限。"""
from .release import *

def bind_source(s,i,source,ref,sub='',network=False,apply=False,seal='',*,relocate=False):
    """首次补录安装来源，保持本地内容及实例历史不变。"""
    row=instance(s,i)
    old=current(s,row)
    if relocate:
        require(old['commit'] and old['commit']==ref,'变更来源须提供现用作者基准的完整提交')
    else:
        require(not old['commit'] and ref,'只能给未知基准补录原始提交')
    check_live(s,row)
    if not source.startswith('https://'):
        source=str(trusted(source))
    info=dict(row['info'],source=source,sub=sub,network=network)
    info['source_id']=sha([source,sub])
    if relocate:
        require(info['source_id']!=row['info']['source_id'],'来源未变化')
    else:
        info['skill_id']=uuid.uuid5(uuid.NAMESPACE_URL,info['source_id']).hex
    commit,base=upstream(info,ref)
    require(metadata(base['SKILL.md'][0])['name']==info['name'],'原始名称不匹配，请重新核对来源')
    baseline=index(base)
    if relocate:
        require(baseline==old['B'],'新来源无法还原同一份作者基准')
    changed=[k for k in sorted(baseline.keys()|old['L'].keys()) if baseline.get(k)!=old['L'].get(k)]
    digest=sha([row,info,commit,baseline,old])
    result=dict(id=i,source=source,commit=commit,changes=changed,digest=digest,relocate=relocate)
    if apply:
        require(seal==digest,'需要本次来源预览的完整摘要',3)
        require(not any(SECRET.search(x.decode(errors='ignore')) for x,_ in base.values()),'来源包含敏感字段')
        with lock(s,i),s.db:
            s.sql('begin immediate')
            require(instance(s,i)==row,'接管状态已变化')
            check_live(s,row)
            rid=uid()
            s.sql('insert into releases values(?,?,?,?)',rid,i,row['active'],pack(dict(old,B=save(s,base),commit=commit)))
            s.sql("update instances set active=?,info=?,updating='off' where id=?",rid,pack(info),i)
            s.sql("update proposals set state='stale' where i=? and state!='active'",i)
            if relocate:
                s.log(i,'source_moved',sha([row['info']['source_id'],info['source_id']]))
            s.log(i,'bind_source',rid)
            result['release']=rid
    return result

def recoverable(s,i,rid,filtered):
    old=release(s,i,rid)
    data=safe_release(s,i,rid)
    removed=[r['id'] for r in old['R'] if r not in data['R']]
    require(not removed or filtered,'旧快照包含失效规则，禁止直接提取。可显式预览 --filtered')
    if removed:
        files,_=render(load(s,data['L']),data['R'])
    else:
        files=load(s,data['D'])
    require(index(files)==data['D'],'恢复内容与清单不一致')
    return data,removed,files

def extract(s,i,rid,destination,apply=False,seal='',*,filtered=False):
    dest=trusted(destination)
    require(not dest.exists() and not protected(dest) and s.home not in dest.parents,'请选择不存在的独立目标目录')
    require(not (s.home/'sandbox').exists() or dest.is_relative_to(s.home.parent/'skills'),'模拟库只允许在隔离技能目录恢复')
    for row in s.sql('select path from instances'):
        live=Path(row[0])
        require(live not in dest.parents and dest not in live.parents,'恢复副本不能嵌入受管目录或包含受管目录')
    data,removed,files=recoverable(s,i,rid,filtered)
    digest=sha([i,rid,str(dest),data,filtered,removed])
    if apply:
        require(digest==seal,'先确认恢复内容及目标',3)
        dest.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
            candidate=Path(tmp)/'new'
            materialize(files,candidate)
            require(index(read_tree(candidate))==data['D'],'恢复文件发生变化')
            with s.db:
                s.sql('begin immediate')
                require(extract(s,i,rid,dest,filtered=filtered)['digest']==seal,'恢复目标或失效记录已变动')
                candidate.rename(dest)
    return dict(target=str(dest),digest=digest,files=len(files),release=rid,excluded=removed)

def relocation(s,row,dest,project):
    old=row['info']['project']
    updated=[]
    if not project:
        if old and Path(old).is_absolute():
            require(dest.is_relative_to(trusted(old)),'项目目录发生变化，请重新确认项目身份')
        return old,updated
    require(old and Path(old).is_absolute() and Path(project).is_absolute(),'需要原有项目绑定和新项目完整目录')
    new=trusted(project)
    origin=Path(old)
    require(new.is_dir() and not origin.exists() and not linked(origin) and new!=origin,
            '原项目仍存在或新项目不可用，不能把另一份安装当成迁移')
    require(Path(row['path']).is_relative_to(origin) and dest==new/Path(row['path']).relative_to(origin),
            '项目内的原相对路径必须一致')
    for ref,d in xp.refs(s,row['id']):
        require(d.get('project')==old,'历史经验的项目归属不同')
        record=dict(d,project=str(new))
        if 'path' in d and Path(d['path']).is_relative_to(origin):
            record['path']=str(new/Path(d['path']).relative_to(origin))
        updated.append([ref['id'],record])
    return str(new),updated

def rebind(s,i,path,apply=False,seal='',*,project='',filtered=False):
    row=instance(s,i)
    dest=trusted(path)
    require(not protected(dest) and dest!=s.home and s.home not in dest.parents and dest not in s.home.parents,'受保护的目标')
    require(dest.stat().st_dev==s.home.stat().st_dev,'目标须与资料库同卷')
    scope,updated=relocation(s,row,dest,project)
    require(not (s.home/'sandbox').exists(),'隔离库不能绑定真实目录')
    require(all(not (Path(r[0])==dest or Path(r[0]) in dest.parents or dest in Path(r[0]).parents)
                for r in s.sql('select path from instances where id!=?',i)),'目标已被其他实例占用')
    data,removed,files=recoverable(s,i,row['active'],filtered)
    require(index(read_tree(dest))==data['D'],'目录与原发布不匹配，请先恢复到空目录')
    detached=bool(s.sql('select 1 from jobs where id=?','detach:'+i).fetchone())
    digest=sha([row,str(dest),detached,scope,updated,filtered,removed,data,checked_access(dest)])
    result=dict(previous=row['path'],target=str(dest),project=scope,digest=digest,excluded=removed,
                references=[k for k,_ in updated],policy='已解除管理' if detached else '观察，升级关闭')
    if apply:
        require(digest==seal,'核对原目录、项目和新位置后再绑定',3)
        with lock(s,i),s.db:
            if removed:
                save(s,files)
            s.sql('begin immediate')
            require(rebind(s,i,dest,project=project,filtered=filtered)['digest']==digest,'现场或项目归属已变动')
            rid=row['active']
            if removed:
                rid=uid()
                s.sql('insert into releases values(?,?,?,?)',rid,i,row['active'],pack(data))
                s.log(i,'filtered_restore',rid)
            for ref_id,record in updated:
                s.sql("update insights set data=? where i=? and id=? and state='有效'",pack(record),i,ref_id)
            if project:
                s.log(i,'project_moved',sha([i,row['info']['project'],scope]))
            s.sql("update instances set active=?,path=?,info=?,learn=?,updating='off' where id=?",rid,str(dest),
                  pack(dict(row['info'],project=scope)),'off' if detached else 'observe',i)
            s.sql("update proposals set state='stale' where i=? and state!='active'",i)
            s.sql('delete from jobs where id=?','sync-result:'+i)
            s.log(i,'rebind',digest)
            s.sql('insert or replace into jobs values(?,?,?)','bound:'+i,time.time(),pack(str(dest)))
            result['release']=rid
        if (s.home/'restored').exists() and not s.sql("select 1 from instances where 'bound:'||id not in (select id from jobs)").fetchone():
            (s.home/'restored').unlink()
    return result

def reconcile(s,i,mode='inspect',apply=False,seal=''):
    """Record an externally changed tree without writing to the installation."""
    require(mode in ('inspect','import','rebuild','upstream'),'不支持的核对方式',2)
    row=instance(s,i)
    live=writable(s,row['path'])
    old=current(s,row)
    files=read_tree(live)
    before=load(s,old['D'])
    prior=index(files)
    changed=[k for k in sorted(files.keys()|before.keys()) if files.get(k)!=before.get(k)]
    require(changed,'没有外部变化',3)
    sensitive=confidential(files)
    result=dict(changed=changed if not sensitive else [],count=len(changed),mode=mode,redacted=sensitive)
    if not sensitive:
        result['changes'],result['files']=tree_diff(before,files)
    permissions=policy_key(s,row)
    def view(commit=old['commit']):
        return dict(result,digest=sha([permissions,prior,mode,commit]),commit=commit)
    if mode=='inspect':
        return view()
    require(not sensitive,'现场包含敏感内容，未写入资料库',5)
    require('SKILL.md' in files,'缺少入口，先恢复至新目录')
    require(metadata(files['SKILL.md'][0])['name']==row['info']['name'],'技能名称已变化，须核对项目与来源')
    require(not s.sql('select 1 from jobs where id=?','rebuild:'+i).fetchone(),
            '还有未完成的重建，请保留现场，先核实原版本')
    commit=old['commit']
    if mode=='import':
        local=files.copy()
        raw,attr=local['SKILL.md']
        body=load(s,old['L'])['SKILL.md'][0]
        suffix=before['SKILL.md'][0][len(body):]
        if suffix:
            require(raw.endswith(suffix),'受管块已修改，请保留修改副本，单独审阅后再恢复规则')
            local['SKILL.md']=(raw[:-len(suffix)],attr)
        xp.check_body(s,i,local)
        require(xp.valid(s,i,old['R'])==old['R'],'新增修改与撤回同时存在，须人工拆分')
        out,covered=render(local,old['R'])
        require(same_output(files,out),'无法无损区分个人块，需人工处理')
        new=dict(old,L=index(local),D=prior,covered=covered)
    else:
        base=load(s,old['B'])
        if mode=='upstream':
            require(commit and row['updating']!='off','无已核验基准或升级关闭',3)
            commit,author=upstream(row['info'],base=commit)
            require(prior==index(author),'当前文件与核实的作者版本不完全相符，保留现场')
        else:
            require(prior in (old['L'],old['B']),'只允许重建内容完全匹配的旧基准或本地正文')
            author=base
        merged,risks=combine(base,load(s,old['L']),author)
        xp.check_body(s,i,merged)
        rendered,_=render(merged,xp.valid(s,i,old['R']))
        result['recovery'],result['recovery_files']=tree_diff(files,rendered)
        result['risks']=risks
        result['restore_by_rollback']=row['active']
        new=dict(old,B=index(author),commit=commit,L=prior,D=prior,R=[],covered=[])
    result=view(commit)
    if not apply:
        return result
    require(seal==result['digest'],'须确认现场、来源和处理方式的预览摘要',3)
    rid=uid()
    with lock(s,i):
        save(s,files)
        if mode=='import':
            save(s,local)
        with s.db:
            s.sql('begin immediate')
            require(policy_key(s,instance(s,i))==permissions and index(read_tree(live))==prior,
                    '现场或权限再次变动，原件不变')
            s.sql('insert into releases values(?,?,?,?)',rid,i,row['active'],pack(new))
            s.sql('update instances set active=? where id=?',rid,i)
            s.sql("update proposals set state='stale' where i=? and state in ('awaiting_review','approved')",i)
            if mode!='import':
                s.sql('insert into jobs values(?,?,?)','rebuild:'+i,time.time(),
                      pack(dict(previous=row['active'],snapshot=rid,mode=mode)))
            s.log(i,'drift_import',rid)
    if mode=='import':
        return dict(result,release=rid)
    # Persist the link first. A crash here can resume via sync without losing personal files.
    return dict(result,snapshot=rid,candidate=stage(s,i,update=False))
