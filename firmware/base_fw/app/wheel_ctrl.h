/* 바퀴 하나의 속도 제어기: 피드포워드 + PI, 적분 누적 제한.
 * ⚠️ 사람 검토 필수 (CLAUDE.md 모터 제어, 11/16 AI 초안 허용): 실물에서 이득을 맞추고 확인한다. */
#ifndef WHEEL_CTRL_H
#define WHEEL_CTRL_H

typedef struct {
    float kp;        /* [duty/(rad/s)] */
    float ki;        /* [duty/rad] */
    float ff_gain;   /* [duty/(rad/s)] */
    float ff_static; /* [duty] 목표 ≠ 0 일 때 정지 마찰을 넘는 몫 */
    float max_duty;  /* 0..1 */
} wheel_gains_t;

typedef struct {
    float integral; /* [duty] */
} wheel_ctrl_t;

void wheel_ctrl_reset(wheel_ctrl_t *c);

/* 목표·측정 바퀴 각속도 [rad/s] → duty (-max_duty..max_duty). 목표가 0 이면 0 (단락 제동)과 적분 비움. */
float wheel_ctrl_step(wheel_ctrl_t *c, const wheel_gains_t *g, float target, float speed, float dt);

/* 목표를 가속 제한(accel [rad/s²])으로 따라간다. */
float wheel_ramp(float current, float goal, float accel, float dt);

#endif /* WHEEL_CTRL_H */
