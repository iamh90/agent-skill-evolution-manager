"""独立的版本化资料库。宿主负责验证用户身份，个人分区不接受来自模型的路径。"""
from contextlib import contextmanager
import json
import os
import sqlite3
from pathlib import Path
from .core import linked, pack, require, sha, trusted
from .evaluate import unique_fields, stable_preview
from .coordination import label

FORMAT = 1
LIMIT = 64 * 1024 * 1024


class Vault:
    """事务只更新变更项。预览在只读快照上暂存本次变更，读操作不创建目录。"""

    def __init__(self, home, user, project, *, community=False):
        self.home = trusted(home)
        require(self.home.parent != self.home and not (self.home/'state.sqlite3').exists(),
                '请使用独立的智能体资料目录，不能与原 Skill 资料库混用')
        require(not any(p.name.casefold() in ('skills','.system','plugins','plugin-cache')
                or (p/'SKILL.md').is_file() or (p/'state.sqlite3').is_file()
                for p in (self.home,*self.home.parents)), '智能体资料不能置于技能、插件或既有资料库内')
        self.subject = sha(['user', label(user)])
        self.owner = sha([self.subject, label(project)]) if not community else 'community'
        self.file = self.home/(self.owner+'.sqlite3')
        self.community = community

    def _path(self):
        require(trusted(self.home)==self.home,'资料目录被替换')
        for suffix in ('','-journal','-wal','-shm'):
            p=self.file.with_name(self.file.name+suffix)
            require(not linked(p) and (not p.exists() or (p.is_file() and p.stat().st_nlink==1)),
                    '资料文件或辅助文件包含链接或已被替换')
        return self.file

    @contextmanager
    def open(self, write=False, preview=False):
        file = self._path()
        old = file.exists() and file.stat().st_size>0
        if write and not file.parent.is_dir():
            file.parent.mkdir(parents=True, exist_ok=True)
            self._path()
        memory = not old and not write
        url = file.as_uri()+'?mode='
        db = sqlite3.connect(':memory:' if memory else url+('rwc' if write else 'ro'),
                             uri=True, isolation_level=None, timeout=5)
        try:
            db.execute('PRAGMA trusted_schema=off')
            db.execute('PRAGMA secure_delete=on')
            db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
            if not old:
                db.execute('CREATE TABLE IF NOT EXISTS records (kind TEXT, name TEXT, body TEXT NOT NULL, '
                           'PRIMARY KEY(kind,name)) WITHOUT ROWID')
                db.execute('INSERT OR IGNORE INTO records VALUES(?,?,?)',
                           ('meta','identity',pack([FORMAT,self.owner])))
            data = Records(db,overlay=preview)
            require(data.get('meta','identity') == [FORMAT,self.owner], '资料库版本、用户或项目不匹配')
            yield data
            if write:
                db.commit()
            else:
                db.rollback()
        finally:
            db.close()

    def change(self, action, payload, handler, apply, digest, *, publish=None):
        require(type(payload) is dict and len(pack(payload)) <= 262144, '提交的结构化参数过大或无效', 2)
        require(type(apply) is bool, '需要明确选择是否写入', 2)
        if apply:
            require(isinstance(digest,str) and len(digest)==64, '请先预览并核对摘要', 3)
            if not self.file.exists():
                # 首次创建前也核实摘要，错误参数不能留下空文件。
                with self.open(preview=True) as first:
                    result=handler(first)
                    require(digest==sha([self.owner,str(self.file),action,payload,0,stable_preview(result)]),
                            '首次写入前资料已变化，请重做预览',3)
        with self.open(write=apply, preview=not apply) as data:
            rev = data.get('meta','revision',0)
            result = handler(data)
            # 只把已经检验过的结果绑定到本次预览，不接受客户端提供的评测结论。
            seal = sha([self.owner,str(self.file),action,payload,rev,stable_preview(result)])
            if apply:
                require(digest == seal, '资料、参数或评测已改变，请重新预览', 3)
                if publish is not None:
                    publish(result)
                if data.changed:
                    rev=max(rev,data.get('meta','revision',0))
                    data.put('meta','revision',rev+1)
                    data.put('audit',str(rev+1).zfill(12),
                             dict(action=action,target=result.get('id',''),digest=seal))
            return dict(result,digest=seal,applied=apply)

    def snapshot(self):
        require(not self.community, '公共资料须由开发者独立管理')
        with self.open() as db:
            # 不复制收据、学习队列、执行权限或公共贡献。明确要求记住的待审意见独立封存。
            items = {kind:dict(db.rows(kind)) for kind in
                     ('target','version','rule','ban','audit','case','block','retired','draft')}
            for kind in ('norm_link','norm_event','norm_head','norm_impact','norm_seen','norm_undone',
                         'past_seen','blind_root','blind_grade','validity'):
                rows=dict(db.rows(kind))
                if rows:
                    items[kind]=rows
            referenced={rid for version in items['version'].values() for rid in version['refs']}
            traces={k:v for k,v in db.rows('study_trace') if k in referenced}
            if traces:
                items['study_trace']=traces
            # 新字段可选。迁移保留上限和最小汇总，不继承可供新版本采用的原机实测依据。
            limits={k:v for k,v in db.rows('meter') if k.startswith(('budget:','observed:','followup:'))}
            if limits:
                items['meter']=limits
            # assessment 排在高频追加的 audit 之前，减少合成大库的页面分裂空隙。
            reports=dict(db.rows('assessment'))
            if reports:
                items['assessment']=reports
            used=referenced
            for rid,r in items['rule'].items():
                if rid not in used and r.get('explicit') and not (r.get('bridge') or r.get('public')):
                    items['draft'][rid]=r
            items['rule']={rid:r for rid,r in items['rule'].items() if rid in used}
            for target in items['target'].values():
                target.update(mode='observe',share=False,enabled=False,tools=[],receive=False)
            payload = dict(format=FORMAT,owner=self.owner,revision=db.get('meta','revision',0),items=items)
            return dict(payload,epoch=sha(payload))

    def backup(self, path, apply=False, digest=''):
        path = trusted(path)
        require(self.file.is_file() and not path.exists() and path.parent.is_dir()
                and path.suffix.lower()=='.json' and not path.is_relative_to(self.home),
                '备份需要资料库之外、尚不存在的 JSON 文件')
        snap = self.snapshot()
        raw = pack(snap).encode()
        require(len(raw)<=LIMIT, '备份过大，请分项目导出')
        seal = sha([str(path),snap['epoch']])
        if apply:
            require(digest==seal, '请复核当前备份摘要', 3)
            with path.open('xb') as fp:
                fp.write(raw)
                fp.flush()
                os.fsync(fp.fileno())
            require(sha(path.read_bytes())==sha(raw),'备份写入校验未通过')
        return dict(epoch=snap['epoch'],digest=seal,applied=apply,bytes=len(raw))

    def restore(self, path, latest, apply=False, digest='', *, current=None):
        path = trusted(path)
        original=''
        if current is not None:
            require(current.owner==self.owner and current.file!=self.file and current.file.is_file(),
                    '原始资料库或身份不匹配')
            original=str(current.file)
            now=current.snapshot()['epoch']
            require(latest is None or latest==now,'当前资料库已经变化，拒绝旧摘要')
            latest=now
        require(path.is_file() and path.stat().st_size<=LIMIT and path.stat().st_nlink==1,
                '备份文件无效或体积过大')
        body = json.loads(path.read_bytes(),object_pairs_hook=unique_fields)
        require(type(body) is dict and body.pop('epoch',None)==latest and sha(body)==latest,
                '备份已过期或被修改，须使用独立保管的最新治理摘要')
        require(body['format']==FORMAT and body['owner']==self.owner and not self.community,
                '备份用户、项目或格式不符')
        data=body['items']
        required={'target','version','rule','ban','audit','case','block','retired','draft'}
        require(required<=set(data)<=required|{'study_trace','meter','assessment','norm_link','norm_event','norm_head','norm_impact','norm_seen',
                'norm_undone','past_seen','blind_root','blind_grade','validity'},'备份条目不完整')
        require(set(data.get('assessment',{}))<=set(data['version'])
                and all(k.startswith(('budget:','observed:','followup:')) for k in data.get('meter',{})),
                '对照记录或预算索引损坏')
        def import_rows(db):
            require(not db.get('meta','revision') and not list(db.rows('target')), '仅可恢复到空分区')
            for key,version in data['version'].items():
                require(key==sha(version) and version['id'] in data['target'],'历史版本损坏')
            for key,t in data['target'].items():
                require(t['head'] in data['version'] and data['version'][t['head']]['id']==key,
                        '目标和历史版本不一致')
                t.update(enabled=False,mode='observe',share=False,tools=[],receive=False)
            for key,r in data['rule'].items():
                # 只恢复已审核版本中使用过的经验。原始来源和设备授权需重新绑定。
                r['portable']=True
            for key,check in data.get('validity',{}).items():
                check['state']='待复核'
            for rid,r in data['rule'].items():
                if any(item.get('preference') for item in r.get('proof',{}).values()):
                    from .preferences import index
                    index(db,r['origin'],rid)
            for kind,rows in data.items():
                for name,value in rows.items():
                    db.put(kind,name,value)
            db.put('meta','imported',latest)
            db.put('meta','revision',body['revision'])
            return dict(count=len(data['target']),epoch=latest,status='observe')
        return self.change('restore',dict(path=str(path),latest=latest,current=original),import_rows,apply,digest)


