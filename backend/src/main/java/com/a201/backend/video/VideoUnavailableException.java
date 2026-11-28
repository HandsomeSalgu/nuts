package com.a201.backend.video;

/** 지금 영상을 줄 수 없다 (API 8.4). 화면은 잠시 뒤 다시 연다. */
public class VideoUnavailableException extends RuntimeException {

	/** API 오류의 code 로 나간다 (ErrorCode). */
	public enum Reason {
		/** 로봇 영상 주소가 설정되지 않았거나 그 카메라의 토픽이 없다 */
		VIDEO_NOT_CONFIGURED,
		/** 로봇 web_video_server 에 붙지 못했거나 오류를 받았다 */
		VIDEO_UNREACHABLE,
		/** 동시에 열 수 있는 영상 수를 넘었다 */
		VIDEO_BUSY
	}

	private final Reason reason;

	public VideoUnavailableException(Reason reason, String message) {
		super(message);
		this.reason = reason;
	}

	public Reason reason() {
		return reason;
	}

}
