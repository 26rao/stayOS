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

interface InventoryItem {
  id: string;
  name: string;
  unit: string;
  quantity: string;
  reorder_threshold: string;
  is_low_stock: boolean;
  updated_at: string;
}

interface AuditLog {
  id: string;
  actor_role: string;
  action: string;
  entity_type: string;
  entity_id: string;
  metadata_json: Record<string, unknown>;
  created_at: string;
}

export default function OwnerInventoryPage() {
  const router = useRouter();
  const [hotels, setHotels] = useState<Hotel[]>([]);
  const [selectedHotelId, setSelectedHotelId] = useState("");
  const [items, setItems] = useState<InventoryItem[]>([]);
  const [auditLogs, setAuditLogs] = useState<AuditLog[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [newName, setNewName] = useState("");
  const [newUnit, setNewUnit] = useState("unit");
  const [newQuantity, setNewQuantity] = useState("10");
  const [newThreshold, setNewThreshold] = useState("3");

  const [adjustDelta, setAdjustDelta] = useState<Record<string, string>>({});
  const [adjustReason, setAdjustReason] = useState<
    Record<string, "manual_adjustment" | "restock">
  >({});
  const [adjustNote, setAdjustNote] = useState<Record<string, string>>({});

  const selectedHotel = hotels.find((h) => h.id === selectedHotelId) ?? null;

  const loadData = useCallback(async (hotelId: string, role: string) => {
    const invRes = await apiFetch<{ items: InventoryItem[] }>(
      `/api/v1/hotels/${hotelId}/inventory?limit=100`,
    );
    setItems(invRes.items);
    if (role === "owner") {
      const auditRes = await apiFetch<{ items: AuditLog[] }>(
        `/api/v1/hotels/${hotelId}/audit-logs?entity_type=inventory_item&limit=50`,
      );
      setAuditLogs(auditRes.items);
    } else {
      setAuditLogs([]);
    }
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
        setHotels(res.items);
        if (res.items.length > 0) {
          const first = res.items[0];
          setSelectedHotelId(first.id);
          await loadData(first.id, first.role);
        }
      } catch (err) {
        if (cancelled) return;
        if (err instanceof ApiError && err.status === 401) {
          clearStoredToken();
          router.replace("/login");
          return;
        }
        setError(
          err instanceof Error ? err.message : "Failed to load inventory",
        );
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    init();
    return () => {
      cancelled = true;
    };
  }, [loadData, router]);

  async function handleCreate(e: FormEvent) {
    e.preventDefault();
    if (!selectedHotel) return;
    setError(null);
    try {
      await apiFetch(`/api/v1/hotels/${selectedHotel.id}/inventory`, {
        method: "POST",
        body: JSON.stringify({
          name: newName,
          unit: newUnit,
          quantity: newQuantity,
          reorder_threshold: newThreshold,
        }),
      });
      setNewName("");
      await loadData(selectedHotel.id, selectedHotel.role);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to create inventory item",
      );
    }
  }

  async function handleAdjust(itemId: string) {
    if (!selectedHotel) return;
    setError(null);
    const delta = (adjustDelta[itemId] ?? "").trim();
    if (!delta) {
      setError("Enter a stock adjustment delta");
      return;
    }
    try {
      await apiFetch(
        `/api/v1/hotels/${selectedHotel.id}/inventory/${itemId}/adjust`,
        {
          method: "POST",
          body: JSON.stringify({
            delta,
            reason: adjustReason[itemId] ?? "manual_adjustment",
            note: adjustNote[itemId] ?? null,
          }),
        },
      );
      setAdjustDelta((prev) => ({ ...prev, [itemId]: "" }));
      setAdjustNote((prev) => ({ ...prev, [itemId]: "" }));
      await loadData(selectedHotel.id, selectedHotel.role);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Adjustment failed");
    }
  }

  async function handleDelete(itemId: string) {
    if (!selectedHotel) return;
    setError(null);
    try {
      await apiFetch(`/api/v1/hotels/${selectedHotel.id}/inventory/${itemId}`, {
        method: "DELETE",
      });
      await loadData(selectedHotel.id, selectedHotel.role);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Delete failed");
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
            Owner Inventory &amp; Stock Audit
          </h1>
        </div>
        <div className="flex items-center gap-3">
          {hotels.length > 0 && (
            <select
              value={selectedHotelId}
              onChange={(e) => {
                const h = hotels.find((x) => x.id === e.target.value);
                if (!h) return;
                setSelectedHotelId(h.id);
                loadData(h.id, h.role).catch((err) =>
                  setError(
                    err instanceof Error ? err.message : "Failed to load",
                  ),
                );
              }}
              className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm"
            >
              {hotels.map((h) => (
                <option key={h.id} value={h.id}>
                  {h.name} ({h.role})
                </option>
              ))}
            </select>
          )}
          <Link
            href="/owner/analytics"
            className="rounded-md border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100"
          >
            Analytics
          </Link>
        </div>
      </header>

      {error && (
        <p
          role="alert"
          className="rounded-md bg-red-50 px-4 py-2.5 text-sm text-red-700"
        >
          {error}
        </p>
      )}

      {selectedHotel?.role === "owner" && (
        <form
          onSubmit={handleCreate}
          className="grid gap-3 rounded-lg border border-slate-200 bg-white p-5 sm:grid-cols-5 sm:items-end"
        >
          <div className="sm:col-span-2">
            <label
              htmlFor="inv-name"
              className="block text-xs font-medium text-slate-700"
            >
              Item name
            </label>
            <input
              id="inv-name"
              type="text"
              required
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
              placeholder="Coffee Beans"
              className="mt-1 w-full rounded-md border border-slate-300 px-3 py-1.5 text-sm"
            />
          </div>
          <div>
            <label
              htmlFor="inv-unit"
              className="block text-xs font-medium text-slate-700"
            >
              Unit
            </label>
            <input
              id="inv-unit"
              type="text"
              required
              value={newUnit}
              onChange={(e) => setNewUnit(e.target.value)}
              className="mt-1 w-full rounded-md border border-slate-300 px-3 py-1.5 text-sm"
            />
          </div>
          <div>
            <label
              htmlFor="inv-qty"
              className="block text-xs font-medium text-slate-700"
            >
              Initial qty / Threshold
            </label>
            <div className="mt-1 flex gap-1">
              <input
                id="inv-qty"
                type="number"
                step="0.001"
                min="0"
                required
                value={newQuantity}
                onChange={(e) => setNewQuantity(e.target.value)}
                className="w-1/2 rounded-md border border-slate-300 px-2 py-1.5 text-sm"
              />
              <input
                type="number"
                step="0.001"
                min="0"
                required
                aria-label="Reorder threshold"
                value={newThreshold}
                onChange={(e) => setNewThreshold(e.target.value)}
                className="w-1/2 rounded-md border border-slate-300 px-2 py-1.5 text-sm"
              />
            </div>
          </div>
          <button
            type="submit"
            className="rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800"
          >
            Add item
          </button>
        </form>
      )}

      <section className="rounded-lg border border-slate-200 bg-white p-5">
        <h2 className="text-base font-semibold">Inventory Items</h2>
        {loading ? (
          <p className="mt-3 text-sm text-slate-500">Loading inventory...</p>
        ) : items.length === 0 ? (
          <p className="mt-3 text-sm text-slate-500">No inventory items yet.</p>
        ) : (
          <ul className="mt-3 divide-y divide-slate-200 text-sm">
            {items.map((item) => (
              <li
                key={item.id}
                className="flex flex-wrap items-center justify-between gap-3 py-3"
              >
                <div>
                  <div className="flex items-center gap-2 font-medium">
                    <span>{item.name}</span>
                    {item.is_low_stock && (
                      <span className="rounded bg-amber-100 px-2 py-0.5 text-xs font-semibold text-amber-800">
                        Low stock
                      </span>
                    )}
                  </div>
                  <p className="text-xs text-slate-500">
                    On hand: {item.quantity} {item.unit} · Reorder at:{" "}
                    {item.reorder_threshold} {item.unit}
                  </p>
                </div>

                {selectedHotel?.role === "owner" && (
                  <div className="flex flex-wrap items-center gap-2">
                    <select
                      value={adjustReason[item.id] ?? "manual_adjustment"}
                      onChange={(e) =>
                        setAdjustReason((prev) => ({
                          ...prev,
                          [item.id]: e.target.value as
                            | "manual_adjustment"
                            | "restock",
                        }))
                      }
                      className="rounded border border-slate-300 px-2 py-1 text-xs"
                    >
                      <option value="manual_adjustment">Adjust</option>
                      <option value="restock">Restock</option>
                    </select>
                    <input
                      type="number"
                      step="0.001"
                      placeholder="+/- qty"
                      value={adjustDelta[item.id] ?? ""}
                      onChange={(e) =>
                        setAdjustDelta((prev) => ({
                          ...prev,
                          [item.id]: e.target.value,
                        }))
                      }
                      className="w-24 rounded border border-slate-300 px-2 py-1 text-xs"
                    />
                    <input
                      type="text"
                      placeholder="Audit note"
                      value={adjustNote[item.id] ?? ""}
                      onChange={(e) =>
                        setAdjustNote((prev) => ({
                          ...prev,
                          [item.id]: e.target.value,
                        }))
                      }
                      className="w-32 rounded border border-slate-300 px-2 py-1 text-xs"
                    />
                    <button
                      type="button"
                      onClick={() => handleAdjust(item.id)}
                      className="rounded bg-slate-900 px-2.5 py-1 text-xs font-medium text-white hover:bg-slate-800"
                    >
                      Apply
                    </button>
                    <button
                      type="button"
                      onClick={() => handleDelete(item.id)}
                      className="rounded border border-red-200 px-2.5 py-1 text-xs font-medium text-red-700 hover:bg-red-50"
                    >
                      Delete
                    </button>
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
      </section>

      {selectedHotel?.role === "owner" && (
        <section className="rounded-lg border border-slate-200 bg-white p-5">
          <h2 className="text-base font-semibold">Inventory Audit Log</h2>
          {auditLogs.length === 0 ? (
            <p className="mt-3 text-sm text-slate-500">
              No inventory audit records yet.
            </p>
          ) : (
            <ul className="mt-3 divide-y divide-slate-200 text-xs">
              {auditLogs.map((log) => (
                <li
                  key={log.id}
                  className="flex flex-wrap justify-between gap-2 py-2"
                >
                  <div>
                    <span className="font-semibold text-slate-800">
                      {log.action}
                    </span>{" "}
                    ·{" "}
                    <span className="text-slate-600">
                      {JSON.stringify(log.metadata_json)}
                    </span>
                  </div>
                  <span className="text-slate-400">
                    {new Date(log.created_at).toLocaleString()}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}
    </main>
  );
}
