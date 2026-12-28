"""先在内存中校验备份、资料库身份与失效记录，成功后才创建新的资料库。"""
import zipfile
from .release import *

STATE='state.sqlite3'
LIMIT=1024**3
DB_LIMIT=256*1024**2
MAX_ENTRIES=100000

def require_drained(s):
    from .host import queue_status
    state=queue_status(s)
    require(not (state['queued_signals'] or state['invalid_packets']),
            '有待处理的反馈或异常队列项，请先核对 queue，再用 queue --apply 单独处理',3)

def epoch(s,sandbox=None):
    require(s.version==2,'请先在原库完成迁移')
    if sandbox is None:
        sandbox=(s.home/'sandbox').exists()
    roots=[list(r) for r in s.sql('select i,id from releases where parent is null order by i')]
    # Initial release IDs survive moves, reinstallations and ordinary rollbacks.
    require(roots,'空库没有可验证的来源')
    evidence=[[list(row) for row in s.sql('select * from '+table+' order by rowid')]
              for table in ('suppressed','insights','rules','origins')]
    controls=[list(row) for row in s.sql("""select id,data from jobs where id like 'hold:%' or id like 'retired:%'
                                          or id like 'detach:%' or id like 'rebuild:%' or id like 'group:%' or id like 'thresholds:%'
                                          or id like 'profile:%' or id like 'link:%' or id like 'withdraw:%'
                                          or id like 'method:%' or id like 'retired-method:%' or id like 'fence:%' order by id""")]
    cases=[list(row) for row in s.sql('select * from cases order by id')]
    if controls or cases:
        evidence.extend((controls,cases))
    signals=[sha(list(r)) for r in s.sql("""select id,i,task,kind,text from events
                                          where kind in ('correction','failure','success','recovered','disputed') order by id""")]
    if signals:
        evidence.append(['feedback',sha(signals)])
    moves=[list(r) for r in s.sql("select i,action,detail from audit where action in ('project_moved','source_moved') order by rowid")]
    if moves:
        evidence.append(moves)
    return sha(['v2',sandbox,roots,evidence])

VIEWS=('rules/records.json','cases/records.json')

def readable_views(s):
    """Derived copies are only for reading. SQLite remains the sole recovery source."""
    rules=[]
    for row in s.sql("select * from rules where state in ('selected','proposed') order by id"):
        rule=json.loads(row['data'])
        targets=[i for i in rule['targets'] if not xp.suppressed_text(s,i,rule['text'])]
        if not targets:
            continue
        rules.append(dict(id=row['id'],state=row['state'],revision=rule['revision'],scope=rule['scope'],
                          text=rule['text'],targets=targets,paused=[i for i in targets if xp.on_hold(s,i,row['id'])],
                          evidence=rule['evidence']))
    cases=[dict(instance=r['i'],id=r['id'],case=json.loads(r['data']),retired=bool(r['retired'])) for r in
           s.sql("""select c.*,j.id retired from cases c left join jobs j on j.id='retired:'||c.id order by c.id""")]
    def encode(data):
        result=(json.dumps(data,ensure_ascii=False,indent=2,sort_keys=True)+'\n').encode()
        require(len(result)<=DB_LIMIT,'可读清单超出单包限制')
        return result
    return dict(zip(VIEWS,map(encode,(rules,cases))))

def references(s):
    from .learning import groups
    groups(s)
    for (key,) in s.sql("select id from jobs where id like 'thresholds:%'"):
        i=key.partition(':')[2]
        instance(s,i)
        thresholds(s,i)
    needed=set()
    def include(manifest):
        require(isinstance(manifest,dict) and len(manifest)<=2000,'文件清单异常')
        for name,(digest,mode) in manifest.items():
            check_path(name.removesuffix('/'))
            require(re.fullmatch('[a-f0-9]{64}',digest) and type(mode) is int and 0<=mode<=0o777,
                    '快照编号或文件属性无效')
            needed.add(digest)
    ids={}
    for row in s.sql('select id,i,parent,data from releases order by rowid'):
        if row['parent']:
            require(ids.get(row['parent'])==row['i'],'发布历史已断开')
        ids[row['id']]=row['i']
        item=json.loads(row['data'])
        for part in 'BLD':
            include(item[part])
    for row in s.sql('select id,active from instances'):
        require(ids.get(row['active'])==row['id'],'现行版本与实例不匹配')
    for row in s.sql('select data,seal from proposals'):
        item=json.loads(row['data'])
        require(sha(item)==row['seal'],'候选记录已变化')
        for part in 'BLD':
            include(item['new'][part])
    for row in s.sql("select detail from audit where action='drift'"):
        if row[0].startswith('{'):
            include(json.loads(row[0]))
    return needed

