"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useCallback, useEffect, useState } from "react";

import {
  ApiError,
  apiFetch,
  clearStoredToken,
  getStoredToken,
} from "@/lib/api";

interface Hotel {
  id: string;
  name: string;
  role: string;
}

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
  const router = useRouter();
  const [hotels, setHotels] = useState<Hotel[]>([]);
  const [selectedHotelId, setSelectedHotelId] = useState("");
  const [docs, setDocs] = useState<KnowledgeDoc[]>([]);
  const [loading, setLoading] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [title, setTitle] = useState("");
  const [file, setFile] = useState<File | null>(null);

  const [testQuery, setTestQuery] = useState("");
  const [querying, setQuerying] = useState(false);
  const [queryResult, setQueryResult] = useState<QueryResult | null>(null);

  const selectedHotel = hotels.find((h) => h.id === selectedHotelId) ?? null;

  const loadDocs = useCallback(async (hotelId: string) => {
    const res = await apiFetch<{ items: KnowledgeDoc[] }>(
      `/api/v1/hotels/${hotelId}/knowledge/documents?limit=50`,
    );
    setDocs(res.items);
  }, []);

  useEffect(() => {
    if (!getStoredToken()) {
      router.replace("/login");
      return;
    }

    let cancelled = false;
    async function init() {
      setLoading(true);
      setError(null);
      try {
        const res = await apiFetch<{ items: Hotel[] }>("/api/v1/hotels?limit=50");
        if (cancelled) return;
        const ownerHotels = res.items.filter((h) => h.role === "owner");
        setHotels(ownerHotels);
        if (ownerHotels.length > 0) {
          const first = ownerHotels[0];
          setSelectedHotelId(first.id);
          await loadDocs(first.id);
        }
      } catch (err) {
        if (cancelled) return;
        if (err instanceof ApiError && err.status === 401) {
          clearStoredToken();
          router.replace("/login");
          return;
        }
        setError(
          err instanceof Error ? err.message : "Failed to load documents",
        );
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    init();
    return () => {
      cancelled = true;
    };
  }, [loadDocs, router]);

  async function handleUpload(e: FormEvent) {
    e.preventDefault();
    if (!selectedHotel || !file) return;
    setError(null);
    setUploading(true);
    try {
      const fd = new FormData();
      fd.append("file", file);
      if (title.trim()) {
        fd.append("title", title.trim());
      }
      await apiFetch(
        `/api/v1/hotels/${selectedHotel.id}/knowledge/documents`,
        {
          method: "POST",
          body: fd,
        },
      );
      setTitle("");
      setFile(null);
      await loadDocs(selectedHotel.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Document upload failed");
    } finally {
      setUploading(false);
    }
  }

  async function handleDelete(docId: string) {
    if (!selectedHotel) return;
    setError(null);
    try {
      await apiFetch(
        `/api/v1/hotels/${selectedHotel.id}/knowledge/documents/${docId}`,
        { method: "DELETE" },
      );
      await loadDocs(selectedHotel.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Delete failed");
    }
  }

  async function handleTestQuery(e: FormEvent) {
    e.preventDefault();
    if (!selectedHotel || !testQuery.trim()) return;
    setError(null);
    setQuerying(true);
    try {
      const res = await apiFetch<QueryResult>(
        `/api/v1/hotels/${selectedHotel.id}/knowledge/query`,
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
    <main className="mx-auto max-w-5xl space-y-6 px-6 py-10">
      <header className="flex flex-wrap items-center justify-between gap-4 border-b border-slate-200 pb-4">
        <div>
          <Link
            href="/"
            className="text-xs font-medium text-slate-600 hover:text-slate-900"
          >
            ← StayOS Home
          </Link>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight">
            Owner Knowledge Base (RAG)
          </h1>
        </div>
        {hotels.length > 0 && (
          <select
            value={selectedHotelId}
            onChange={(e) => {
              const id = e.target.value;
              setSelectedHotelId(id);
              loadDocs(id).catch((err) =>
                setError(
                  err instanceof Error ? err.message : "Failed to load",
                ),
              );
            }}
            className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm"
          >
            {hotels.map((h) => (
              <option key={h.id} value={h.id}>
                {h.name}
              </option>
            ))}
          </select>
        )}
      </header>

      {error && (
        <p
          role="alert"
          className="rounded-md bg-red-50 px-4 py-2.5 text-sm text-red-700"
        >
          {error}
        </p>
      )}

      {hotels.length === 0 && !loading ? (
        <p className="text-sm text-slate-500">
          Owner access is required to manage hotel knowledge documents.
        </p>
      ) : (
        <>
          <form
            onSubmit={handleUpload}
            className="grid gap-3 rounded-lg border border-slate-200 bg-white p-5 sm:grid-cols-4 sm:items-end"
          >
            <div>
              <label
                htmlFor="doc-title"
                className="block text-xs font-medium text-slate-700"
              >
                Title (re-upload increments version)
              </label>
              <input
                id="doc-title"
                type="text"
                placeholder="Guest Handbook"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                className="mt-1 w-full rounded-md border border-slate-300 px-3 py-1.5 text-sm"
              />
            </div>
            <div className="sm:col-span-2">
              <label
                htmlFor="doc-file"
                className="block text-xs font-medium text-slate-700"
              >
                PDF or UTF-8 Text (.pdf, .txt, .md · max 5 MB)
              </label>
              <input
                id="doc-file"
                type="file"
                accept=".pdf,.txt,.md,application/pdf,text/plain,text/markdown"
                required
                onChange={(e) => setFile(e.target.files?.[0] ?? null)}
                className="mt-1 w-full text-sm text-slate-700"
              />
            </div>
            <button
              type="submit"
              disabled={uploading || !file}
              className="rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
            >
              {uploading ? "Indexing..." : "Upload & Index"}
            </button>
          </form>

          <section className="rounded-lg border border-slate-200 bg-white p-5">
            <h2 className="text-base font-semibold">Indexed Documents</h2>
            {loading ? (
              <p className="mt-3 text-sm text-slate-500">Loading documents...</p>
            ) : docs.length === 0 ? (
              <p className="mt-3 text-sm text-slate-500">
                No active documents indexed yet.
              </p>
            ) : (
              <ul className="mt-3 divide-y divide-slate-200 text-sm">
                {docs.map((doc) => (
                  <li
                    key={doc.id}
                    className="flex flex-wrap items-center justify-between gap-3 py-3"
                  >
                    <div>
                      <p className="font-medium">
                        {doc.title}{" "}
                        <span className="text-xs text-slate-500">
                          v{doc.version}
                        </span>
                      </p>
                      <p className="text-xs text-slate-500">
                        {doc.filename} · {doc.page_count} page(s) ·{" "}
                        {doc.chunk_count} chunk(s) · {doc.embedding_model_version}
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() => handleDelete(doc.id)}
                      className="rounded border border-red-200 px-2.5 py-1 text-xs font-medium text-red-700 hover:bg-red-50"
                    >
                      Delete
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section className="space-y-3 rounded-lg border border-slate-200 bg-white p-5">
            <h2 className="text-base font-semibold">Test Hybrid RRF Retrieval</h2>
            <form onSubmit={handleTestQuery} className="flex gap-2">
              <input
                type="text"
                placeholder="Ask e.g. What time is breakfast served?"
                value={testQuery}
                onChange={(e) => setTestQuery(e.target.value)}
                className="flex-1 rounded-md border border-slate-300 px-3 py-1.5 text-sm"
              />
              <button
                type="submit"
                disabled={querying}
                className="rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
              >
                {querying ? "Searching..." : "Query"}
              </button>
            </form>
            {queryResult && (
              <div className="space-y-2 rounded border border-slate-200 bg-slate-50 p-4 text-sm">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold uppercase text-slate-500">
                    {queryResult.abstained ? "Abstained" : "Grounded Answer"}
                  </span>
                  <span className="text-xs text-slate-400">
                    {queryResult.embedding_model_version}
                  </span>
                </div>
                <p>{queryResult.answer}</p>
                {queryResult.citations.length > 0 && (
                  <ul className="space-y-1 border-t border-slate-200 pt-2 text-xs text-slate-600">
                    {queryResult.citations.map((c) => (
                      <li key={c.chunk_id}>
                        [{c.title} v{c.version}, p.{c.page}] {c.snippet}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            )}
          </section>
        </>
      )}
    </main>
  );
}