class Records:
    def __init__(self,db,overlay=False):
        self.db=db
        self.changed=False
        self.pending={} if overlay else None

    def get(self,kind,name,default=None):
        if self.pending is not None and (kind,name) in self.pending:
            value=self.pending[kind,name]
            return default if value is None else json.loads(value)
        row=self.db.execute('SELECT body FROM records WHERE kind=? AND name=?',(kind,name)).fetchone()
        return json.loads(row[0]) if row else default

    def need(self,kind,name):
        item=self.get(kind,name)
        require(item is not None,'找不到对应的记录，请核对用户、项目和编号',2)
        return item

    def rows(self,kind):
        # 按相同顺序合并只读库和预览中的变动，不复制无关记录。
        extra={k:v for (group,k),v in (self.pending or {}).items() if group==kind}
        import heapq
        base=self.db.execute('SELECT name,body FROM records WHERE kind=? ORDER BY name',(kind,))
        rows=((k,raw) for k,raw in base if k not in extra)
        delta=sorted((k,raw) for k,raw in extra.items() if raw is not None)
        for name,raw in heapq.merge(rows,delta):
            yield name,json.loads(raw)

    def put(self,kind,name,obj):
        if self.pending is not None:
            self.pending[kind,name]=pack(obj)
            return
        q=self.db.execute('INSERT INTO records VALUES(?,?,?) ON CONFLICT(kind,name) '
                          'DO UPDATE SET body=excluded.body WHERE records.body<>excluded.body',
                          (kind,name,pack(obj)))
        self.changed |= bool(q.rowcount)

    def drop(self,kind,name):
        if self.pending is not None:
            self.pending[kind,name]=None
            return
        self.changed |= bool(self.db.execute('DELETE FROM records WHERE kind=? AND name=?',
                                             (kind,name)).rowcount)