def check_forget(s,needed):
    keys={r[0].split('@')[0] for r in s.sql("select key from suppressed where reason='遗忘'")}
    if not keys:
        return
    def check(value):
        if isinstance(value,dict):
            for v in value.values():
                check(v)
        elif isinstance(value,list):
            for v in value:
                check(v)
        elif isinstance(value,str):
            require(not xp.fingerprints(value).intersection(keys),'历史记录仍关联遗忘内容，暂停导出并核对范围',3)
    for table,col in [('rules','data'),('events','text'),('insights','data'),('releases','data'),
                      ('proposals','data'),('jobs','data'),('cases','data'),('runs','data')]:
        for row in s.sql('select '+col+' from '+table):
            check(json.loads(row[0]))
    for row in s.sql("select detail from audit where action in ('rejected','revoked','selected','pause','resume','case_retire','case_restore')"):
        check(json.loads(row[0]))
    for digest in needed:
        obj=s.home/'objects'/digest
        require(not linked(obj) and obj.is_file() and obj.stat().st_nlink==1,'历史文件缺失或不是原件')
        check(obj.read_bytes().decode('utf-8-sig',errors='ignore').splitlines())

def read_archive(z):
    entries=z.infolist()
    names={x.filename for x in entries}
    require(len(entries)==len(names)<=MAX_ENTRIES and {STATE,'manifest.json'}<=names,'备份不完整或存在重复项目')
    require(sum(x.file_size for x in entries)<=LIMIT and z.getinfo(STATE).file_size<=DB_LIMIT
            and z.getinfo('manifest.json').file_size<=32*1024**2,'导入包过大')
    hashes=json.loads(z.read('manifest.json'))
    require(type(hashes) is dict and set(hashes)==names-{'manifest.json'},'备份清单不完整')
    require(not names.intersection(VIEWS) or set(VIEWS)<=names,'缺少规则或用例清单')
    for name,digest in hashes.items():
        require(isinstance(digest,str) and re.fullmatch('[a-f0-9]{64}',digest) and
                (name in (STATE,'sandbox',*VIEWS) or name=='objects/'+digest),'备份路径或摘要无效')
        require(z.getinfo(name).file_size<=(DB_LIMIT if name in (STATE,*VIEWS) else 8388608),'备份对象超限')
        require(sha(z.read(name))==digest,'导入校验失败')
    return hashes

def export(s,path):
    require_drained(s)
    dest=trusted(path)
    require(not dest.exists() and dest.parent.is_dir(),'请选择现有目录内未使用的文件名')
    require(not any(Path(r[0]) in dest.parents for r in s.sql('select path from instances')),'不能向受管目录写入导出包')
    require(s.home/'objects' not in dest.parents,'不能向快照目录写入导出包')
    require(not any((s.home/'journal').glob('*.json')),'请先恢复发布事务')
    require((s.home/STATE).stat().st_size<=DB_LIMIT,'库超过单包上限，停止导出')
    trusted(s.home/'objects')
    with contextlib.closing(Store.memory(s.home,source=s)) as snapshot:
        version=epoch(snapshot)
        needed=references(snapshot)
        check_forget(snapshot,needed)
        views=readable_views(snapshot)
        require(len(needed)+3+len(views)<=MAX_ENTRIES and hasattr(snapshot.db,'serialize'),'备份规模或 SQLite 版本不受支持')
        raw=snapshot.db.serialize()
    require(len(raw)<=DB_LIMIT,'数据库快照超限')
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        stage=Path(tmp)/'pending.zip'
        hashes={}
        with zipfile.ZipFile(stage,'x',compression=zipfile.ZIP_DEFLATED) as z:
            def add(name,data):
                hashes[name]=sha(data)
                z.writestr(name,data)
            add(STATE,raw)
            if (s.home/'sandbox').exists():
                add('sandbox',b'')
            for key,value in views.items():
                add(key,value)
            size=len(raw)+sum(map(len,views.values()))
            for digest in sorted(needed):
                f=s.home/'objects'/digest
                require(f.is_file() and not linked(f) and f.stat().st_nlink==1 and f.stat().st_size<=8388608,
                        '历史文件缺失、链接异常或过大，无法完整导出')
                data=f.read_bytes()
                size+=len(data)
                require(size<=LIMIT and sha(data)==digest,'快照损坏或超过导出上限')
                add('objects/'+digest,data)
            z.writestr('manifest.json',pack(hashes))
        with zipfile.ZipFile(stage) as z:
            require(hashes==read_archive(z),'导出回读不一致')
        require_drained(s)
        require(epoch(s)==version and not any((s.home/'journal').glob('*.json')),'导出期间状态改变，请重试')
        if os.name=='nt':
            stage.rename(dest)
        else:
            os.link(stage,dest)
    return dict(files=len(hashes),digest=sha(hashes),epoch=version)

