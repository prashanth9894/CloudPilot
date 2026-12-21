"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { previewRepoFile } from "@/lib/github-oauth";
import { Button } from "./ui/button";

const allowed = new Set(
  "main header footer nav section article aside div p span a h1 h2 h3 h4 h5 h6 ul ol li strong em b i br hr pre code blockquote figure figcaption table thead tbody tr td th button label small style".split(
    " ",
  ),
);

export function staticDocument(html: string) {
  // A template keeps source elements inert while we rebuild a display-only subset.
  const source = document.createElement("template");
  source.innerHTML = html;
  const output = document.createElement("template");
  function copy(parent: Node, target: Node, depth: number) {
    if (depth > 64) return;
    for (const node of Array.from(parent.childNodes)) {
      if (node.nodeType === Node.TEXT_NODE) {
        target.appendChild(document.createTextNode(node.textContent ?? ""));
      } else if (node.nodeType === Node.ELEMENT_NODE) {
        const el = node as Element;
        if (
          el.namespaceURI !== "http://www.w3.org/1999/xhtml" ||
          !allowed.has(el.localName)
        )
          continue;
        const clean = output.content.ownerDocument.createElement(el.localName);
        for (const name of ["class", "id", "style"]) {
          const value = el.getAttribute(name);
          if (value) clean.setAttribute(name, value);
        }
        target.appendChild(clean);
        copy(el, clean, depth + 1);
      }
    }
  }
  copy(source.content, output.content, 0);
  return `<!doctype html><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"><body>${output.innerHTML}</body>`;
}

export function StaticPreview({
  orgId,
  repository,
  sha,
}: {
  orgId: string;
  repository: string;
  sha: string;
}) {
  const [open, setOpen] = useState(false);
  const [owner, repo] = repository.split("/");
  const file = useQuery({
    queryKey: ["static-preview", orgId, repository, sha],
    queryFn: () => previewRepoFile(orgId, owner, repo, sha, "index.html"),
    select: (data) => staticDocument(data.content),
    enabled: open,
    retry: false,
    gcTime: 0,
  });
  return (
    <>
      <Button
        variant="outline"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        {open ? "Close preview" : "Preview HTML"}
      </Button>
      {open && (
        <div className="order-last w-full min-w-0 space-y-2 border-t pt-3">
          <p className="text-xs text-muted-foreground">
            Static snapshot of index.html · Inline styles only. Scripts, images
            and external files are disabled.
          </p>
          {file.isPending && <p role="status">Loading index.html…</p>}
          {file.isError && (
            <p role="alert">
              Could not load index.html. Check GitHub access and that this
              commit has a root index.html under 64 KiB.{" "}
              <button className="underline" onClick={() => void file.refetch()}>
                Retry
              </button>
            </p>
          )}
          {file.data && (
            <iframe
              title={`Static HTML at ${sha.slice(0, 12)}`}
              sandbox=""
              referrerPolicy="no-referrer"
              className="h-[55vh] w-full rounded-lg border bg-white"
              srcDoc={file.data}
            />
          )}
        </div>
      )}
    </>
  );
}
