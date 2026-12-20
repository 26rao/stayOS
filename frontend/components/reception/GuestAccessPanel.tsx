import { useState } from "react";

import { Badge, Button, Card } from "@/components/ui/primitives";

export interface IssuedCredential {
  credential: string;
  expires_at: string;
  access_url: string;
}

export interface RoomQr {
  access_url: string;
  svg: string;
}

interface GuestAccessProps {
  room: string;
  bookingReference: string;
  hotelName: string;
  timeZone?: string;
  now: number;
  qr?: RoomQr;
  credential?: IssuedCredential;
  busy: boolean;
  error?: string;
  onIssue: () => void;
  onLoadQr: () => void;
  onClose: () => void;
}

export function GuestAccessPanel({ room, bookingReference, hotelName, timeZone, now, qr, credential, busy, error, onIssue, onLoadQr, onClose }: GuestAccessProps) {
  const [notice, setNotice] = useState("");
  const qrImage = qr ? `data:image/svg+xml;charset=utf-8,${encodeURIComponent(qr.svg)}` : undefined;
  const portalUrl = qr?.access_url ?? credential?.access_url;
  const expired = credential ? Date.parse(credential.expires_at) <= now : false;
  const expires = credential ? new Intl.DateTimeFormat("en-IN", {
    dateStyle: "medium", timeStyle: "short", timeZone,
  }).format(new Date(credential.expires_at)) : null;

  async function copyLink() {
    if (!portalUrl) return;
    try {
      await navigator.clipboard.writeText(portalUrl);
      setNotice("Guest portal link copied.");
    } catch {
      setNotice("Copy the link from the portal address below.");
    }
  }

  async function copyCode() {
    if (!credential || Date.parse(credential.expires_at) <= Date.now()) {
      setNotice("This code has expired. Issue a fresh access code.");
      return;
    }
    try {
      await navigator.clipboard.writeText(credential.credential);
      setNotice("One-time access code copied.");
    } catch {
      setNotice("Select and copy the one-time code shown above.");
    }
  }

  return (
    <Card className="border-forest/20 bg-forest-soft p-4 sm:p-5" aria-label="Guest access">
      <div className="flex items-start justify-between gap-3">
        <div>
          <Badge variant="success">Checked in</Badge>
          <h2 className="mt-2 text-lg font-semibold text-forest">Guest access · Room {room}</h2>
          <p className="mt-1 text-sm text-ink-muted">Ask the guest to scan the room QR in their browser. Hand them the latest one-time code separately.</p>
        </div>
        <Button type="button" size="sm" variant="secondary" onClick={onClose}>Close</Button>
      </div>
      <p className="mt-3 text-sm text-ink-muted">Booking reference <span className="font-semibold text-ink">{bookingReference}</span></p>
      <div className="mt-4 flex flex-wrap items-start gap-5">
        <div className="grid justify-items-start gap-2">
          {qrImage ? (
            <>
              {/* The server returns a room-only QR, with no credential in the link. */}
              <img src={qrImage} alt={`QR code for room ${room}`} className="size-32 rounded-control border border-forest/15 bg-white p-2" />
              <a href={qrImage} download={`room-${room}-qr.svg`} className="text-sm font-semibold text-forest underline underline-offset-4">Download room QR</a>
              <Button type="button" size="sm" variant="secondary" onClick={() => window.print()}>Print room card</Button>
            </>
          ) : <Button type="button" size="sm" variant="secondary" disabled={busy} onClick={onLoadQr}>Load room QR</Button>}
        </div>
        <div className="min-w-0 flex-1 space-y-2">
          {credential && (
            <>
              <p className="text-xs font-semibold text-ink-muted">One-time guest access code</p>
              {expired ? <p className="text-sm text-ink">Code expired. Issue a fresh access code.</p> : (
                <code className="block break-all rounded-control bg-white p-2 text-sm font-semibold text-forest">{credential.credential}</code>
              )}
              <p className="text-xs text-ink-muted">Expires <time dateTime={credential.expires_at}>{expires}</time>{timeZone ? " (hotel time)" : ""}.</p>
            </>
          )}
          <div className="flex flex-wrap gap-2">
            {portalUrl && <Button type="button" size="sm" variant="secondary" onClick={copyLink}>Copy guest portal link</Button>}
            {credential && !expired && <Button type="button" size="sm" variant="secondary" disabled={busy} onClick={copyCode}>Copy access code</Button>}
            <Button type="button" size="sm" disabled={busy} onClick={() => { setNotice(""); onIssue(); }}>{credential ? "Reissue access code" : "Issue access code"}</Button>
          </div>
          {portalUrl && <a href={portalUrl} className="block break-all text-xs text-forest underline">{portalUrl}</a>}
          <p className="text-xs text-ink-muted">Reissuing replaces unused codes. Existing signed-in guest sessions last until checkout or expiry.</p>
          {(busy || notice) && <p role="status" className="text-xs text-forest">{busy ? "Preparing guest access…" : notice}</p>}
          {error && <p role="alert" className="text-sm text-[#773631]">{error}</p>}
        </div>
      </div>
      {qrImage && (
        <article className="print-document hidden max-w-md break-inside-avoid px-10 py-8 text-center text-ink print:block" aria-label="Printable room card">
          <p className="text-sm font-semibold uppercase tracking-widest text-gold-ink">{hotelName}</p>
          <h2 className="mt-3 text-3xl font-semibold text-forest">Welcome to your stay</h2>
          <p className="mt-2 text-lg font-medium">Room {room}</p>
          <img src={qrImage} alt={`Guest portal QR for room ${room}`} className="mx-auto my-4 size-40 bg-white p-2" />
          <p className="font-semibold text-forest">Scan. Relax. Enjoy.</p>
          <p className="mt-2 text-sm">Order food, request housekeeping or maintenance, ask the concierge, and view your invoice.</p>
          <p className="mt-4 text-sm">No app download required. Enter the one-time access code from reception after scanning.</p>
          <p className="mt-4 text-xs text-ink-muted">Powered by StayOS.</p>
        </article>
      )}
    </Card>
  );
}
