package com.a201.backend.auth;

import java.io.IOException;
import java.util.Set;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.boot.context.properties.EnableConfigurationProperties;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.http.HttpMethod;
import org.springframework.http.HttpStatus;
import org.springframework.security.config.annotation.web.builders.HttpSecurity;
import org.springframework.security.config.annotation.web.configurers.RequestCacheConfigurer;
import org.springframework.security.oauth2.client.registration.ClientRegistration;
import org.springframework.security.oauth2.client.registration.InMemoryClientRegistrationRepository;
import org.springframework.security.oauth2.core.AuthorizationGrantType;
import org.springframework.security.oauth2.core.OAuth2AuthenticationException;
import org.springframework.security.web.SecurityFilterChain;
import org.springframework.security.web.authentication.AnonymousAuthenticationFilter;
import org.springframework.security.web.authentication.AuthenticationFailureHandler;
import org.springframework.security.web.authentication.SimpleUrlAuthenticationSuccessHandler;
import org.springframework.security.web.authentication.logout.HttpStatusReturningLogoutSuccessHandler;
import org.springframework.security.web.csrf.CookieCsrfTokenRepository;
import org.springframework.security.web.csrf.CsrfFilter;
import org.springframework.security.web.csrf.CsrfToken;
import org.springframework.security.web.servlet.util.matcher.PathPatternRequestMatcher;
import org.springframework.security.web.util.matcher.OrRequestMatcher;
import org.springframework.security.web.util.matcher.RequestMatcher;
import org.springframework.util.StringUtils;
import org.springframework.web.filter.OncePerRequestFilter;
import org.springframework.web.util.UriComponentsBuilder;

import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;

import tools.jackson.databind.json.JsonMapper;

/**
 * 운영자 인증 (API 9.1). GitLab OAuth 로 로그인하고 서버 메모리 세션 쿠키로 다닌다.
 * 상태를 바꾸는 요청은 쿠키 방식 CSRF 토큰(XSRF-TOKEN 쿠키 → X-XSRF-TOKEN 헤더)을 검사한다.
 * 설비 게이트웨이의 보고(API 6.4, 7.1)는 세션 대신 장치 키(API 9.2, {@link DeviceKeyFilter})로 받고 CSRF 를 보지 않는다.
 * 배포 파이프라인 장치 키는 아직 없어 배포 파이프라인이 부르는 busy 와 /health 는 열어 둔다.
 */
@Configuration(proxyBeanMethods = false)
@EnableConfigurationProperties({ AuthProperties.class, DeviceKeys.class })
class SecurityConfig {

	static final String DEV_LOGIN = "/api/auth/dev-login";

	static final String GITLAB = "gitlab";

	/** 로그인 시작 주소의 앞부분. 뒤에 /gitlab 이 붙는다 */
	static final String AUTHORIZATION_BASE = "/api/auth/oauth2/authorization";

	/** GitLab 이 돌려보내는 주소의 앞부분. 뒤에 /gitlab 이 붙는다 */
	static final String CALLBACK_BASE = "/api/auth/oauth2/code";

	/** GitLab 로그인 실패 때 그대로 화면에 넘기는 이유. 나머지는 GITLAB_ERROR 로 묶는다 (API 9.1) */
	private static final Set<String> LOGIN_ERRORS = Set.of(LoginRejectedException.Reason.NOT_REGISTERED.name(),
			LoginRejectedException.Reason.ACCOUNT_DISABLED.name());

	private static final Logger log = LoggerFactory.getLogger(SecurityConfig.class);