def outside_managed(db,home):
    require(not any(home.is_relative_to(Path(row[0])) for row in db.sql('select path from instances')),
            '恢复库不能放在受管目录内')

def verify_authority(authority,home):
    require_drained(authority)
    require(not home.is_relative_to(authority.home),'恢复库不能嵌套在当前资料库内')
    require(not any((authority.home/'journal').glob('*.json')),'请先恢复发布事务')
    outside_managed(authority,home)
    return epoch(authority)

def restore(home,path,apply=False,digest='',current=None,latest=''):
    home=trusted(home)
    require(not home.exists(),'只允许恢复到新数据目录')
    if current:
        with contextlib.closing(Store(current,True)) as authority:
            latest=verify_authority(authority,home)
    try:
        with zipfile.ZipFile(trusted(path)) as z:
            hashes=read_archive(z)
            seal=sha(hashes)
            if apply:
                require(latest,'请提供当前权威库或独立保管的最新治理摘要',3)
                require(seal==digest,'须确认备份清单摘要',3)
            with contextlib.closing(Store.memory(home,raw=z.read(STATE))) as db:
                require(not db.sql("select 1 from sqlite_schema where type in ('trigger','view') or upper(sql) like 'CREATE VIRTUAL%'").fetchone(),'备份结构异常')
                require(db.sql('pragma integrity_check').fetchone()[0]=='ok' and not db.sql('pragma foreign_key_check').fetchone(),'数据库校验失败')
                if latest:
                    require(epoch(db,'sandbox' in hashes)==latest,'资料库身份、隔离范围或最新治理记录不一致，拒绝导入',3)
                outside_managed(db,home)
                if VIEWS[0] in hashes:
                    require(all(sha(data)==hashes[key] for key,data in readable_views(db).items()),
                            '可读清单与数据库不一致')
                needed=references(db)
                require(all('objects/'+d in hashes for d in needed),'发布或候选所需对象缺失')
            if apply:
                home.parent.mkdir(parents=True,exist_ok=True)
                with tempfile.TemporaryDirectory(dir=home.parent) as tmp:
                    root=Path(tmp)/'restoring'
                    for name in hashes:
                        if name in VIEWS:
                            continue
                        if not name.startswith('objects/') or name[8:] in needed:
                            data=z.read(name)
                            require(sha(data)==hashes[name],'备份在恢复时发生变化')
                            atomic(root/name,data)
                    (root/'restored').touch()
                    with contextlib.closing(Store(root)) as db,db.db:
                        for row in db.sql('select data from releases'):
                            item=json.loads(row[0])
                            for part in 'BLD':
                                load(db,item[part])
                        db.sql("delete from jobs where id like 'bound:%' or id like 'hook:%'")
                        db.sql("update proposals set state='stale' where state!='active'")
                        from . import coordination as co
                        for (i,) in list(db.sql('select id from instances')):
                            pref=co.job(db,'profile:'+i)
                            if pref or db.sql("select 1 from events where i=? and json_extract(text,'$.attribution.bucket') is not null",i).fetchone():
                                co.pause_source(db,i)
                            if pref:
                                co.put(db,'profile:'+i,dict(pref,share=False))
                        db.sql("delete from jobs where id like 'dirty:%'")
                        db.sql("update instances set learn='off',updating='off'")
                    with contextlib.ExitStack() as closing:
                        if current:
                            authority=closing.enter_context(contextlib.closing(Store(current,True)))
                            authority.sql('begin')
                            require(verify_authority(authority,home)==latest,'恢复期间治理记录已改变，拒绝启用',3)
                        require(trusted(home)==home and not home.exists(),'恢复目标已被占用')
                        root.rename(home)
            return dict(files=len(hashes),digest=seal,mode='只读恢复，待核对目录',sandbox='sandbox' in hashes)
    except (sqlite3.Error,KeyError,ValueError,TypeError,zipfile.BadZipFile,RuntimeError):
        raise Block('备份格式或内容无效，未启用')
