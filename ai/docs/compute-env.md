# 학습/평가 장비와 주의 사항

AI 파트가 쓰는 장비 네 대의 역할, 설정, 지켜야 할 규칙. 장비 상태가 바뀌면 이 문서를 먼저 고친다.

마지막 확인: 2026-10-28

## 장비와 역할

| 장비 | GPU | 접속 | 용도 |
| --- | --- | --- | --- |
| 개발 노트북 (WSL2 Ubuntu-22.04) | RTX 4070 Laptop 8GB + Intel Arc 내장 | PowerShell에서 `wsl -d Ubuntu-22.04` | 렌더링 없는 작업만: 데이터 확인, 노트북 실습, 짧은 테스트 학습 |
| GPU 서버 | H200 NVL 141GB, **우리 팀은 Device 2** | 브라우저 JupyterLab `http://<gpu-server>`, 팀 계정 | 시뮬레이터 평가, 시범/본 학습 |
| EC2 기본 (`example.com`) | 없음 | `ssh -i server-key.pem ubuntu@example.com` | 웹/API, CI/CD. ACT 작업에는 쓰지 않는다 |
| 로봇 RPi5 (호스트 `mm-01`) | 없음 | git bash에서 `ssh a201@192.168.0.10` (키 `~/.ssh/id_ed25519`) | 팔 서보/카메라 연결, robot client |

## 노트북 (WSL)

- **`MUJOCO_GL=egl` 로 시뮬레이터를 렌더링하지 않는다.**
  - 2026-10-22 공개 ACT 모델 평가 중 GPU 드라이버 호출에서 멈췄고(`D3D12: Removing Device`), 멈춘 상태에서 `wsl --terminate` 직후 블루스크린(0x3B)이 났다.
  - WSL의 EGL은 NVIDIA 드라이버를 직접 쓰지 않고 Mesa d3d12 → Windows D3D12를 거친다. 어느 GPU 드라이버에서 문제가 났는지는 확인하지 않았다 (덤프 `C:\Windows\Minidump\102226-20437-01.dmp`).
  - 시뮬레이터 평가는 GPU 서버에서 하기로 하고, 노트북 렌더링은 고치지 않기로 했다. 꼭 노트북에서 해야 하면 `MUJOCO_GL=osmesa` (CPU 렌더링, `libosmesa6` 필요)를 쓴다.
- 멈춘(D 상태) 프로세스가 있을 때 `wsl --terminate` 나 `wsl --shutdown` 으로 강제 종료하지 않는다.
- NVIDIA 드라이버 576.57 (2025-05). CUDA 12.9까지 지원한다.
- 설치 버전: LeRobot 0.6.2 (커밋 `3991580a`), torch 2.11.0+cu128, torchvision 0.26.0+cu128, torchcodec 0.11.1, mujoco 3.8.1, gym-aloha 0.1.5, ffmpeg 5.1.0 (conda-forge), evdev 2.0.0.

## GPU 서버

| 항목 | 값 |
| --- | --- |
| OS | Ubuntu 24.04.3 |
| 드라이버 | 570.211.01 (CUDA 12.8까지) |
| GPU | H200 NVL 8장. 다른 팀과 같은 물리 서버를 쓴다 |
| sudo | 없음. `apt install` 대신 conda(conda-forge)로 설치한다 |
| EGL | `libEGL_nvidia.so.0` 있음 |
| 홈 | `/home/user`, 팀원이 같은 계정을 같이 쓴다 |
| 접속 구조 | JupyterHub(TLJH). 브라우저로만 접속하고 SSH는 없다. 화면(브라우저/VS Code)과 커널(서버의 파이썬)은 따로다 |

제공 기간은 프로젝트 종료 시까지이고, 종료 후 7일 안에 삭제된다 (서버 안내). 남길 결과는 그 전에 레포나 Hugging Face Hub로 옮긴다.

### 사용 규칙

