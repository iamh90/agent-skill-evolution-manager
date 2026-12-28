"""兼容性实测。真实 Codex 可执行文件 + 本地固定响应，仅采集合成标记是否出现。"""
import http.server
import json
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path
from probe_codex import environment,server as app_server

A='SESAS_BODY_A_234861'
B='SESAS_BODY_B_450998'
V2='SESAS_BODY_A_659417'

class Fixture(http.server.BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass
    def do_POST(self):
        size=int(self.headers.get('Content-Length',0))
        if self.path!='/v1/responses' or not 0<size<=2097152 or self.headers.get('Authorization'):
            self.send_error(400)
            return
        data=json.loads(self.rfile.read(size))
        text=json.dumps(data.get('input',[]))
        self.server.requests.append(tuple(k for k in (A,B,V2) if k in text))
        if hasattr(self.server,'arrived'):
            self.server.arrived.set()
            self.server.release.wait(20)
            return
        if self.server.fail:
            self.send_error(503,'simulated failure')
            return
        self.send_response(200)
        self.send_header('Content-Type','text/event-stream')
        self.send_header('Connection','close')
        self.end_headers()
        def emit(event,**values):
            data=json.dumps(dict(type=event,**values))
            self.wfile.write(f'event: {event}\ndata: {data}\n\n'.encode())
        item=dict(type='message',id='msg_fixture',role='assistant',status='completed',
                  content=[dict(type='output_text',text='fixture-ok',annotations=[])])
        emit('response.created',response=dict(id='resp_fixture',output=[],status='in_progress'))
        emit('response.output_item.done',item=item,output_index=0)
        emit('response.completed',response=dict(id='resp_fixture',output=[item],status='completed',
             usage=dict(input_tokens=0,output_tokens=0,total_tokens=0)))

def run(root):
    exe=shutil.which('codex')
    if not exe:
        raise RuntimeError('本机无 Codex CLI')
    env=environment(root)
    work=root/'work'
    home=root/'codex'
    work.mkdir()
    home.mkdir()
    subprocess.run(['git','init','--template=','-q','.'],cwd=work,env=env,timeout=10,check=True)
    def make(name,token,desc):
        file=home/'skills'/name/'SKILL.md'
        file.parent.mkdir(parents=True,exist_ok=True)
        file.write_text(f'---\nname: {name}\ndescription: {desc}\n---\n{token}\n',encoding='utf-8')
        return file
    first=make('sesas-demo-a',A,'Map synthetic northbound fares.')
    make('sesas-demo-b',B,'Translate synthetic plants.')
    version=subprocess.check_output([exe,'--version'],cwd=work,env=env,timeout=10,stderr=subprocess.DEVNULL)
    print(version.decode().strip(),'离线测试，空白用户目录。本机固定响应，不评估推理质量。')
    with http.server.HTTPServer(('127.0.0.1',0),Fixture) as server:
        port=server.server_port
        config=f"""model_provider = "offline-fixture"
model = "offline-fixture-1"
cli_auth_credentials_store = "file"
[model_providers.offline-fixture]
name = "Offline fixture"
base_url = "http://127.0.0.1:{port}/v1"
wire_api = "responses"
request_max_retries = 0
stream_max_retries = 0
stream_idle_timeout_ms = 5000
[analytics]
enabled = false
[feedback]
enabled = false
"""
        (home/'config.toml').write_text(config,encoding='utf-8')
        thread=threading.Thread(target=server.serve_forever,args=(0.1,),daemon=True)
        thread.start()
        def check(label,prompt,expected,fail=False):
            server.requests=[]
            server.fail=fail
            cp=subprocess.run([exe,'exec','--ephemeral','--no-read-memories','--no-subagents','--strict-config',
                               '--sandbox','read-only','--web-search','disabled','--json',prompt],
                              stdin=subprocess.DEVNULL,capture_output=True,cwd=work,env=env,timeout=25,
                              creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            if not server.requests:
                print('CLI 未到达本机模拟接口，退出码',cp.returncode,
                      cp.stderr.decode(errors='replace')[-650:].replace(str(root),'<tmp>'))
                raise RuntimeError('未验证')
            rows=[json.loads(line) for line in cp.stdout.splitlines() if line.strip()]
            complete=any(row.get('type')=='turn.completed' for row in rows)
            print(label,'加载标记',server.requests,'退出',cp.returncode,'轮次完成',complete)
            assert all(got==expected for got in server.requests),label
            assert (cp.returncode!=0)==fail and complete!=fail,label
            if not fail:
                assert b'fixture-ok' in cp.stdout
        try:
            check('单项显式','$sesas-demo-a please respond.',(A,))
            check('两项显式','$sesas-demo-a $sesas-demo-b please respond.',(A,B))
            check('隐式意图','Map synthetic northbound fares.',())
            check('未命中','Return the single digit zero.',())
            check('仅读取说明的文字请求','Read SKILL.md for sesas-demo-a.',())
            check('模拟接口故障','$sesas-demo-b test failure.',(B,),True)
            old=first.read_bytes()
            first.write_bytes(old.replace(A.encode(),V2.encode()))
            check('新进程重载','$sesas-demo-a reload.',(V2,))
            first.write_bytes(old)
            check('回退后重载','$sesas-demo-a restored.',(A,))
            # Use the installed app-server's typed skill input. This is not a UI observation.
            def check_app(label,prompt,chosen,expected,fail=False):
                server.requests=[]
                server.fail=fail
                with app_server(exe,work,env) as rpc:
                    skills=rpc('skills/list',dict(cwds=[str(work)],forceReload=True),5)['data'][0]['skills']
                    paths={}
                    for name in ('sesas-demo-a','sesas-demo-b'):
                        rows=[item for item in skills if item['name']==name]
                        assert len(rows)==1 and rows[0]['enabled'],(name,len(rows))
                        assert Path(rows[0]['path']).resolve()==home/'skills'/name/'SKILL.md'
                        paths[name]=rows[0]['path']
                    session=rpc('thread/start',dict(ephemeral=True,cwd=str(work),sandbox='read-only',
                                                   approvalPolicy='never',modelProvider='offline-fixture'),6)['thread']
                    assert session['ephemeral']
                    data=[dict(type='text',text=prompt)]
                    for name in chosen:
                        data.append(dict(type='skill',name=name,path=paths[name]))
                    started=rpc('turn/start',dict(threadId=session['id'],input=data),7)['turn']
                    done=rpc.completed.get(timeout=20)
                    assert done['id']==started['id']
                    assert done['status']==('failed' if fail else 'completed'),(label,done['status'])
                    assert server.requests and all(got==expected for got in server.requests),(label,server.requests)
                    print('本机应用接口',label,'加载标记',server.requests,'轮次',done['status'])
            check_app('单项显式','$sesas-demo-a please respond.',('sesas-demo-a',),(A,))
            check_app('两项显式','$sesas-demo-a $sesas-demo-b please respond.',('sesas-demo-a','sesas-demo-b'),(A,B))
            check_app('隐式意图','Map synthetic northbound fares.',(),())
            check_app('未命中','Return the single digit zero.',(),())
            check_app('仅读取说明的文字请求','Read SKILL.md for sesas-demo-a.',(),())
            check_app('模拟接口故障','$sesas-demo-b test failure.',('sesas-demo-b',),(B,),True)
            try:
                first.write_bytes(old.replace(A.encode(),V2.encode()))
                check_app('新进程重载','$sesas-demo-a reload.',('sesas-demo-a',),(V2,))
            finally:
                first.write_bytes(old)
            check_app('回退后重载','$sesas-demo-a restored.',('sesas-demo-a',),(A,))
            # A blocked loopback response guarantees cancellation while a turn is in progress.
            server.requests=[]
            server.fail=False
            server.arrived=threading.Event()
            server.release=threading.Event()
            try:
                with app_server(exe,work,env) as rpc:
                    session=rpc('thread/start',dict(ephemeral=True,cwd=str(work),sandbox='read-only',
                                                    approvalPolicy='never',modelProvider='offline-fixture'),10)
                    session_id=session['thread']['id']
                    assert session['thread']['ephemeral']
                    turn=rpc('turn/start',dict(threadId=session_id,input=[dict(type='text',text='$sesas-demo-a test interruption')]),11)
                    assert server.arrived.wait(12),'本地固定响应服务没有收到请求'
                    current=turn['turn']['id']
                    rpc('turn/interrupt',dict(threadId=session_id,turnId=current),12)
                    done=rpc.completed.get(timeout=12)
                    assert done['id']==current and done['status']=='interrupted'
                    assert server.requests==[(A,)]
                    print('本机应用接口取消临时轮次',done['status'],'已识别 A，未完成')
            finally:
                server.release.set()
        finally:
            server.shutdown()
            thread.join(3)
    assert not (home/'auth.json').exists() and not list(home.rglob('rollout*.jsonl'))
    assert (home/'config.toml').read_text(encoding='utf8')==config
    print('未使用登录凭据，未设置项目或钩子信任，未保存会话文件。未执行工具，隐式仅核对首包。')

if __name__=='__main__':
    with tempfile.TemporaryDirectory(prefix='sesas-exec-') as tmp:
        run(Path(tmp).resolve())
