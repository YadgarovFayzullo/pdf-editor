import Link from "next/link";
import { S } from "@/strings";

// Заглушка: редактор документа — Task 11.
export default function EditorPlaceholder() {
  return (
    <main className="mx-auto max-w-3xl px-4 py-8">
      <Link href="/" className="text-sm text-blue-700 hover:underline">{S.back}</Link>
      <p className="mt-4 text-gray-600">{S.editorPlaceholder}</p>
    </main>
  );
}
