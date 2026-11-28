/* 바퀴 속도 제어기. ⚠️ 사람 검토 필수 — 설명은 wheel_ctrl.h. */
#include "wheel_ctrl.h"

static float clampf(float x, float lo, float hi)
{
    return x < lo ? lo : (x > hi ? hi : x);
}

void wheel_ctrl_reset(wheel_ctrl_t *c)
{
    c->integral = 0.0f;
}

float wheel_ctrl_step(wheel_ctrl_t *c, const wheel_gains_t *g, float target, float speed, float dt)
{
    if (target == 0.0f) {
        c->integral = 0.0f;
        return 0.0f;
    }
    float error = target - speed;
    float ff = g->ff_gain * target + (target > 0.0f ? g->ff_static : -g->ff_static);
    float unsat = ff + g->kp * error + c->integral;
    float duty = clampf(unsat, -g->max_duty, g->max_duty);
    /* 적분 누적 제한: 포화된 쪽으로는 더 쌓지 않는다 */
    int saturated_up = unsat >= g->max_duty && error > 0.0f;
    int saturated_down = unsat <= -g->max_duty && error < 0.0f;
    if (!saturated_up && !saturated_down) {
        c->integral = clampf(c->integral + g->ki * error * dt, -g->max_duty, g->max_duty);
    }
    return duty;
}

float wheel_ramp(float current, float goal, float accel, float dt)
{
    float step = accel * dt;
    if (goal > current + step) {
        return current + step;
    }
    if (goal < current - step) {
        return current - step;
    }
    return goal;
}
