// Все тексты интерфейса — здесь.
export const S = {
  appName: "Редактор PDF",
  loading: "Загрузка…",
  email: "Электронная почта",
  password: "Пароль",
  passwordNew: "Придумайте пароль (не короче 8 символов)",

  loginTitle: "Вход",
  loginButton: "Войти",
  loginFailed: "Неверная почта или пароль",

  inviteTitle: "Регистрация по приглашению",
  inviteInvalid: "Приглашение недействительно или уже использовано",
  inviteButton: "Создать аккаунт",
  inviteEmailTaken: "Эта почта уже зарегистрирована",
  inviteBadInput: "Проверьте почту и пароль (пароль не короче 8 символов)",

  docsTitle: "Мои документы",
  docsEmpty: "Документов пока нет. Загрузите PDF — кнопкой или перетащите файл сюда.",
  docsPages: (n: number) => `${n} стр.`,
  upload: "Загрузить PDF",
  uploading: "Загружаем…",
  dropHere: "Отпустите файл, чтобы загрузить",
  open: "Открыть",
  delete: "Удалить",
  deleteConfirm: (name: string) => `Удалить «${name}»?`,
  logout: "Выйти",
  adminLink: "Приглашения",
  back: "К документам",
  onlyPdf: "Нужен файл PDF",

  passwordPrompt: "Файл защищён паролем. Введите пароль и повторите загрузку.",
  passwordLabel: "Пароль от файла",
  passwordRetry: "Загрузить",

  adminTitle: "Приглашения",
  adminRoleUser: "Сотрудник",
  adminRoleAdmin: "Администратор",
  adminCreate: "Создать приглашение",
  adminLinkLabel: "Ссылка для приглашения (действует 7 дней)",
  adminCopy: "Копировать",
  adminCopied: "Скопировано",
  adminForbidden: "Раздел доступен только администратору",

  undo: "Отменить",
  redo: "Повторить",
  undoHint: "Отменить (Ctrl+Z)",
  redoHint: "Повторить (Ctrl+Shift+Z)",
  zoom: "Масштаб",
  download: "Скачать",
  reload: "Обновить",
  docNotFound: "Документ не найден",
  pageLabel: (n: number) => `Страница ${n}`,
  pageLoadFailed: "Не удалось загрузить страницу",
  retry: "Повторить попытку",
  editHint: "Enter — сохранить, Esc — отмена",
  saving: "Сохраняем…",
  finishEditFirst: "Сначала завершите правку: Enter — применить, Esc — отменить",

  networkError: "Нет связи с сервером. Попробуйте ещё раз.",
  unknownError: "Что-то пошло не так. Попробуйте ещё раз.",
  errors: {
    too_large: "Файл слишком большой",
    broken: "Не удалось прочитать файл — возможно, он повреждён",
    needs_password: "Файл защищён паролем",
    wrong_password: "Неверный пароль от файла",
    too_many_pages: "В документе слишком много страниц",
    no_room: "Текст не помещается в строку. Сократите его.",
    unsupported_chars: "В шрифтах нет некоторых символов из нового текста",
    rotated: "Повёрнутый текст править нельзя",
    not_text_page: "На этой странице нет текста для правки",
    conflict: "Документ изменился в другой вкладке — обновите страницу",
    nothing_to_undo: "Нечего отменять",
    nothing_to_redo: "Нечего повторять",
    rate_limited: "Слишком много попыток. Попробуйте позже",
    worker_failed: "Не удалось обработать файл, попробуйте ещё раз",
    timeout: "Обработка заняла слишком много времени, попробуйте ещё раз",
  } as Record<string, string>,

  // Страницы без текста
  scan: "Это скан — правка недоступна",
  emptyPage: "Текст не найден",
  fontReplaced: "Шрифт заменён на похожий",
  unreadable: "Текст не читается — наберите фрагмент заново",
} as const;

import { ApiError } from "@/lib/api";

export function errorMessage(e: unknown): string {
  if (e instanceof ApiError) {
    if (e.code && S.errors[e.code]) return S.errors[e.code];
    if (e.status === 413) return S.errors.too_large;
    return S.unknownError;
  }
  return S.networkError;
}