출처: (공지) GPU 서버 안내, (팀) 팀 약속, (AI) AI 파트 작업 방식.

**GPU**

- **GPU 2번만 쓴다 (공지).** 기본 상태는 `CUDA_VISIBLE_DEVICES` 가 비어 있어서 8장이 모두 보인다. 다른 번호를 쓰면 다른 팀 작업을 방해한다.
  - 터미널: 새 터미널마다 `export CUDA_VISIBLE_DEVICES=2`. 프로그램 안에서는 2번이 `cuda:0` 으로 보인다.
  - Jupyter 노트북: 커널을 등록할 때 환경 변수로 넣는다 (터미널의 `export` 는 커널에 적용되지 않는다).
  - 확인: `torch.cuda.device_count()` 가 1이어야 한다.
- 긴 학습을 돌리기 전에 팀에 알린다 (팀). GPU 2번을 팀 안에서 나눠 쓴다.
- 쓰지 않는 커널은 종료한다 (AI). 열어 둔 커널이 GPU 메모리를 계속 잡고 있을 수 있다. `nvidia-smi` 로 2번의 메모리 사용량을 확인한다.

**공용 계정**

- AI 작업은 `~/ai/` 아래에서만 하고, 팀원이 만든 파일과 환경은 건드리지 않는다 (팀).
  - conda 환경: `venv` (이승민, 10/22 생성), `lerobot` (AI, ACT용).
- `~/.bashrc` 처럼 같이 쓰는 파일은 고치기 전에 팀에 묻는다 (팀).
- 서버에 GitLab **쓰기** 권한 인증 정보(비밀번호, 쓰기 토큰, SSH 키)를 두지 않는다 (AI). 같은 계정을 쓰는 누구나 그 정보로 내 이름으로 push할 수 있다. 서버에서 레포를 받아야 하면 읽기 전용 토큰(`read_repository`)만 쓴다.
- 비밀번호는 최초 로그인 때 입력한 값으로 저장된다 (공지). 접속 주소가 `http` 라서 비밀번호가 암호화되지 않고 전송되므로, 다른 곳에서 쓰는 비밀번호를 쓰지 않는다. 비밀번호는 레포, 문서, 채팅에 적지 않는다.

**긴 작업**

- 몇 시간 걸리는 학습은 노트북 셀이 아니라 서버 터미널에서 `nohup` 으로 실행하고 로그를 파일로 남긴다 (AI). 브라우저나 VS Code 연결이 끊겨도 계속 돌게 하기 위해서다.
- 오래 쓰지 않은 세션/커널이 자동으로 종료되는지는 확인하지 않았다. 확인 전까지는 긴 작업을 노트북 커널에 맡기지 않는다.

**코드와 결과 관리**

