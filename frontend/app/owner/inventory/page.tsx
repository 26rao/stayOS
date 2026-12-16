"use client";

import Link from "next/link";
import { FormEvent, useCallback, useEffect, useState } from "react";

import { AuthenticatedShell } from "@/components/shell/AuthenticatedShell";
import { IconPackage } from "@/components/ui/icons";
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
  const { activeMembership, activeRole } = useAuth();
  const [items, setItems] = useState<InventoryItem[]>([]);
  const [auditLogs, setAuditLogs] = useState<AuditLog[]>([]);
  const [lowStockOnly, setLowStockOnly] = useState(false);
  const [search, setSearch] = useState("");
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

  const hotelId = activeMembership?.hotel_id ?? "";
  const isOwner = activeRole === "owner";

  const loadData = useCallback(
    async (targetHotelId: string, role: string | null) => {
      if (!targetHotelId) return;
      setLoading(true);
      setError(null);
      try {
        const invRes = await apiFetch<{ items: InventoryItem[] }>(
          `/api/v1/hotels/${targetHotelId}/inventory?limit=100`,
        );
        setItems(invRes.items);
        if (role === "owner") {
          const auditRes = await apiFetch<{ items: AuditLog[] }>(
            `/api/v1/hotels/${targetHotelId}/audit-logs?entity_type=inventory_item&limit=50`,
          );
          setAuditLogs(auditRes.items);
        } else {
          setAuditLogs([]);
        }
      } catch (err) {
        setError(
          err instanceof Error ? err.message : "Failed to load inventory",
        );
      } finally {
        setLoading(false);
      }
    },
    [],
  );

  useEffect(() => {
    if (!hotelId) {
      setLoading(false);
      return;
    }
    void loadData(hotelId, activeRole);
  }, [activeRole, hotelId, loadData]);

  async function handleCreate(e: FormEvent) {
    e.preventDefault();
    if (!hotelId) return;
    setError(null);
    try {
      await apiFetch(`/api/v1/hotels/${hotelId}/inventory`, {
        method: "POST",
        body: JSON.stringify({
          name: newName,
          unit: newUnit,
          quantity: newQuantity,
          reorder_threshold: newThreshold,
        }),
      });
      setNewName("");
      await loadData(hotelId, activeRole);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to create inventory item",
      );
    }
  }

  async function handleAdjust(itemId: string) {
    if (!hotelId) return;
    setError(null);
    const delta = (adjustDelta[itemId] ?? "").trim();
    if (!delta) {
      setError("Enter a stock adjustment delta");
      return;
    }
    try {
      await apiFetch(`/api/v1/hotels/${hotelId}/inventory/${itemId}/adjust`, {
        method: "POST",
        body: JSON.stringify({
          delta,
          reason: adjustReason[itemId] ?? "manual_adjustment",
          note: adjustNote[itemId] ?? null,
        }),
      });
      setAdjustDelta((prev) => ({ ...prev, [itemId]: "" }));
      setAdjustNote((prev) => ({ ...prev, [itemId]: "" }));
      await loadData(hotelId, activeRole);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Adjustment failed");
    }
  }

  async function handleDelete(itemId: string) {
    if (!hotelId) return;
    setError(null);
    try {
      await apiFetch(`/api/v1/hotels/${hotelId}/inventory/${itemId}`, {
        method: "DELETE",
      });
      await loadData(hotelId, activeRole);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Delete failed");
    }
  }

  const lowStockCount = items.filter((i) => i.is_low_stock).length;
  const visibleItems = items.filter((i) => {
    if (lowStockOnly && !i.is_low_stock) return false;
    if (search.trim() && !i.name.toLowerCase().includes(search.trim().toLowerCase())) {
      return false;
    }
    return true;
  });

  return (
    <AuthenticatedShell
      title="Inventory & Stock Audit"
      subtitle={
        isOwner
          ? "Track pantry levels, reorder alerts, and owner-authorized stock adjustments."
          : "Read-only stock and low-stock alert monitoring for kitchen and operations."
      }
      allowedRoles={["owner", "manager", "kitchen"]}
      actions={
        isOwner ? (
          <Link
            href="/owner/analytics"
            className="inline-flex h-8 items-center rounded-lg border border-border-warm bg-surface px-3 text-xs font-medium text-ink hover:bg-ivory"
          >
            Executive Analytics
          </Link>
        ) : (
          <Badge variant="neutral">Read-Only View</Badge>
        )
      }
    >
      <div className="space-y-6">
        {error && (
          <ErrorBanner
            message={error}
            onRetry={() => void loadData(hotelId, activeRole)}
          />
        )}

        <section className="grid grid-cols-2 gap-3 sm:grid-cols-3">
          <Card className="p-4">
            <p className="text-xs text-ink-muted">Tracked Items</p>
            <p className="mt-1 text-2xl font-semibold text-ink">{items.length}</p>
          </Card>
          <Card className="p-4">
            <p className="text-xs text-ink-muted">Low-Stock Alerts</p>
            <p className="mt-1 text-2xl font-semibold text-amber-800">
              {lowStockCount}
            </p>
          </Card>
          <Card className="p-4">
            <p className="text-xs text-ink-muted">Stock Governance</p>
            <p className="mt-1 text-sm font-semibold text-ink">
              {isOwner ? "Owner Write + Audit" : "Read-Only Visibility"}
            </p>
          </Card>
        </section>

        {isOwner && (
          <Card className="p-5">
            <h2 className="text-sm font-semibold text-ink">
              Add Inventory Item
            </h2>
            <form
              onSubmit={handleCreate}
              className="mt-3 grid gap-3 sm:grid-cols-5 sm:items-end"
            >
              <div className="sm:col-span-2">
                <label
                  htmlFor="inv-name"
                  className="block text-xs font-medium text-ink-muted"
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
                  className="mt-1 h-10 w-full rounded-lg border border-border-warm bg-surface px-3 text-sm"
                />
              </div>
              <div>
                <label
                  htmlFor="inv-unit"
                  className="block text-xs font-medium text-ink-muted"
                >
                  Unit
                </label>
                <input
                  id="inv-unit"
                  type="text"
                  required
                  value={newUnit}
                  onChange={(e) => setNewUnit(e.target.value)}
                  className="mt-1 h-10 w-full rounded-lg border border-border-warm bg-surface px-3 text-sm"
                />
              </div>
              <div>
                <label
                  htmlFor="inv-qty"
                  className="block text-xs font-medium text-ink-muted"
                >
                  Initial qty / Threshold
                </label>
                <div className="mt-1 flex gap-1.5">
                  <input
                    id="inv-qty"
                    type="number"
                    step="0.001"
                    min="0"
                    required
                    value={newQuantity}
                    onChange={(e) => setNewQuantity(e.target.value)}
                    className="h-10 w-1/2 rounded-lg border border-border-warm bg-surface px-2 text-sm"
                  />
                  <input
                    type="number"
                    step="0.001"
                    min="0"
                    required
                    aria-label="Reorder threshold"
                    value={newThreshold}
                    onChange={(e) => setNewThreshold(e.target.value)}
                    className="h-10 w-1/2 rounded-lg border border-border-warm bg-surface px-2 text-sm"
                  />
                </div>
              </div>
              <Button type="submit">Add item</Button>
            </form>
          </Card>
        )}

        {/* Filter & Search Bar */}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setLowStockOnly(false)}
              className={`rounded-lg px-3 py-1.5 text-xs font-medium cursor-pointer ${
                !lowStockOnly
                  ? "bg-forest text-white"
                  : "border border-border-warm bg-surface text-ink-muted"
              }`}
            >
              All items ({items.length})
            </button>
            <button
              type="button"
              onClick={() => setLowStockOnly(true)}
              className={`rounded-lg px-3 py-1.5 text-xs font-medium cursor-pointer ${
                lowStockOnly
                  ? "bg-amber-700 text-white"
                  : "border border-border-warm bg-surface text-ink-muted"
              }`}
            >
              Low stock only ({lowStockCount})
            </button>
          </div>
          <input
            type="search"
            placeholder="Filter inventory by name..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="h-9 w-full rounded-lg border border-border-warm bg-surface px-3 text-xs sm:w-64"
          />
        </div>

        <Card className="p-5">
          <div className="flex items-center gap-2">
            <IconPackage className="h-4 w-4 text-forest" />
            <h2 className="text-base font-semibold text-ink">Inventory Items</h2>
          </div>
          {loading ? (
            <div className="mt-4 space-y-2.5">
              <Skeleton className="h-12 w-full" />
              <Skeleton className="h-12 w-full" />
            </div>
          ) : visibleItems.length === 0 ? (
            <div className="mt-4">
              <EmptyState
                title="No matching inventory items"
                description="Try clearing filters or add items if you hold property owner permissions."
              />
            </div>
          ) : (
            <ul className="mt-4 divide-y divide-border-warm text-sm">
              {visibleItems.map((item) => (
                <li
                  key={item.id}
                  className="flex flex-wrap items-center justify-between gap-3 py-3"
                >
                  <div>
                    <div className="flex items-center gap-2 font-medium text-ink">
                      <span>{item.name}</span>
                      {item.is_low_stock ? (
                        <Badge variant="warning">Low stock</Badge>
                      ) : (
                        <Badge variant="success">Healthy</Badge>
                      )}
                    </div>
                    <p className="mt-0.5 text-xs text-ink-muted">
                      On hand: {item.quantity} {item.unit} · Reorder at:{" "}
                      {item.reorder_threshold} {item.unit}
                    </p>
                  </div>

                  {isOwner && (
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
                        className="h-8 rounded-lg border border-border-warm bg-surface px-2 text-xs"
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
                        className="h-8 w-24 rounded-lg border border-border-warm bg-surface px-2 text-xs"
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
                        className="h-8 w-32 rounded-lg border border-border-warm bg-surface px-2 text-xs"
                      />
                      <Button
                        type="button"
                        size="sm"
                        onClick={() => handleAdjust(item.id)}
                      >
                        Apply
                      </Button>
                      <Button
                        type="button"
                        size="sm"
                        variant="secondary"
                        onClick={() => handleDelete(item.id)}
                        className="text-red-700 hover:bg-red-50"
                      >
                        Delete
                      </Button>
                    </div>
                  )}
                </li>
              ))}
            </ul>
          )}
        </Card>

        {isOwner && (
          <Card className="p-5">
            <h2 className="text-base font-semibold text-ink">
              Inventory Audit Log
            </h2>
            {auditLogs.length === 0 ? (
              <p className="mt-3 text-sm text-ink-muted">
                No inventory audit records yet.
              </p>
            ) : (
              <ul className="mt-3 divide-y divide-border-warm text-xs">
                {auditLogs.map((log) => (
                  <li
                    key={log.id}
                    className="flex flex-wrap justify-between gap-2 py-2.5"
                  >
                    <div>
                      <Badge variant="neutral" className="mr-2">
                        {log.action}
                      </Badge>
                      <span className="text-ink-muted">
                        {JSON.stringify(log.metadata_json)}
                      </span>
                    </div>
                    <span className="text-ink-muted">
                      {new Date(log.created_at).toLocaleString()}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        )}
      </div>
    </AuthenticatedShell>
  );
}
