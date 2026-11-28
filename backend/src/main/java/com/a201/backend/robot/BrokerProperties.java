package com.a201.backend.robot;

import org.springframework.boot.context.properties.ConfigurationProperties;

/**
 * 백엔드가 붙는 MQTT 브로커 (통신 규격 7장). 운영 계정·ACL 은 인프라가 정한다.
 *
 * @param clientId 환경마다 고정한다 (backend-{환경}). 같은 ID 로 두 곳이 붙으면 서로 끊는다
 * @param username 비어 있으면 계정 없이 붙는다 (로컬 compose 의 EMQX)
 */
@ConfigurationProperties("a201.mqtt")
record BrokerProperties(String url, String clientId, String username, String password) {

}
