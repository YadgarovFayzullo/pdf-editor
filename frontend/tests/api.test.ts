import { afterEach, describe, expect, it, vi } from "vitest";
import { errorMessage } from "@/strings";
import { ApiError, applyEdit, pageImageUrl, redo, undo, uploadDocument, type SpanInfo } from "@/lib/api";

afterEach(() => vi.unstubAllGlobals());

function stubFetch(status: number, body: unknown) {
  const fn = vi.fn(async () => new Response(JSON.stringify(body), { status }));
  vi.stubGlobal("fetch", fn);
  return fn;
}

describe("api", () => {
  it("uploadDocument бросает ApiError с кодом needs_password", async () => {
    stubFetch(422, { detail: { code: "needs_password" } });
    const file = new File(["%PDF"], "a.pdf", { type: "application/pdf" });
    const err = await uploadDocument(file).catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(422);
    expect(err.code).toBe("needs_password");
  });

  it("стандартная ошибка валидации FastAPI не даёт code", async () => {
    stubFetch(422, { detail: [{ msg: "x" }] });
    const err = await uploadDocument(new File(["x"], "a.pdf")).catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err.code).toBeUndefined();
  });

  it("uploadDocument отправляет пароль в форме", async () => {
    const fn = stubFetch(201, { id: "1", filename: "a.pdf", page_count: 1, page_kinds: ["text"], revision: 0 });
    await uploadDocument(new File(["x"], "a.pdf"), "secret");
    const init = (fn.mock.calls[0] as unknown as [string, RequestInit])[1];
    expect((init.body as FormData).get("password")).toBe("secret");
  });

  it("applyEdit, undo и redo отправляют ревизию вкладки", async () => {
    const fn = stubFetch(200, { revision: 4, font_replaced: false, scale: 1 });
    const span = { id: "0-0-0" } as SpanInfo;
    await applyEdit("d1", 0, span, "новый", 3);
    await undo("d1", 4);
    await redo("d1", 5);
    const bodies = (fn.mock.calls as unknown as [string, RequestInit][]).map(([url, init]) => [
      url,
      JSON.parse(init.body as string),
    ]);
    expect(bodies).toEqual([
      ["/api/documents/d1/edits", { page: 0, span, new_text: "новый", revision: 3 }],
      ["/api/documents/d1/undo", { revision: 4 }],
      ["/api/documents/d1/redo", { revision: 5 }],
    ]);
  });

  it("409 conflict на устаревшей ревизии даёт код conflict", async () => {
    stubFetch(409, { detail: { code: "conflict" } });
    const err = await undo("d1", 0).catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err.code).toBe("conflict");
  });

  it("понятные тексты для 429 и сбоев воркера", () => {
    expect(errorMessage(new ApiError(429, "rate_limited"))).toBe("Слишком много попыток. Попробуйте позже");
    expect(errorMessage(new ApiError(503, "worker_failed"))).toBe("Не удалось обработать файл, попробуйте ещё раз");
    expect(errorMessage(new ApiError(422, "unsupported_chars"))).toBe("В шрифтах нет некоторых символов из нового текста");
  });

  it("pageImageUrl", () => {
    expect(pageImageUrl("x", 2, 1.5, 7)).toBe("/api/documents/x/pages/2/image?scale=1.5&v=7");
  });
});
