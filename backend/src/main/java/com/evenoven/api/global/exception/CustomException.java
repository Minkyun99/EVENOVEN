package com.evenoven.api.global.exception;

import com.evenoven.api.global.error.ErrorCode;
import lombok.Getter;

// 서비스 로직에서 “이 에러를 터뜨릴게” 하고 던지는 예외
@Getter
public class CustomException extends RuntimeException {

    private final ErrorCode errorCode;

    public CustomException(ErrorCode errorCode) {
        super(errorCode.getMessage());
        this.errorCode = errorCode;
    }
}
