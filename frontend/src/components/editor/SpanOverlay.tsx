"use client";

import { useState } from "react";
import type { PageLayout, SpanInfo } from "@/lib/api";
import { displayFontSize, pdfRectToScreen } from "@/lib/geometry";
import { S } from "@/strings";
import { SpanInput } from "./SpanInput";

type Props = {
  layout: PageLayout;
  displayWidth: number;
  disabled: boolean;
  submitDisabled: boolean;
  onEdit: (span: SpanInfo, text: string) => Promise<string | null>;
  onDirty: (dirty: boolean) => void;
};

export function SpanOverlay({ layout, displayWidth, disabled, submitDisabled, onEdit, onDirty }: Props) {
  const [editing, setEditing] = useState<SpanInfo | null>(null);
  const editable = layout.spans.filter((s) => s.horizontal && s.text.trim() !== "");

  return (
    <div className="absolute inset-0">
      {editable.map((s) => {
        if (s === editing) return null;
        const r = pdfRectToScreen(s.bbox, layout.width, displayWidth);
        return (
          <button
            key={s.id}
            type="button"
            disabled={disabled}
            title={s.readable ? undefined : S.unreadable}
            aria-label={s.readable ? s.text : S.unreadable}
            onClick={() => setEditing(s)}
            className={`absolute cursor-text rounded-[2px] transition-colors disabled:cursor-default ${
              s.readable
                ? "hover:bg-blue-500/[0.06] hover:ring-1 hover:ring-blue-400/60"
                : "border border-dashed border-amber-500/80 hover:bg-amber-400/10"
            } focus-visible:outline-2 focus-visible:outline-blue-500`}
            style={{ left: r.left, top: r.top, width: r.width, height: r.height }}
          />
        );
      })}
      {editing && (
        <SpanInput
          key={editing.id}
          span={editing}
          rect={pdfRectToScreen(editing.bbox, layout.width, displayWidth)}
          fontSize={displayFontSize(editing.size, layout.width, displayWidth)}
          onCancel={() => setEditing(null)}
          onDirty={onDirty}
          submitDisabled={submitDisabled}
          // При успехе поле остаётся (заблокированным), пока страница не сменится
          // новой картинкой: владелец пересоздаёт оверлей вместе с ней — без мигания старого текста.
          onSubmit={(text) => onEdit(editing, text)}
        />
      )}
    </div>
  );
}
