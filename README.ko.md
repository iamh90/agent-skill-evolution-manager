<h1 align="center">Skill 자가 개선 관리자</h1>

<p align="center">Windows에서 Skill을 업데이트할 때 개인 설정을 유지하고, 충돌이 발생한 Skill만 이전 버전으로 되돌릴 수 있습니다.</p>

<p align="center"><a href="https://github.com/iamh90/skill-evolution-manager/blob/main/README.md">简体中文</a> · <a href="https://github.com/iamh90/skill-evolution-manager/blob/main/README.en.md">English</a> · <b>한국어</b></p>

<p align="center"><a href="https://github.com/iamh90/skill-evolution-manager/releases/tag/v0.2.0">v0.2.0 다운로드</a></p>

## 오프라인으로 업데이트 체험하기

프로그램 폴더에서 PowerShell 7을 열고 아래 명령을 실행하세요. Python 3.12와 Git이 필요합니다. 별도로 설치할 Python 패키지는 없습니다.

~~~powershell
pwsh -NoProfile -File .\skillevo.ps1 demo --offline --home "$PWD\demo-output"
~~~

실행 결과는 중국어로 표시됩니다. 다음 문구를 확인하세요.

> 报价向下取整被拦截，韩语翻译独立更新成功

두 번의 업데이트에서 개인 견적 규칙을 유지합니다. 세 번째 업데이트를 적용하면 같은 견적이 11,000에서 10,900으로 바뀝니다. 회귀 테스트가 이 변경을 차단해도 한국어 번역 Skill은 정상적으로 업데이트됩니다. 이어서 견적 Skill을 이전 버전으로 복원합니다. 복원 전후의 해시값을 비교하고 **demo-output** 폴더의 HTML 보고서에서 충돌 내역을 확인하세요.

실행 스크립트는 `SKILLEVO_PYTHON` 에 지정된 경로, Codex에 포함된 Python, 시스템 Python 순서로 확인합니다. 스크립트 실행이 제한된 환경에서는 `python -B -X utf8 run.py --help` 로 명령을 확인할 수 있습니다. 압축을 푼 폴더에서 바로 실행할 수 있습니다. PowerShell 5.1에서는 로컬 스크립트 실행 권한이 필요합니다.

## 내 Skill 관리하기

1. 관리할 Skill과 같은 드라이브에 별도의 데이터 폴더를 마련하세요. Skill 검색 경로는 피하세요. `scan` 으로 확인한 후 `adopt` 로 미리 보세요. 원본 커밋을 확인해야 업데이트를 허용할 수 있습니다.
2. 학습 권한과 업데이트 권한을 Skill별로 설정하세요. 같은 작업을 반복해서 수정해도 한 번으로 계산합니다. 일반 제안의 기본 기준은 서로 다른 작업 3개입니다. 같은 분야에서 공유하려면 관련 Skill이 2개 이상이고 서로 다른 작업이 5개 이상이어야 합니다. 명시적으로 기억해 달라고 요청해도 검토와 테스트는 필요합니다.
3. 승인 전에 `sync` , `diff` , `test` 결과와 현재 해시값을 확인하세요. 복구할 때는 `history` 와 `rollback` 을 사용하세요. 데이터는 별도로 백업하고 복원할 때 철회한 규칙이 다시 적용되지 않는지 확인하세요.

데모는 가상 데이터를 사용합니다. 대화를 수집하거나 Codex 후크와 예약 작업을 등록하지 않으며 모델도 호출하지 않습니다. 개인 데이터베이스와 보고서, 백업 파일은 Git에 올리지 마세요. 프로그램과 상세 문서는 중국어로 제공됩니다.

[사용 방법](README.md) · [데이터와 복구](docs/plan.md) · [테스트](docs/验收.md) · [변경 기록](docs/CHANGELOG.md)
