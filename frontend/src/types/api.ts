/**
 * Standardized FastAPI error contract & normalized frontend error model.
 * Strictly aligned with backend/app/shared/exceptions/handlers.py and PRD page 55.
 */

export interface BackendValidationDetail {
  loc?: Array<string | number>;
  msg?: string;
  type?: string;
}

export interface BackendErrorEnvelope {
  status: "error";
  error: {
    code: string;
    message: string;
    details?: BackendValidationDetail[] | Record<string, unknown> | null;
  };
  request_id?: string | null;
}

export type UxFeedbackScenario =
  | "microphone_denied"
  | "voice_unrecognized"
  | "product_not_found"
  | "invalid_supplier_qr"
  | "blurry_receipt_image"
  | "ocr_failed"
  | "payment_gateway_unavailable"
  | "payment_unconfirmed"
  | "insufficient_stock"
  | "validation_failed";

export class ApiClientError extends Error {
  readonly status: number;
  readonly code: string;
  readonly userTitle: string;
  readonly userMessage: string;
  readonly nextStep: string;
  readonly requestId: string | null;
  readonly fieldErrors: Record<string, string>;
  readonly isRetryable: boolean;
  readonly isNetworkError: boolean;
  readonly isTimeoutError: boolean;

  constructor(params: {
    status: number;
    code: string;
    userTitle: string;
    userMessage: string;
    nextStep: string;
    requestId?: string | null;
    fieldErrors?: Record<string, string>;
    isRetryable?: boolean;
    isNetworkError?: boolean;
    isTimeoutError?: boolean;
  }) {
    super(params.userMessage);
    this.name = "ApiClientError";
    this.status = params.status;
    this.code = params.code;
    this.userTitle = params.userTitle;
    this.userMessage = params.userMessage;
    this.nextStep = params.nextStep;
    this.requestId = params.requestId ?? null;
    this.fieldErrors = params.fieldErrors ?? {};
    this.isRetryable = params.isRetryable ?? false;
    this.isNetworkError = params.isNetworkError ?? false;
    this.isTimeoutError = params.isTimeoutError ?? false;
  }
}
