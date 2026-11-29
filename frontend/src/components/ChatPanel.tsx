import type { ReactNode } from "react";

export default function ChatPanel({ children }: { children: ReactNode }) {
  return (
    <main aria-label="Chat" className="flex min-w-0 flex-1 flex-col">
      <div className="flex-1 overflow-y-auto p-6">{children}</div>
      <div className="border-t border-gray-200 p-4">
        <label htmlFor="ask" className="sr-only">
          Ask a question
        </label>
        <input
          id="ask"
          type="text"
          placeholder="Ask about your data (coming soon)"
          className="w-full rounded border border-gray-300 p-3 focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent"
        />
      </div>
    </main>
  );
}