- 커밋과 push는 노트북(로컬 레포)에서만 한다 (AI). 서버에는 ruff, gitleaks 같은 커밋 전 검사가 없다.
- 노트북(`.ipynb`)은 출력 셀을 지운 뒤 커밋한다 ([README](../README.md#노트북)). VS Code를 서버 커널에 연결해 쓰면 출력이 로컬 레포 파일에 바로 저장되니 특히 주의한다.
- 데이터셋, 체크포인트, 평가 영상은 서버 `~/ai/lerobot/outputs/` 에 두고 레포에 올리지 않는다. 숫자와 명령어만 `results/` 에 기록한다.

### 로컬과 연결하는 방법

| 방법 | 코드 위치 | 실행 위치 | 쓰는 경우 |
| --- | --- | --- | --- |
| 브라우저 JupyterLab + 업로드/다운로드 | 서버 | 서버 | 설정 없이 바로 쓸 때. 레포 반영은 Download 후 커밋 |
| VS Code → 서버 Jupyter 커널 | 로컬 레포 | 서버 커널 | 노트북 실습 (`.ipynb` 만 가능) |
| 로컬 push → 서버 `git pull` (읽기 전용 토큰) | 로컬 레포 | 서버 | `.py` 스크립트가 생기면 |
| 서버에서 commit/push | 서버 | 서버 | 쓰지 않는다 (공용 계정) |
| SSH (Remote-SSH, scp) | | | 불가. GPU 서버는 SSH를 제공하지 않는다 |

**AI 파트 작업 방식 (2026-10-23 결정)**

코드 원본은 로컬 레포 하나다. `.py` 든 `.ipynb` 든 로컬에서 작성하고, 서버에는 실행에 필요한 사본만 둔다.

| 파일 | 작성 | 실행 |
| --- | --- | --- |
| `.ipynb` | 로컬 `ai/notebooks/` | VS Code에서 서버 Jupyter 커널로 실행 |
| `.py` | 로컬 `ai/scripts/` | zip으로 묶어 JupyterLab에 업로드 → 서버 `~/ai/scripts/` 에 풀기 → 서버 터미널에서 실행 |
| LeRobot 명령 (`lerobot-train` 등) | 명령과 결과는 `results/` 에 기록 | 서버 터미널 |

- 서버에서는 `.py` 를 고치지 않는다. 고칠 일이 생기면 로컬에서 고쳐 다시 업로드한다.
- 업로드할 때는 폴더를 통째로 덮어쓴다. 일부 파일만 올리면 버전이 섞인다.
  ```bash
  # 서버 터미널, 경로 ~/ai, scripts.zip 업로드 후
  rm -rf ~/ai/scripts && python -m zipfile -e scripts.zip ~/ai/ && rm scripts.zip
  ```
- 노트북에서 업로드한 `.py` 를 불러올 때는 첫 셀에서 `sys.path.append("/home/user/ai/scripts")` 로 경로를 추가한다.
- `.py` 가 많아지고 자주 바뀌면 'push → 서버 `git pull`' 방식으로 바꾼다.

**VS Code를 서버 커널에 연결하기 (2026-10-23 확인)**

1. 서버: `lerobot` 환경에 `ipykernel` 을 설치하고 커널을 등록한다. GPU 2번과 EGL을 커널에 고정한다.
   ```bash
   conda activate lerobot
   pip install ipykernel
   python -m ipykernel install --user --name lerobot \
     --display-name "Python (lerobot, GPU2)" \
     --env CUDA_VISIBLE_DEVICES 2 --env MUJOCO_GL egl
   ```
2. 로컬: VS Code 확장 `ms-toolsai.jupyter`, `ms-toolsai.jupyter-hub` 를 설치한다.
3. 노트북 오른쪽 위 Select Kernel → Existing JupyterHub Server → URL `http://<gpu-server>`, Username `<팀 계정>`, Jupyter 비밀번호 → 커널 `Python (lerobot, GPU2)`.
4. 확인: `socket.gethostname()` 이 `jupyter12`, `torch.cuda.device_count()` 가 1이면 서버 GPU 2번에서 실행 중이다.

- 커널을 끌 때는 그 노트북의 커널만 끈다. JupyterLab의 Shut Down All Kernels는 같은 계정을 쓰는 팀원의 커널까지 끈다.

### 확인하지 못한 것


- 세션/커널 자동 종료 시간
- 저장 공간 제한
- 금지 사항 (예: 동시에 쓸 수 있는 GPU 수, 백그라운드 프로세스 허용 여부)

### LeRobot 설치 (2026-10-22 완료)

공식 문서(`docs/source/installation.mdx`, 커밋 `3991580a`) 기준이다. 버전 고정과 `git checkout` 은 노트북과 같은 조건으로 비교하려고 추가했다.

```bash
export CUDA_VISIBLE_DEVICES=2
conda create -y -n lerobot python=3.12
conda activate lerobot
conda install -y -c conda-forge ffmpeg=7.1.1
pip install --index-url https://download.pytorch.org/whl/cu128 torch==2.11.0 torchvision==0.26.0
mkdir -p ~/ai && cd ~/ai
git clone https://github.com/huggingface/lerobot.git
cd lerobot
git checkout 3991580a
pip install -e ".[training,aloha]"
python -c "import torch; print(torch.__version__, torch.cuda.is_available(), torch.cuda.device_count(), torch.cuda.get_device_name(0))"
lerobot-info
```

- evdev는 WSL에서만 필요해서 서버에는 설치하지 않는다.
- ffmpeg는 버전을 고정한다. 고정하지 않으면 그때의 최신(10/22 기준 9.0.2)이 설치되는데, torchcodec 0.11이 지원하는지 확인하지 못했다. 공식 문서가 버전이 맞지 않을 때 쓰라고 안내한 7.1.1을 쓴다.
- 이미 만든 환경에 `conda create -y` 를 다시 실행하지 않는다. 기존 환경을 지우고 새로 만들기 때문에, 도중에 중단하면 환경이 사라진다.
- 설치 결과: Python 3.12.15, torch 2.11.0+cu128, torchcodec 0.11.1+cpu, ffmpeg 7.1.1, LeRobot 0.6.2, `device_count()` 1 (H200 NVL).

## 로봇 RPi5

설치, 서보 어댑터, 팔 보정, 시계(NTP), 전원 순서는 [robot/rpi/README.md](../../robot/rpi/README.md)로 옮겼다 (2026-10-30).

## EC2 기본

- ufw 방화벽은 켜진 상태로 둔다. **22번 포트 규칙을 지우지 않는다** (SSH가 끊기면 초기화 말고는 복구할 수 없다).
- 포트를 추가할 때만 `sudo ufw allow <포트>/tcp` 를 쓴다. 처음부터 다시 설정하는 절차는 하지 않는다.
- `.pem` 키는 레포 밖(예: `C:\Users\<사용자>\.ssh\`)에 둔다.

## PyTorch CUDA 버전 고르기

**실행할 장비의 드라이버**로 정한다 (`nvidia-smi` 첫 줄의 Driver Version). 공식 문서 기준:

| torch 빌드 | 필요한 드라이버 | 설치 |
| --- | --- | --- |
| cu130 (PyPI 기본) | 580.65 이상 | `pip install torch` |
| cu128 | 570.86 이상 | `pip install --index-url https://download.pytorch.org/whl/cu128 torch torchvision` |

노트북(576.57)과 GPU 서버(570.211) 모두 580 미만이라 cu128을 쓴다. torch를 먼저 설치하고 LeRobot을 설치한다. 순서가 바뀌면 cu130이 설치된다.

## ACT 시범 학습 진행

체크리스트 원본은 Notion 'ACT 초기 세팅'이다.

| 단계 | 상태 | 하는 곳 |
| --- | --- | --- |
| 0~3. 개념, WSL, 설치, 데이터 확인 | 완료 | 노트북 |
| 4. 공개 모델 10 에피소드 평가 | 완료 (10/22, GPU 서버, 성공률 70%) | GPU 서버 |
| 5. 테스트 학습 2,000 step, 시범 학습 20,000 step | 완료 (10/23, 20,000 step 40분, GPU 메모리 2.2GB) | GPU 서버, `scripts/run_act_pilot.sh` |
| 6. 내 모델 평가 | 완료 (10/23, 성공률 50%) | GPU 서버 |

- 4단계: 이미 학습된 공개 모델(`lerobot/act_aloha_sim_transfer_cube_human`)에게 시뮬레이터에서 큐브 넘기기를 10번 시키고 성공률과 영상을 얻는다. 환경 점검과 6단계 비교 기준이 목적이다.
- 공개 모델은 예전 형식이라 `migrate_policy_normalization.py` 로 변환한 뒤 평가한다 ([README](../README.md#공개-act-모델-시뮬레이터-평가)).
