import { ApiError } from "./client";

const fieldMessages: Record<string, string> = {
  "body.target_url": "Нужна ссылка http(s)://",
  "body.slug": "От 3 до 64 символов: латиница, цифры, - и _",
  "body.expires_at": "Срок уже прошёл",
};

export function errorMessage(error: unknown): string {
  if (!(error instanceof ApiError)) {
    return "Сервер недоступен";
  }
  switch (error.status) {
    case 401:
    case 403:
      return "Нет доступа";
    case 404:
      return "Ссылка не найдена";
    case 409:
      return "Адрес занят";
    case 422:
      if (error.field === "body.slug" && error.reason === "is reserved") {
        return "Адрес зарезервирован";
      }
      return (error.field && fieldMessages[error.field]) ?? "Проверьте данные";
    default:
      return `Ошибка ${error.status}`;
  }
}
