"use client";
import { useRef } from "react";
import * as Dialog from "@radix-ui/react-dialog";
import { X } from "lucide-react";
import { Button } from "./ui/button";

export function Modal({
  title,
  close,
  children,
}: {
  title: string;
  close: () => void;
  children: React.ReactNode;
}) {
  const opener = useRef<HTMLElement | null>(null);
  return (
    <Dialog.Root
      open
      onOpenChange={(open) => {
        if (!open) close();
      }}
    >
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-slate-950/40" />
        <Dialog.Content
          onOpenAutoFocus={() => {
            opener.current = document.activeElement as HTMLElement;
          }}
          onCloseAutoFocus={(event) => {
            event.preventDefault();
            opener.current?.focus({ preventScroll: true });
          }}
          aria-describedby={undefined}
          className="panel fixed left-1/2 top-[16%] z-50 max-h-[75vh] w-[min(92vw,470px)] -translate-x-1/2 overflow-auto p-6"
        >
          <Dialog.Title className="section-title mb-5">{title}</Dialog.Title>
          {children}
          <Dialog.Close asChild>
            <Button
              aria-label="Close"
              className="absolute right-4 top-4"
              variant="ghost"
              size="icon"
            >
              <X />
            </Button>
          </Dialog.Close>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