	@Bean
	SecurityFilterChain securityFilterChain(HttpSecurity http, AuthProperties auth, DeviceKeys deviceKeys,
			UserService users, JsonMapper json) throws Exception {
		SecurityProblemHandler problems = new SecurityProblemHandler(json);
		RequestMatcher deviceEndpoints = deviceEndpoints();
		CookieCsrfTokenRepository csrfTokens = CookieCsrfTokenRepository.withHttpOnlyFalse();
		csrfTokens.setCookieCustomizer(cookie -> cookie.path(auth.cookiePath())
			.secure(auth.cookieSecure())
			.sameSite("Lax"));
		http.csrf(csrf -> csrf.spa()
			.csrfTokenRepository(csrfTokens)
			.ignoringRequestMatchers(DEV_LOGIN)
			.ignoringRequestMatchers(deviceEndpoints))
			.addFilterAfter(new CsrfCookieFilter(), CsrfFilter.class)
			.addFilterBefore(new AccountRefreshFilter(users), AnonymousAuthenticationFilter.class)
			.addFilterBefore(new DeviceKeyFilter(deviceKeys.byHash(), deviceEndpoints),
					AnonymousAuthenticationFilter.class)
			.authorizeHttpRequests(requests -> {
				requests.requestMatchers("/health", "/health/**", "/error").permitAll()
					// 배포 파이프라인. 장치 키(API 9.2)가 생기면 막는다
					.requestMatchers(HttpMethod.GET, "/api/robots/*/busy").permitAll()
					.requestMatchers(AUTHORIZATION_BASE + "/**", CALLBACK_BASE + "/**").permitAll()
					// API 문서 화면. SWAGGER_ENABLED 가 꺼진 환경(운영)에서는 없는 주소라 404 다
					.requestMatchers("/v3/api-docs", "/v3/api-docs/**", "/swagger-ui.html", "/swagger-ui/**")
					.permitAll();
				if (auth.devLogin()) {
					requests.requestMatchers(HttpMethod.POST, DEV_LOGIN).permitAll();
				}
				requests.requestMatchers(deviceEndpoints).hasRole(DevicePrincipal.ROLE)
					// 설비·작업 부위 등록·수정 (API 6.3)
					.requestMatchers(HttpMethod.POST, "/api/equipment").hasRole(Role.ADMIN.name())
					.requestMatchers(HttpMethod.PATCH, "/api/equipment/*").hasRole(Role.ADMIN.name())
					.requestMatchers(HttpMethod.PUT, "/api/equipment/*/targets").hasRole(Role.ADMIN.name())
					.requestMatchers("/api/users", "/api/users/**").hasRole(Role.ADMIN.name())
					.anyRequest().authenticated();
			})
			.exceptionHandling(exceptions -> exceptions.authenticationEntryPoint(problems)
				.accessDeniedHandler(problems))
			// 401 이 난 요청을 세션에 남겨 두었다가 로그인 뒤 그리로 보내지 않는다. 로그인 뒤에는 늘 화면으로 간다
			.requestCache(RequestCacheConfigurer::disable)
			.logout(logout -> logout.logoutUrl("/api/auth/logout")
				.logoutSuccessHandler(new HttpStatusReturningLogoutSuccessHandler(HttpStatus.NO_CONTENT)));
		if (auth.gitlab().enabled()) {
			SimpleUrlAuthenticationSuccessHandler success = new SimpleUrlAuthenticationSuccessHandler(auth.successUrl());
			success.setAlwaysUseDefaultTargetUrl(true);
			http.oauth2Login(login -> login
				// 로그인 화면은 관제 화면에 있다. 지정하지 않으면 Spring 이 /login 기본 화면을 만든다
				.loginPage(AUTHORIZATION_BASE + "/" + GITLAB)
				.clientRegistrationRepository(new InMemoryClientRegistrationRepository(gitlab(auth.gitlab())))
				.authorizationEndpoint(endpoint -> endpoint.baseUri(AUTHORIZATION_BASE))
				.redirectionEndpoint(endpoint -> endpoint.baseUri(CALLBACK_BASE + "/*"))
				.userInfoEndpoint(endpoint -> endpoint.userService(new GitLabUserService(users)))
				.successHandler(success)
				.failureHandler(loginFailure(auth.failureUrl())));
		}
		return http.build();
	}

	/** 설비 게이트웨이가 장치 키로 부르는 곳: 진동 요약(API 6.4), 이상 이벤트(API 7.1) */
	static RequestMatcher deviceEndpoints() {
		PathPatternRequestMatcher.Builder paths = PathPatternRequestMatcher.withDefaults();
		return new OrRequestMatcher(paths.matcher(HttpMethod.POST, "/api/equipment/*/vibration-samples"),
				paths.matcher(HttpMethod.POST, "/api/anomaly-events"));
	}

	/** GitLab. 사용자 정보만 읽으므로 read_user 만 요청한다 */
	private static ClientRegistration gitlab(AuthProperties.GitLab gitlab) {
		String base = gitlab.baseUrl().replaceAll("/+$", "");
		return ClientRegistration.withRegistrationId(GITLAB)
			.clientName("GitLab")
			.clientId(gitlab.clientId())
			.clientSecret(gitlab.clientSecret())
			.authorizationGrantType(AuthorizationGrantType.AUTHORIZATION_CODE)
			.redirectUri(StringUtils.hasText(gitlab.redirectUri()) ? gitlab.redirectUri()
					: "{baseUrl}" + CALLBACK_BASE + "/{registrationId}")
			.scope("read_user")
			.authorizationUri(base + "/oauth/authorize")
			.tokenUri(base + "/oauth/token")
			.userInfoUri(base + "/api/v4/user")
			.userNameAttributeName("username")
			.build();
	}

	/** 실패한 이유를 ?error= 로 붙여 관제 화면 로그인 주소로 보낸다 */
	private static AuthenticationFailureHandler loginFailure(String failureUrl) {
		return (request, response, e) -> {
			String code = (e instanceof OAuth2AuthenticationException oauth
					&& LOGIN_ERRORS.contains(oauth.getError().getErrorCode()))
							? oauth.getError().getErrorCode() : GitLabUserService.GITLAB_ERROR;
			if (code.equals(GitLabUserService.GITLAB_ERROR)) {
				log.warn("GitLab 로그인 실패: {}", e.getMessage());
			}
			response.sendRedirect(UriComponentsBuilder.fromUriString(failureUrl)
				.queryParam("error", code)
				.build()
				.toUriString());
		};
	}

	/**
	 * 응답마다 XSRF-TOKEN 쿠키가 있게 한다. Spring Security 는 토큰을 쓸 때에만 쿠키를 만들어서,
	 * 화면이 처음 POST 하기 전에 쿠키를 받을 수 있도록 여기서 토큰을 읽는다.
	 */
	private static final class CsrfCookieFilter extends OncePerRequestFilter {

		@Override
		protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response, FilterChain chain)
				throws ServletException, IOException {
			if (request.getAttribute(CsrfToken.class.getName()) instanceof CsrfToken token) {
				token.getToken();
			}
			chain.doFilter(request, response);
		}

	}

}
