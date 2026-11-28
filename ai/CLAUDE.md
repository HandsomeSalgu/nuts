# ai

- LeRobot은 이 레포 밖(GPU 서버 `~/ai/lerobot`, 노트북 WSL `~/lerobot`, 로봇 RPi5 `~/lerobot`, 0.6.2 / 커밋 3991580a)에 설치한다. 이 폴더에는 우리 코드와 기록만 둔다. LeRobot 소스를 복사해 오지 않는다.
- 학습과 시뮬레이터 평가는 GPU 서버(GPU 2번, conda `lerobot`)에서 한다. 노트북 WSL에서는 시뮬레이터를 렌더링하지 않는다 (블루스크린). 장비 규칙은 `docs/compute-env.md`.
- 데이터셋, 체크포인트, 평가 영상은 커밋하지 않는다. 결과는 숫자와 명령어만 `results/` 에 남긴다.
- 키 이름은 LeRobot 규칙을 따른다. 특히 `observation.environment_state` 는 철자가 다르면 에러 없이 무시된다.
- 로봇 쪽 실행(모터, 카메라, 정지)은 RPi5 robot client 담당이다. 이 폴더의 코드는 관측/행동만 주고받는다 (Remote Inference).
- 데이터 규격은 #82에서 정하고 확정되면 `Docs/spec/` 을 따른다. 규격에 없는 키를 임의로 만들지 않는다.
- 프로젝트 단위는 SI지만 LeRobot SO 팔로워의 관절 값은 rad가 아니다 (설정에 따라 degree 또는 -100~100 정규화 값). 학습 데이터에서는 변환하지 않고, 쓰는 단위를 규격에 적는다.
