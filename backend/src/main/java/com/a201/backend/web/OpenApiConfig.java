package com.a201.backend.web;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.util.StringUtils;

import com.fasterxml.jackson.databind.PropertyNamingStrategies;

import io.swagger.v3.core.jackson.ModelResolver;
import io.swagger.v3.core.util.Json;
import io.swagger.v3.oas.models.Components;
import io.swagger.v3.oas.models.OpenAPI;
import io.swagger.v3.oas.models.info.Info;
import io.swagger.v3.oas.models.security.SecurityScheme;
import io.swagger.v3.oas.models.servers.Server;

/**
 * API 문서 화면(/swagger-ui/index.html)의 제목과 요청 보낼 주소. SWAGGER_ENABLED=true 일 때만 쓴다.
 * 기준 명세는 Docs/spec/api.md 이고 이 문서는 코드에서 만든 참고용이다.
 */
@Configuration(proxyBeanMethods = false)
@ConditionalOnProperty(name = "springdoc.api-docs.enabled", havingValue = "true")
class OpenApiConfig {

	static final String DEVICE_KEY = "device-key";

	/**
	 * 문서의 필드 이름을 실제 API 와 같은 snake_case 로 만든다 (API 2.2, spring.jackson.property-naming-strategy).
	 * 문서 생성기(swagger-core)는 앱의 JsonMapper(Jackson 3)가 아니라 자기 Jackson 2 매퍼로 필드를 읽기 때문에
	 * 따로 맞추지 않으면 예시가 camelCase 로 나와 Try it out 이 400 이 된다.
	 */
	@Bean
	ModelResolver snakeCaseModelResolver() {
		return new ModelResolver(Json.mapper().copy().setPropertyNamingStrategy(PropertyNamingStrategies.SNAKE_CASE));
	}

	@Bean
	OpenAPI openApi(@Value("${a201.swagger.path-prefix:}") String pathPrefix) {
		OpenAPI api = new OpenAPI().info(new Info().title("A201 작업 관리 서버")
			.version("v1")
			.description("기준 명세: Docs/spec/api.md. 로그인한 브라우저에서 Try it out 을 쓰면 세션 쿠키가 붙는다. "
					+ "설비 장치용(진동 요약 6.4, 이상 이벤트 7.1)은 Authorize 에 장치 키 원문을 넣는다."))
			// 설비 게이트웨이의 장치 키 (API 9.2). 컨트롤러의 @SecurityRequirement(name = "device-key") 가 가리킨다
			.components(new Components().addSecuritySchemes(DEVICE_KEY, new SecurityScheme()
				.type(SecurityScheme.Type.HTTP)
				.scheme("bearer")
				.description("설비 장치 키 원문. 서버 .env 의 EQUIPMENT_DEVICE_KEYS 에는 이 값의 SHA-256 이 있다")));
		// dev 는 Caddy 가 /dev 를 떼고 넘기므로 Try it out 이 /dev 아래로 보내게 한다. 비우면 요청 주소를 쓴다
		if (StringUtils.hasText(pathPrefix)) {
			api.addServersItem(new Server().url(pathPrefix));
		}
		return api;
	}

}
