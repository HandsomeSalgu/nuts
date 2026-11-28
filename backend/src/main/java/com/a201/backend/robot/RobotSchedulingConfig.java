package com.a201.backend.robot;

import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.context.annotation.Configuration;
import org.springframework.scheduling.annotation.EnableScheduling;

/** {@link RobotTicker} 의 1초 확인을 켠다. 테스트는 a201.robot.tick-enabled=false 로 끄고 직접 부른다. */
@Configuration(proxyBeanMethods = false)
@EnableScheduling
@ConditionalOnProperty(name = "a201.robot.tick-enabled", havingValue = "true", matchIfMissing = true)
class RobotSchedulingConfig {

}
