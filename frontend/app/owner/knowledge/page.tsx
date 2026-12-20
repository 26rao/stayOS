"use client";

import { FormEvent, useCallback, useEffect, useRef, useState } from "react";

import { AuthenticatedShell } from "@/components/shell/AuthenticatedShell";
import { IconBookOpen, IconSparkles } from "@/components/ui/icons";
import {
  Badge,
  Button,
  Card,
  EmptyState,
  ErrorBanner,
  Skeleton,
} from "@/components/ui/primitives";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";

interface KnowledgeDoc {
  id: string;
  title: string;
  version: number;
  filename: string;
  content_type: string;
  byte_size: number;
  page_count: number;
  chunk_count: number;
  embedding_model_version: string;
  status: string;
  created_at: string;
}

interface Citation {
  document_id: string;
  chunk_id: string;
  title: string;
  version: number;
  page: number;
  chunk_index: number;
  snippet: string;
  score: number;
}

interface QueryResult {
  query: string;
  answer: string;
  abstained: boolean;
  citations: Citation[];
  retrieval_mode: string;
  embedding_model_version: string;
}

export default function OwnerKnowledgePage() {
  const { activeMembership, activeRole } = useAuth();
  const [index, setIndex] = useState<{ hotelId: string; items: KnowledgeDoc[]; error?: string } | null>(null);
  const listRequest = useRef(0);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [title, setTitle] = useState("");
  const [file, setFile] = useState<File | null>(null);

  const [testQuery, setTestQuery] = useState("");
  const [querying, setQuerying] = useState(false);
  const [queryResult, setQueryResult] = useState<QueryResult | null>(null);

  const hotelId =
    activeRole === "owner" ? activeMembership?.hotel_id ?? "" : "";
  const currentIndex = index?.hotelId === hotelId ? index : null;
  const docs = currentIndex?.items ?? [];

  const loadDocs = useCallback(async (targetHotelId: string) => {
    if (!targetHotelId) return;
    const request = ++listRequest.current;
    setIndex(null);
    try {
      const res = await apiFetch<{ items: KnowledgeDoc[] }>(
        `/api/v1/hotels/${targetHotelId}/knowledge/documents?limit=50`,
      );
      if (request === listRequest.current) setIndex({ hotelId: targetHotelId, items: res.items });
    } catch (err) {
      if (request === listRequest.current) setIndex({ hotelId: targetHotelId, items: [],
        error: err instanceof Error ? err.message : "Failed to load documents" });
    }
  }, []);

  useEffect(() => {
    void loadDocs(hotelId);
    return () => { listRequest.current++; };
  }, [hotelId, loadDocs]);

  async function handleUpload(e: FormEvent) {
    e.preventDefault();
    if (!hotelId || !file) return;
    setError(null);
    setUploading(true);
    try {
      const fd = new FormData();
      fd.append("file", file);
      if (title.trim()) {
        fd.append("title", title.trim());
      }
      await apiFetch(`/api/v1/hotels/${hotelId}/knowledge/documents`, {
        method: "POST",
        body: fd,
      });
      setTitle("");
      setFile(null);
      await loadDocs(hotelId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Document upload failed");
    } finally {
      setUploading(false);
    }
  }

  async function handleDelete(docId: string) {
    if (!hotelId) return;
    setError(null);
    try {
      await apiFetch(`/api/v1/hotels/${hotelId}/knowledge/documents/${docId}`, {
        method: "DELETE",
      });
      await loadDocs(hotelId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Delete failed");
    }
  }

  async function handleTestQuery(e: FormEvent) {
    e.preventDefault();
    if (!hotelId || !testQuery.trim()) return;
    setError(null);
    setQuerying(true);
    try {
      const res = await apiFetch<QueryResult>(
        `/api/v1/hotels/${hotelId}/knowledge/query`,
        {
          method: "POST",
          body: JSON.stringify({ query: testQuery.trim(), top_k: 5 }),
        },
      );
      setQueryResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Query failed");
    } finally {
      setQuerying(false);
    }
  }

  return (
    <AuthenticatedShell
      title="AI Knowledge Base"
      subtitle="Upload hotel policies, manage vector versions, and test grounded retrieval citations."
      allowedRoles={["owner"]}
    >
      <div className="space-y-6">
        {error && (
          <ErrorBanner message={error} />
        )}

        <Card className="p-5">
          <div className="flex items-center gap-2">
            <IconBookOpen className="h-4 w-4 text-forest" />
            <h2 className="text-sm font-semibold text-ink">
              Upload Policy Document
            </h2>
          </div>
          <form
            onSubmit={handleUpload}
            className="mt-3 grid gap-3 sm:grid-cols-4 sm:items-end"
          >
            <div>
              <label
                htmlFor="doc-title"
                className="block text-xs font-medium text-ink-muted"
              >
                Title (re-upload increments version)
              </label>
              <input
                id="doc-title"
                type="text"
                placeholder="Guest Handbook"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                className="mt-1 h-10 w-full rounded-lg border border-border-warm bg-surface px-3 text-sm"
              />
            </div>
            <div className="sm:col-span-2">
              <label
                htmlFor="doc-file"
                className="block text-xs font-medium text-ink-muted"
              >
                PDF or UTF-8 Text (.pdf, .txt, .md · max 5 MB)
              </label>
              <input
                id="doc-file"
                type="file"
                accept=".pdf,.txt,.md,application/pdf,text/plain,text/markdown"
                required
                onChange={(e) => setFile(e.target.files?.[0] ?? null)}
                className="mt-1 w-full text-sm text-ink-muted"
              />
            </div>
            <Button type="submit" disabled={uploading || !file}>
              {uploading ? "Indexing..." : "Upload & Index"}
            </Button>
          </form>
        </Card>

        <Card className="p-5">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold text-ink">
              Indexed Property Documents
            </h2>
            {currentIndex && !currentIndex.error && <Badge variant="neutral">{docs.length} active</Badge>}
          </div>
          {currentIndex?.error ? (
            <div className="mt-4"><ErrorBanner message={currentIndex.error} onRetry={() => void loadDocs(hotelId)} /></div>
          ) : !currentIndex ? (
            <div className="mt-4 space-y-2.5">
              <Skeleton className="h-14 w-full" />
              <Skeleton className="h-14 w-full" />
            </div>
          ) : docs.length === 0 ? (
            <div className="mt-4">
              <EmptyState
                title="No knowledge documents indexed"
                description="Upload your hotel handbook or breakfast/check-in policies above to enable grounded AI concierge citations."
              />
            </div>
          ) : (
            <ul className="mt-4 divide-y divide-border-warm text-sm">
              {docs.map((doc) => (
                <li
                  key={doc.id}
                  className="flex flex-wrap items-center justify-between gap-3 py-3"
                >
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-medium text-ink">{doc.title}</span>
                      <Badge variant="forest">v{doc.version}</Badge>
                      <Badge variant="neutral">{doc.embedding_model_version}</Badge>
                    </div>
                    <p className="mt-1 text-xs text-ink-muted">
                      {doc.filename} · {doc.page_count} page(s) ·{" "}
                      {doc.chunk_count} chunk(s)
                    </p>
                  </div>
                  <Button
                    type="button"
                    size="sm"
                    variant="secondary"
                    onClick={() => handleDelete(doc.id)}
                    className="text-red-700 hover:bg-red-50"
                  >
                    Delete
                  </Button>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card className="space-y-4 p-5">
          <div className="flex items-center gap-2">
            <IconSparkles className="h-4 w-4 text-gold" />
            <h2 className="text-base font-semibold text-ink">
              Test Hybrid Retrieval &amp; Grounding
            </h2>
          </div>
          <form onSubmit={handleTestQuery} className="flex flex-col gap-2 sm:flex-row">
            <input
              type="text"
              placeholder="Ask e.g. What time is breakfast served?"
              value={testQuery}
              onChange={(e) => setTestQuery(e.target.value)}
              className="h-10 flex-1 rounded-lg border border-border-warm bg-surface px-3 text-sm"
            />
            <Button type="submit" disabled={querying}>
              {querying ? "Searching..." : "Query"}
            </Button>
          </form>
          {queryResult && (
            <div className="space-y-2 rounded-xl border border-border-warm bg-ivory/70 p-4 text-sm">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <Badge variant={queryResult.abstained ? "warning" : "success"}>
                  {queryResult.abstained ? "Abstained" : "Grounded Answer"}
                </Badge>
                <span className="text-xs text-ink-muted">
                  {queryResult.retrieval_mode} ·{" "}
                  {queryResult.embedding_model_version}
                </span>
              </div>
              <p className="leading-relaxed text-ink">{queryResult.answer}</p>
              {queryResult.citations.length > 0 && (
                <ul className="space-y-1.5 border-t border-border-warm pt-2.5 text-xs text-ink-muted">
                  {queryResult.citations.map((c) => (
                    <li key={c.chunk_id}>
                      <strong className="text-ink">
                        [{c.title} v{c.version}, p.{c.page}]
                      </strong>{" "}
                      {c.snippet}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </Card>
      </div>
    </AuthenticatedShell>
  );
}
