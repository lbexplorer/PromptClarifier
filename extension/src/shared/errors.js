export class ExtensionRequestError extends Error {
  constructor(message, { code = "REQUEST_FAILED", status = null } = {}) {
    super(message);
    this.name = "ExtensionRequestError";
    this.code = code;
    this.status = status;
  }
}

export function toErrorPayload(error) {
  if (error instanceof ExtensionRequestError) {
    return {
      code: error.code,
      message: error.message,
      status: error.status,
    };
  }

  return {
    code: "UNEXPECTED_ERROR",
    message: "扩展处理请求时出现异常。",
    status: null,
  };
}
