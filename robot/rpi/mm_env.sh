# 실물 로봇 터미널 준비 (Pi). deploy.sh 가 배포한 코드(~/mm/current)를 쓴다.
#   source ~/mm/current/robot/rpi/mm_env.sh
# conda(miniforge) 를 PATH 에서 빼고 ROS Jazzy 와 배포된 워크스페이스를 켠다.
# conda 파이썬이 잡히면 ROS 파이썬 패키지를 못 찾는다.
conda deactivate 2>/dev/null
conda deactivate 2>/dev/null
PATH=$(echo "$PATH" | tr ":" "\n" | grep -v miniforge3 | paste -sd:)
export PATH
source /opt/ros/jazzy/setup.bash
source "$HOME/mm/current/robot/install/setup.bash"
echo "ROS 준비: $(readlink -f "$HOME/mm/current") (python3: $(command -v python3))"
